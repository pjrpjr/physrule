"""4-Way Real-Data Physics-Economics ODE Comparative Simulation Engine for PhysRule.

Runs four honest comparative strategies (plus the Carrier-A forced-4CP counterfactual) on
100% real 2024 ERCOT LZ_WEST 15-minute Settlement Point Prices (35,136 intervals), official
ERCOT 2024 4CP intervals, real 2024 ERCOT DAM Ancillary Service clearing prices (RRS/ECRS),
and real 2024 ERA5 hourly ambient temperature for Abilene, TX (LZ_WEST).

Usage:
    python3 -m sim.run_simulation
"""

from __future__ import annotations

import csv
import io
import json
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Tuple
from zoneinfo import ZoneInfo

import numpy as np

from .models import (
    bess_step,
    compute_as_revenue_series,
    compute_hourly_ecrs_only_revenue,
    evaluate_invariants,
    gpu_latency_ms,
    gpu_power_kw,
    simulate_thermal_trajectory,
)
from .params import (
    BESS_PARAMS,
    GPU_PARAMS,
    MARKET_PARAMS,
    clr_curtailable_headroom_mw,
    clr_rrs_committed_mw,
    lean_alignment_check,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
ERCOT_TZ = ZoneInfo("America/Chicago")


def cpt_hour_start_to_utc(delivery_date: str, delivery_hour: int, repeated_hour_flag: str) -> Tuple[datetime, str]:
    """Convert an ERCOT Central Prevailing Time (CPT) hour-ending key to exact UTC hour start.

    ERCOT `delivery_hour` HE 1..24 corresponds to local clock hour start `(HE - 1):00` in
    `America/Chicago`, with `repeated_hour_flag == 'Y'` indicating the second (CST, `fold=1`)
    occurrence of the DST fall-back repeated hour.
    """
    mo, dy, yr = map(int, delivery_date.split("/"))
    fold = 1 if repeated_hour_flag == "Y" else 0
    dt_local = datetime(yr, mo, dy, delivery_hour - 1, 0, tzinfo=ERCOT_TZ, fold=fold)
    tz_abbr = dt_local.tzname() or "CPT"
    return dt_local.astimezone(timezone.utc), tz_abbr


def parse_official_4cp_xlsx(xlsx_path: Path) -> Dict[str, object]:
    """Parse official ERCOT 2024 4CP timestamps and system peak MW directly from ERCOT XLSX."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(xlsx_path) as xf:
        ss: List[str] = []
        with xf.open("xl/sharedStrings.xml") as sf:
            for _, elem in ET.iterparse(sf, events=("end",)):
                if elem.tag == ns + "si":
                    ss.append("".join(elem.itertext()))
                    elem.clear()
        rows: List[List[str]] = []
        with xf.open("xl/worksheets/sheet1.xml") as f:
            for _, elem in ET.iterparse(f, events=("end",)):
                if elem.tag == ns + "row":
                    vals: List[str] = []
                    for c in elem:
                        t = c.attrib.get("t")
                        v = c.find(ns + "v")
                        if v is None:
                            vals.append("")
                        elif t == "s":
                            vals.append(ss[int(v.text)])
                        else:
                            vals.append(v.text)
                    elem.clear()
                    if any(vals):
                        rows.append(vals)

    header_row = rows[1]
    total_row = next(r for r in rows if len(r) > 7 and r[1].strip() == "Total")

    intervals = []
    for col_idx, month_name in [(3, "June"), (4, "July"), (5, "August"), (6, "September")]:
        hdr = header_row[col_idx]
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2})", hdr)
        if not m:
            raise ValueError(f"Could not parse 4CP timestamp from header: {hdr!r}")
        mo, dy, yr, hh, mm = map(int, m.groups())
        date_str = f"{mo:02d}/{dy:02d}/{yr:04d}"
        if mm == 0:
            deliv_hour, deliv_int = hh, 4
        else:
            deliv_hour, deliv_int = hh + 1, mm // 15
        _, tz_abbr = cpt_hour_start_to_utc(date_str, deliv_hour, "N")
        intervals.append(
            {
                "month": month_name,
                "interval_ending_label": f"{date_str} {hh:02d}:{mm:02d} {tz_abbr}",
                "timezone": tz_abbr,
                "delivery_date": date_str,
                "delivery_hour": deliv_hour,
                "delivery_interval": deliv_int,
                "ercot_system_mw": round(float(total_row[col_idx]), 2),
            }
        )

    return {
        "source_file": xlsx_path.name,
        "ercot_4cp_average_mw": round(float(total_row[7]), 2),
        "intervals": intervals,
    }


def verify_utc_alignment(
    dates: List[str],
    hours: List[int],
    intervals: List[int],
    rflags: List[str],
    om_times: List[str],
    om_utc_offset_s: int,
    as_keys: List[Tuple[str, int, str]],
) -> Dict[str, object]:
    """Programmatically assert exact 0-minute UTC alignment across all 8,784 hours of 2024.

    Verifies:
    - Every 4-interval block of ERCOT RTM CPT (`America/Chicago` DST-aware) intervals matches
      the corresponding Open-Meteo `GMT-6` (`utc_offset_seconds=-21600`) UTC hour start with
      exact 0-second offset across all 8,784 hours (including 2024-03-10 spring-forward and
      2024-11-03 fall-back).
    - Every ERCOT DAM AS hourly record matches the exact same UTC hour start with 0 mismatches.
    """
    n = len(dates)
    if n != 35_136 or len(om_times) != 8_784 or len(as_keys) != 8_784:
        raise AssertionError(
            f"Unexpected series lengths: rtm={n}, om={len(om_times)}, as={len(as_keys)}"
        )

    om_tz = timezone(timedelta(seconds=om_utc_offset_s))
    om_mismatches = 0
    as_mismatches = 0
    spring_hours: List[int] = []
    fall_hours: List[Tuple[int, str]] = []
    hour_tz_abbrs: List[str] = []

    for h in range(8_784):
        s0 = 4 * h
        blk_dates = dates[s0 : s0 + 4]
        blk_hours = hours[s0 : s0 + 4]
        blk_ints = intervals[s0 : s0 + 4]
        blk_rflags = rflags[s0 : s0 + 4]
        if blk_ints != [1, 2, 3, 4]:
            raise AssertionError(f"Non-canonical 15-min intervals in hour {h}: {blk_ints}")
        if len(set(blk_dates)) != 1 or len(set(blk_hours)) != 1 or len(set(blk_rflags)) != 1:
            raise AssertionError(f"Inconsistent hour block at hour {h}: {blk_dates}, {blk_hours}, {blk_rflags}")

        d_str, he, rf = blk_dates[0], blk_hours[0], blk_rflags[0]
        rtm_utc, tz_abbr = cpt_hour_start_to_utc(d_str, he, rf)
        hour_tz_abbrs.append(tz_abbr)

        om_utc = datetime.fromisoformat(om_times[h]).replace(tzinfo=om_tz).astimezone(timezone.utc)
        if om_utc != rtm_utc:
            om_mismatches += 1

        as_d, as_he, as_rf = as_keys[h]
        as_utc, _ = cpt_hour_start_to_utc(as_d, as_he, as_rf)
        if as_utc != rtm_utc:
            as_mismatches += 1

        if d_str == "03/10/2024":
            spring_hours.append(he)
        elif d_str == "11/03/2024":
            fall_hours.append((he, rf))

    assert om_mismatches == 0, f"Open-Meteo vs ERCOT RTM UTC alignment failed ({om_mismatches} mismatches)"
    assert as_mismatches == 0, f"ERCOT DAM AS vs ERCOT RTM UTC alignment failed ({as_mismatches} mismatches)"
    assert len(spring_hours) == 23 and 3 not in spring_hours, (
        f"Expected 23 hours skipping HE 3 on 03/10/2024 DST spring-forward, got {spring_hours}"
    )
    assert len(fall_hours) == 25 and (2, "N") in fall_hours and (2, "Y") in fall_hours, (
        f"Expected 25 hours with repeated HE 2 (N/Y) on 11/03/2024 DST fall-back, got {fall_hours}"
    )

    return {
        "verified": True,
        "hours_checked": 8_784,
        "intervals_checked": 35_136,
        "openmeteo_utc_offset_seconds": om_utc_offset_s,
        "ercot_timezone": "America/Chicago (CPT: CST=UTC-6, CDT=UTC-5)",
        "utc_mismatches_openmeteo_vs_rtm": om_mismatches,
        "utc_mismatches_dam_as_vs_rtm": as_mismatches,
        "dst_spring_forward_2024_03_10_hours": len(spring_hours),
        "dst_fall_back_2024_11_03_hours": len(fall_hours),
        "hour_tz_abbrs": hour_tz_abbrs,
    }


def load_real_datasets() -> Dict[str, object]:
    """Load real 2024 ERCOT LZ_WEST SPP, official 4CP intervals, DAM AS prices, and Abilene ERA5 T_amb."""
    spp_csv = DATA_DIR / "ercot_2024_lz_west_15min.csv"
    cp_xlsx = DATA_DIR / "ERCOT_4CP_2024.xlsx"
    as_zip = DATA_DIR / "DAMASMCPC_2024.zip"
    temp_json = DATA_DIR / "openmeteo_abilene_2024_hourly.json"

    dates: List[str] = []
    hours: List[int] = []
    intervals: List[int] = []
    rflags: List[str] = []
    prices: List[float] = []

    with spp_csv.open("r", newline="") as f:
        for row in csv.DictReader(f):
            dates.append(row["delivery_date"])
            hours.append(int(row["delivery_hour"]))
            intervals.append(int(row["delivery_interval"]))
            rflags.append(row["repeated_hour_flag"])
            prices.append(float(row["spp_usd_per_mwh"]))

    n = len(prices)
    if n != 35_136:
        raise ValueError(f"Expected 35,136 15-min intervals for leap year 2024, got {n}")

    with temp_json.open("r") as f:
        td = json.load(f)
    om_times: List[str] = td["hourly"]["time"]
    om_utc_offset_s = int(td["utc_offset_seconds"])
    t_hourly = np.array(td["hourly"]["temperature_2m"], dtype=np.float64)
    if len(t_hourly) != 8_784:
        raise ValueError(f"Expected 8,784 hourly temps for 2024, got {len(t_hourly)}")

    rrs_h: List[float] = []
    ecrs_h: List[float] = []
    as_keys: List[Tuple[str, int, str]] = []
    with zipfile.ZipFile(as_zip) as zf:
        with zf.open(zf.namelist()[0]) as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                as_keys.append(
                    (row["Delivery Date"], int(row["Hour Ending"].split(":")[0]), row["Repeated Hour Flag"])
                )
                rrs_h.append(float(row["RRS"]))
                ecrs_h.append(float(row["ECRS"]))
    if len(rrs_h) != 8_784:
        raise ValueError(f"Expected 8,784 hourly AS prices for 2024, got {len(rrs_h)}")

    # Strict programmatic UTC alignment check across all 8,784 hours incl. DST transitions
    utc_check = verify_utc_alignment(
        dates=dates,
        hours=hours,
        intervals=intervals,
        rflags=rflags,
        om_times=om_times,
        om_utc_offset_s=om_utc_offset_s,
        as_keys=as_keys,
    )
    hour_tz_abbrs: List[str] = utc_check.pop("hour_tz_abbrs")
    tz_abbrs_15 = [hour_tz_abbrs[i // 4] for i in range(n)]

    t_amb = np.repeat(t_hourly, 4)
    rrs_15 = np.repeat(np.array(rrs_h, dtype=np.float64), 4)
    ecrs_15 = np.repeat(np.array(ecrs_h, dtype=np.float64), 4)

    cp_meta = parse_official_4cp_xlsx(cp_xlsx)
    cp_keys = {
        (it["delivery_date"], it["delivery_hour"], it["delivery_interval"])
        for it in cp_meta["intervals"]
    }
    cp_indices = [
        i
        for i in range(n)
        if (dates[i], hours[i], intervals[i]) in cp_keys and rflags[i] == "N"
    ]
    if len(cp_indices) != 4:
        raise ValueError(f"Expected 4 exact 4CP indices, found {len(cp_indices)}")

    # Attach actual LZ_WEST SPP and Abilene T_amb (explicitly documenting hour-start vs hour-end)
    idx_by_key = {(dates[i], hours[i], intervals[i]): i for i in cp_indices}
    for it in cp_meta["intervals"]:
        idx = idx_by_key[(it["delivery_date"], it["delivery_hour"], it["delivery_interval"])]
        h_idx = idx // 4
        he = int(it["delivery_hour"])
        tz_abbr = tz_abbrs_15[idx]
        t_start = round(float(t_hourly[h_idx]), 2)
        t_next = round(float(t_hourly[min(h_idx + 1, 8_783)]), 2)
        it["dataset_index"] = idx
        it["timezone"] = tz_abbr
        it["lz_west_spp_usd_per_mwh"] = round(prices[idx], 2)
        it["abilene_t_amb_c"] = t_start
        it["abilene_t_amb_he_start_c"] = t_start
        it["abilene_t_amb_he_end_c"] = t_next
        it["abilene_t_amb_note"] = (
            f"ERA5 hourly sample: {t_start:.1f} C at {he - 1:02d}:00 {tz_abbr} (HE {he} start); "
            f"{t_next:.1f} C at {he:02d}:00 {tz_abbr} (HE {he + 1} start)"
        )

    return {
        "n": n,
        "dates": dates,
        "hours": np.array(hours, dtype=np.int32),
        "intervals": np.array(intervals, dtype=np.int32),
        "rflags": rflags,
        "tz_abbrs": tz_abbrs_15,
        "prices": np.array(prices, dtype=np.float64),
        "t_amb": t_amb,
        "rrs_15": rrs_15,
        "ecrs_15": ecrs_15,
        "cp_indices": cp_indices,
        "cp_meta": cp_meta,
        "utc_alignment_check": utc_check,
    }


def build_shifted_batch_schedule(
    dates: List[str],
    prices: np.ndarray,
    t_amb: np.ndarray,
    is_4cp_window: np.ndarray,
) -> np.ndarray:
    """Work-conserving daily batch scheduler (conserves 100% of 1,000 kW avg = 24 MWh/day).

    Shifts deferrable batch jobs away from 4CP alert windows and extreme heatwave intervals
    (T_amb >= 39 C) into negative-price and lowest-price intervals within each calendar day.

    Foresight disclosure: Ranks realized 15-min RTM prices within each 24-hr calendar day
    (equivalent to perfect intra-day price ordering, shared identically by `gpu_only_dvfs`
    and `physrule_tensor` so cross-carrier tensor gains carry zero asymmetric foresight;
    all DVFS and BESS dispatch decisions remain strictly causal).
    """
    n = len(prices)
    day_indices: Dict[str, List[int]] = defaultdict(list)
    for i, d in enumerate(dates):
        day_indices[d].append(i)

    batch_kw = np.zeros(n, dtype=np.float64)
    for idxs in day_indices.values():
        rem_kw_steps = GPU_PARAMS.batch_avg_kw * len(idxs)
        scores = [
            float(prices[i])
            + (1e6 if is_4cp_window[i] else 0.0)
            + (1e3 if t_amb[i] >= 39.0 else 0.0)
            for i in idxs
        ]
        for pos in np.argsort(scores):
            alloc = min(GPU_PARAMS.batch_max_kw, rem_kw_steps)
            batch_kw[idxs[int(pos)]] = alloc
            rem_kw_steps -= alloc
            if rem_kw_steps <= 1e-9:
                break
    return batch_kw


def simulate_bess_only_policy(
    dates: List[str],
    hours: np.ndarray,
    prices: np.ndarray,
    t_amb: np.ndarray,
    is_4cp_day: Dict[str, bool],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Single-Carrier B strategy (steelman): standalone 5 MW / 10 MWh BESS without GPU DVFS.

    - Summer 4CP alert days: pre-charges to SOC_max before HE 16 at 4.5 MW, then discharges at
      rated 5.0 MW during HE 16-18 (maximum feasible attempt to shave the unmanaged 9.0 MW load),
      plus discharges >$100/MWh post-4CP scarcity.
    - Non-4CP days: positive-NPV arbitrage ONLY (`charge < $15/MWh`, `discharge > $100/MWh` at
      4.5 MW — strictly positive net spread even after 86.5% RTE and step-stress wear cost,
      eliminating any negative-NPV strawman).
    """
    n = len(prices)
    soc = 0.50
    p_bess = np.zeros(n, dtype=np.float64)
    soc_start = np.zeros(n, dtype=np.float64)
    soc_end = np.zeros(n, dtype=np.float64)
    deg_arr = np.zeros(n, dtype=np.float64)

    for i in range(n):
        soc_start[i] = soc
        d = dates[i]
        h = int(hours[i])
        p_cmd = 0.0
        if is_4cp_day[d]:
            if h < MARKET_PARAMS.alert_4cp_he_start and soc < BESS_PARAMS.soc_max:
                if prices[i] < 25.0 or h >= 12:
                    p_cmd = 4_500.0
            elif MARKET_PARAMS.alert_4cp_he_start <= h <= MARKET_PARAMS.alert_4cp_he_end:
                p_cmd = -5_000.0
            elif prices[i] > 100.0:
                p_cmd = -5_000.0
        else:
            if prices[i] > 100.0:
                p_cmd = -4_500.0
            elif prices[i] < 15.0:
                p_cmd = 4_500.0

        p_act, soc, _, d_deg = bess_step(soc, p_cmd, float(t_amb[i]))
        p_bess[i] = p_act
        soc_end[i] = soc
        deg_arr[i] = d_deg

    return p_bess, soc_start, soc_end, deg_arr


def simulate_physrule_bess_policy(
    dates: List[str],
    hours: np.ndarray,
    prices: np.ndarray,
    t_amb: np.ndarray,
    is_4cp_day: Dict[str, bool],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Lean-Certified GPU x BESS shallow co-control policy (4CP discharge = -1,500 kW / 0.15C).

    Because Carrier A (DVFS f=75%, b=0) cuts IT power to 4,531.25 kW (-43.4%) while preserving
    LLM decode p99 latency L(75%) = 113.33 ms <= 115 ms, Carrier B only needs shallow -1,500 kW
    (0.15C) discharge during HE 16-18 to hold net PCC at 3,031.25 kW <= 3,500 kW (468.75 kW
    margin). Over the full 3-hour 4CP window this drains only 48.4% SOC (0.90 -> 0.577 at 17:00
    CDT -> 0.416 at 18:00 CDT), keeping every 15-min step far below the 40e-7 shallow redline
    while retaining >26% usable SOC reserve for post-18:00 scarcity spikes (e.g. $4,838/MWh on
    Aug 20, 2024).
    """
    n = len(prices)
    soc = 0.70
    p_bess = np.zeros(n, dtype=np.float64)
    soc_start = np.zeros(n, dtype=np.float64)
    soc_end = np.zeros(n, dtype=np.float64)
    deg_arr = np.zeros(n, dtype=np.float64)

    for i in range(n):
        soc_start[i] = soc
        d = dates[i]
        h = int(hours[i])
        p_cmd = 0.0
        if is_4cp_day[d]:
            if h < MARKET_PARAMS.alert_4cp_he_start and soc < BESS_PARAMS.soc_max:
                if prices[i] < 22.0 or h >= 9:
                    p_cmd = 2_000.0
            elif MARKET_PARAMS.alert_4cp_he_start <= h <= MARKET_PARAMS.alert_4cp_he_end:
                p_cmd = -1_500.0   # 0.15C shallow discharge: 4,531.25 - 1,500 = 3,031.25 kW <= 3,500 kW
            elif h > MARKET_PARAMS.alert_4cp_he_end and prices[i] > 500.0:
                p_cmd = -2_000.0   # harvest post-4CP ERCOT ORDC scarcity (> $500/MWh)
        else:
            if prices[i] < 0.0:
                p_cmd = 2_000.0    # harvest negative wind-curtailment prices
            elif prices[i] < 15.0 and soc < 0.85:
                p_cmd = 1_500.0    # shallow off-peak charge
            elif prices[i] > 75.0 and soc > 0.25:
                p_cmd = -2_000.0   # shallow scarcity peak shaving
            elif soc < 0.75 and prices[i] < 28.0:
                p_cmd = 1_000.0    # gentle standby replenishment for whole-hour DAM RRS

        p_act, soc, _, d_deg = bess_step(soc, p_cmd, float(t_amb[i]))
        p_bess[i] = p_act
        soc_end[i] = soc
        deg_arr[i] = d_deg

    return p_bess, soc_start, soc_end, deg_arr


def summarize_strategy(
    key: str,
    label: str,
    net_kw: np.ndarray,
    gpu_kw: np.ndarray,
    batch_kw: np.ndarray,
    bess_kw: np.ndarray,
    freq_pct: np.ndarray,
    temp_c: np.ndarray,
    soc_start: np.ndarray,
    soc_end: np.ndarray,
    deg_arr: np.ndarray,
    prices: np.ndarray,
    t_amb: np.ndarray,
    is_4cp_window: np.ndarray,
    rrs_15: np.ndarray,
    cp_indices: List[int],
    summer_mask: np.ndarray,
    has_bess: bool,
    has_clr: bool,
) -> Dict[str, object]:
    """Compute complete annual, summer-season, dual-wear, and invariant metrics for one strategy."""
    dt = MARKET_PARAMS.dt_hours
    spot_steps = net_kw * prices * dt / 1000.0
    spot_annual = float(np.sum(spot_steps))
    spot_summer = float(np.sum(spot_steps[summer_mask]))

    inv = evaluate_invariants(
        temp_c=temp_c,
        freq_pct=freq_pct,
        soc_start=soc_start,
        soc_end=soc_end,
        p_bess_kw=bess_kw,
        t_amb_c=t_amb,
        step_deg_frac=deg_arr,
        net_kw=net_kw,
        cp_indices=cp_indices,
        has_bess=has_bess,
    )

    cp_charge = float(inv["cp4_avg_kw"]) * MARKET_PARAMS.tariff_4cp_usd_per_kw_yr
    annual_fade_frac = float(np.sum(deg_arr)) if has_bess else 0.0
    summer_fade_frac = float(np.sum(deg_arr[summer_mask])) if has_bess else 0.0
    deg_cost_annual = (
        (annual_fade_frac / BESS_PARAMS.eol_fade_frac) * BESS_PARAMS.pack_replacement_cost_usd
        if has_bess
        else 0.0
    )
    deg_cost_summer = (
        (summer_fade_frac / BESS_PARAMS.eol_fade_frac) * BESS_PARAMS.pack_replacement_cost_usd
        if has_bess
        else 0.0
    )
    capex_annual = BESS_PARAMS.annualized_net_capex_usd if has_bess else 0.0
    capex_summer = capex_annual * (float(np.sum(summer_mask)) / len(prices))

    rev_bess_steps, rev_clr_steps = compute_as_revenue_series(
        p_bess_kw=bess_kw,
        soc_start=soc_start,
        soc_end=soc_end,
        freq_pct_arr=freq_pct,
        is_4cp_window=is_4cp_window,
        rrs_mcpc=rrs_15,
        has_bess=has_bess,
        has_clr=has_clr,
    )
    as_bess_annual = float(np.sum(rev_bess_steps))
    as_clr_annual = float(np.sum(rev_clr_steps))
    as_total_annual = as_bess_annual + as_clr_annual
    as_total_summer = float(np.sum(rev_bess_steps[summer_mask] + rev_clr_steps[summer_mask]))

    total_ex_as = spot_annual + cp_charge + deg_cost_annual + capex_annual
    total_net = total_ex_as - as_total_annual
    opex_net = spot_annual + cp_charge + deg_cost_annual - as_total_annual
    opex_ex_as = spot_annual + cp_charge + deg_cost_annual

    # Accounting identity checks
    assert abs((spot_annual + cp_charge + deg_cost_annual + capex_annual) - total_ex_as) < 1e-6
    assert abs((total_ex_as - as_total_annual) - total_net) < 1e-6
    assert abs((total_net - capex_annual) - opex_net) < 1e-6
    assert abs((as_bess_annual + as_clr_annual) - as_total_annual) < 1e-6

    # Negative-price energy harvesting statistics
    neg_mask = prices < 0.0
    neg_mwh_consumed = float(np.sum(net_kw[neg_mask] * dt / 1000.0))
    neg_revenue_usd = float(-np.sum(spot_steps[neg_mask]))

    return {
        "key": key,
        "label": label,
        "has_bess": has_bess,
        "has_clr": has_clr,
        "batch_work_completed_mwh": round(float(np.sum(batch_kw * dt / 1000.0)), 2),
        "total_grid_energy_mwh": round(float(np.sum(net_kw * dt / 1000.0)), 2),
        "negative_price_mwh_consumed": round(neg_mwh_consumed, 2),
        "negative_price_credit_usd": round(neg_revenue_usd, 2),
        "annual": {
            "spot_energy_usd": round(spot_annual, 2),
            "transmission_4cp_usd": round(cp_charge, 2),
            "bess_degradation_usd": round(deg_cost_annual, 2),
            "bess_amortized_capex_48e_usd": round(capex_annual, 2),
            "ercot_as_bess_credit_usd": round(as_bess_annual, 2),
            "ercot_as_clr_credit_usd": round(as_clr_annual, 2),
            "ercot_as_total_credit_usd": round(as_total_annual, 2),
            "total_cost_ex_as_usd": round(total_ex_as, 2),
            "total_net_cost_usd": round(total_net, 2),
            "operating_cost_ex_capex_usd": round(opex_net, 2),
            "operating_cost_ex_capex_ex_as_usd": round(opex_ex_as, 2),
        },
        "summer_4cp_season": {
            "intervals": int(np.sum(summer_mask)),
            "spot_energy_usd": round(spot_summer, 2),
            "transmission_4cp_annual_allocation_usd": round(cp_charge, 2),
            "bess_degradation_usd": round(deg_cost_summer, 2),
            "bess_prorated_capex_48e_usd": round(capex_summer, 2),
            "ercot_as_total_credit_usd": round(as_total_summer, 2),
            "season_net_cost_usd": round(
                spot_summer + cp_charge + deg_cost_summer + capex_summer - as_total_summer, 2
            ),
        },
        "invariants": inv,
    }


def write_focal_day_csv(
    out_path: Path,
    target_date: str,
    data: Dict[str, object],
    is_4cp_window: np.ndarray,
    cp_index_set: set,
    strat_arrays: Dict[str, Dict[str, np.ndarray]],
) -> Dict[str, object]:
    """Write 96-row 15-min trajectory CSV (`timestamp_cpt`) for a focal real ERCOT day."""
    dates: List[str] = data["dates"]
    hours: np.ndarray = data["hours"]
    intervals: np.ndarray = data["intervals"]
    tz_abbrs: List[str] = data["tz_abbrs"]
    prices: np.ndarray = data["prices"]
    t_amb: np.ndarray = data["t_amb"]
    rrs_15: np.ndarray = data["rrs_15"]
    ecrs_15: np.ndarray = data["ecrs_15"]
    dt = MARKET_PARAMS.dt_hours

    idxs = [i for i, d in enumerate(dates) if d == target_date]
    if len(idxs) != 96:
        raise ValueError(f"Expected 96 intervals on focal date {target_date}, found {len(idxs)}")
    day_tzs = sorted({tz_abbrs[i] for i in idxs})
    day_tz = day_tzs[0] if len(day_tzs) == 1 else "/".join(day_tzs)

    strat_order = ["baseline", "gpu_only", "bess_only", "physrule"]
    cum_spot = {s: 0.0 for s in strat_order}
    cum_deg_ppm = {s: 0.0 for s in strat_order}

    fieldnames = [
        "step_idx",
        "timestamp_cpt",
        "hour_frac",
        "delivery_date",
        "delivery_hour",
        "delivery_interval",
        "spp_usd_per_mwh",
        "t_amb_c",
        "rrs_mcpc_usd_per_mw_hr",
        "ecrs_mcpc_usd_per_mw_hr",
        "is_4cp_window",
        "is_exact_4cp_interval",
    ]
    for s in strat_order:
        fieldnames.extend(
            [
                f"{s}_net_mw",
                f"{s}_gpu_mw",
                f"{s}_batch_mw",
                f"{s}_bess_mw",
                f"{s}_freq_pct",
                f"{s}_latency_ms",
                f"{s}_temp_c",
                f"{s}_soc",
                f"{s}_step_deg_1e7",
                f"{s}_cum_deg_ppm",
                f"{s}_step_spot_usd",
                f"{s}_cum_spot_usd",
            ]
        )

    day_rows = []
    ts_labels: List[str] = []
    for k, i in enumerate(idxs):
        he = int(hours[i])
        iv = int(intervals[i])
        end_min = (he - 1) * 60 + iv * 15
        end_h, end_m = divmod(end_min, 60)
        ts_label = f"{end_h:02d}:{end_m:02d}"
        ts_labels.append(ts_label)
        row: Dict[str, object] = {
            "step_idx": k,
            "timestamp_cpt": ts_label,
            "hour_frac": round(end_min / 60.0, 2),
            "delivery_date": dates[i],
            "delivery_hour": he,
            "delivery_interval": iv,
            "spp_usd_per_mwh": round(float(prices[i]), 2),
            "t_amb_c": round(float(t_amb[i]), 2),
            "rrs_mcpc_usd_per_mw_hr": round(float(rrs_15[i]), 2),
            "ecrs_mcpc_usd_per_mw_hr": round(float(ecrs_15[i]), 2),
            "is_4cp_window": int(bool(is_4cp_window[i])),
            "is_exact_4cp_interval": int(i in cp_index_set),
        }
        for s in strat_order:
            arr = strat_arrays[s]
            net_mw = float(arr["net_kw"][i]) / 1000.0
            gpu_mw = float(arr["gpu_kw"][i]) / 1000.0
            batch_mw = float(arr["batch_kw"][i]) / 1000.0
            bess_mw = float(arr["bess_kw"][i]) / 1000.0
            f_pct = float(arr["freq_pct"][i])
            lat_ms = gpu_latency_ms(f_pct)
            temp_c = float(arr["temp_c"][i])
            soc = float(arr["soc"][i])
            step_deg_1e7 = float(arr["deg"][i]) * 1e7
            step_deg_ppm = float(arr["deg"][i]) * 1e6
            step_spot = net_mw * float(prices[i]) * dt
            cum_spot[s] += step_spot
            cum_deg_ppm[s] += step_deg_ppm

            row[f"{s}_net_mw"] = round(net_mw, 4)
            row[f"{s}_gpu_mw"] = round(gpu_mw, 4)
            row[f"{s}_batch_mw"] = round(batch_mw, 4)
            row[f"{s}_bess_mw"] = round(bess_mw, 4)
            row[f"{s}_freq_pct"] = round(f_pct, 1)
            row[f"{s}_latency_ms"] = round(lat_ms, 2)
            row[f"{s}_temp_c"] = round(temp_c, 2)
            row[f"{s}_soc"] = round(soc, 4)
            row[f"{s}_step_deg_1e7"] = round(step_deg_1e7, 3)
            row[f"{s}_cum_deg_ppm"] = round(cum_deg_ppm[s], 3)
            row[f"{s}_step_spot_usd"] = round(step_spot, 2)
            row[f"{s}_cum_spot_usd"] = round(cum_spot[s], 2)
        day_rows.append(row)

    with out_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(day_rows)

    day_prices = prices[idxs]
    day_temps = t_amb[idxs]
    min_p_pos = int(np.argmin(day_prices))
    max_p_pos = int(np.argmax(day_prices))
    summary = {
        "date": target_date,
        "timezone": day_tz,
        "intervals": len(idxs),
        "spp_min_usd_mwh": round(float(day_prices[min_p_pos]), 2),
        "spp_min_timestamp_cpt": f"{ts_labels[min_p_pos]} {day_tz}",
        "spp_mean_usd_mwh": round(float(np.mean(day_prices)), 2),
        "spp_max_usd_mwh": round(float(day_prices[max_p_pos]), 2),
        "spp_max_timestamp_cpt": f"{ts_labels[max_p_pos]} {day_tz}",
        "negative_intervals_count": int(np.sum(day_prices < 0.0)),
        "t_amb_min_c": round(float(np.min(day_temps)), 2),
        "t_amb_max_c": round(float(np.max(day_temps)), 2),
        "strategies": {},
    }
    for s in strat_order:
        arr = strat_arrays[s]
        st_sum = {
            "daily_spot_usd": round(cum_spot[s], 2),
            "daily_deg_ppm": round(cum_deg_ppm[s], 3),
            "peak_net_mw": round(float(np.max(arr["net_kw"][idxs])) / 1000.0, 3),
            "min_net_mw": round(float(np.min(arr["net_kw"][idxs])) / 1000.0, 3),
            "max_temp_c": round(float(np.max(arr["temp_c"][idxs])), 2),
            "min_soc": round(float(np.min(arr["soc"][idxs])), 4),
            "max_soc": round(float(np.max(arr["soc"][idxs])), 4),
        }
        if any(i in cp_index_set for i in idxs):
            cp_i = next(i for i in idxs if i in cp_index_set)
            st_sum["net_mw_at_exact_4cp"] = round(float(arr["net_kw"][cp_i]) / 1000.0, 3)
            st_sum["soc_at_exact_4cp"] = round(float(arr["soc"][cp_i]), 4)
        summary["strategies"][s] = st_sum
    return summary


def run_all() -> Dict[str, object]:
    t0 = time.perf_counter()
    data = load_real_datasets()
    n: int = data["n"]
    dates: List[str] = data["dates"]
    hours: np.ndarray = data["hours"]
    prices: np.ndarray = data["prices"]
    t_amb: np.ndarray = data["t_amb"]
    rrs_15: np.ndarray = data["rrs_15"]
    ecrs_15: np.ndarray = data["ecrs_15"]
    cp_indices: List[int] = data["cp_indices"]

    months = np.array([int(d.split("/")[0]) for d in dates], dtype=np.int32)
    summer_mask = (months >= 6) & (months <= 9)

    day_indices: Dict[str, List[int]] = defaultdict(list)
    for i, d in enumerate(dates):
        day_indices[d].append(i)

    is_4cp_day: Dict[str, bool] = {}
    for d, idxs in day_indices.items():
        m = int(d.split("/")[0])
        aft_temps = [
            float(t_amb[i])
            for i in idxs
            if MARKET_PARAMS.alert_4cp_he_start <= int(hours[i]) <= MARKET_PARAMS.alert_4cp_he_end
        ]
        is_4cp_day[d] = (6 <= m <= 9) and (max(aft_temps) >= MARKET_PARAMS.alert_4cp_temp_c)

    is_4cp_window = np.array(
        [
            is_4cp_day[dates[i]]
            and (MARKET_PARAMS.alert_4cp_he_start <= int(hours[i]) <= MARKET_PARAMS.alert_4cp_he_end)
            for i in range(n)
        ],
        dtype=bool,
    )
    assert all(bool(is_4cp_window[idx]) for idx in cp_indices), (
        "Causal 4CP alert rule must cover all 4 official 2024 4CP intervals"
    )

    # Workload & GPU schedules
    b_flat = np.full(n, GPU_PARAMS.batch_avg_kw, dtype=np.float64)
    b_shifted = build_shifted_batch_schedule(dates, prices, t_amb, is_4cp_window)
    assert abs(float(np.sum(b_flat) - np.sum(b_shifted))) < 1e-6, "Batch compute must be 100% conserved"

    f_base = np.full(n, GPU_PARAMS.f_max_pct, dtype=np.float64)
    f_dvfs = np.where(
        is_4cp_window | (prices > MARKET_PARAMS.dvfs_price_threshold_usd_mwh),
        GPU_PARAMS.f_slo_safe_pct,
        GPU_PARAMS.f_max_pct,
    )
    # Counterfactual Carrier A Deadlock check: GPU-only forced to <= 3,500 kW during 4CP without BESS
    f_force_4cp = np.where(
        is_4cp_window,
        GPU_PARAMS.f_force_4cp_pct,  # P_gpu(62, 0) = 3,429.97 kW <= 3,500 kW, but L(62) = 124.52 ms > 115 ms SLO!
        np.where(
            prices > MARKET_PARAMS.dvfs_price_threshold_usd_mwh,
            GPU_PARAMS.f_slo_safe_pct,
            GPU_PARAMS.f_max_pct,
        ),
    )

    p_gpu_base = np.array([gpu_power_kw(float(f_base[i]), float(b_flat[i])) for i in range(n)], dtype=np.float64)
    p_gpu_dvfs = np.array([gpu_power_kw(float(f_dvfs[i]), float(b_shifted[i])) for i in range(n)], dtype=np.float64)
    p_gpu_force = np.array([gpu_power_kw(float(f_force_4cp[i]), float(b_shifted[i])) for i in range(n)], dtype=np.float64)

    t_base = simulate_thermal_trajectory(p_gpu_base, t_amb)
    t_dvfs = simulate_thermal_trajectory(p_gpu_dvfs, t_amb)
    t_force = simulate_thermal_trajectory(p_gpu_force, t_amb)

    # BESS trajectories
    zeros = np.zeros(n, dtype=np.float64)
    p_bess_only, soc_s_bo, soc_e_bo, deg_bess_only = simulate_bess_only_policy(
        dates, hours, prices, t_amb, is_4cp_day
    )
    p_bess_pr, soc_s_pr, soc_e_pr, deg_pr = simulate_physrule_bess_policy(
        dates, hours, prices, t_amb, is_4cp_day
    )

    net_base = p_gpu_base
    net_gpu_only = p_gpu_dvfs
    net_bess_only = p_gpu_base + p_bess_only
    net_physrule = p_gpu_dvfs + p_bess_pr

    # Summarize all 4 primary strategies + Carrier A forced-4CP counterfactual
    s_base = summarize_strategy(
        "baseline_gpu", "Baseline GPU (Unmanaged Fixed-Clock)",
        net_base, p_gpu_base, b_flat, zeros, f_base, t_base, zeros, zeros, zeros,
        prices, t_amb, is_4cp_window, rrs_15, cp_indices, summer_mask,
        has_bess=False, has_clr=False,
    )
    s_gpu = summarize_strategy(
        "gpu_only_dvfs", "GPU-Only DVFS + Batch Shifting (SLO-Safe)",
        net_gpu_only, p_gpu_dvfs, b_shifted, zeros, f_dvfs, t_dvfs, zeros, zeros, zeros,
        prices, t_amb, is_4cp_window, rrs_15, cp_indices, summer_mask,
        has_bess=False, has_clr=True,
    )
    s_bess = summarize_strategy(
        "bess_only", "BESS-Only (5 MW / 10 MWh, Positive-NPV Arb + 4CP)",
        net_bess_only, p_gpu_base, b_flat, p_bess_only, f_base, t_base, soc_s_bo, soc_e_bo, deg_bess_only,
        prices, t_amb, is_4cp_window, rrs_15, cp_indices, summer_mask,
        has_bess=True, has_clr=False,
    )
    s_pr = summarize_strategy(
        "physrule_tensor", "PhysRule Tensor (Lean-Certified GPU x BESS x ERCOT/s48E)",
        net_physrule, p_gpu_dvfs, b_shifted, p_bess_pr, f_dvfs, t_dvfs, soc_s_pr, soc_e_pr, deg_pr,
        prices, t_amb, is_4cp_window, rrs_15, cp_indices, summer_mask,
        has_bess=True, has_clr=True,
    )
    s_gpu_force = summarize_strategy(
        "gpu_only_force_4cp_counterfactual",
        "Counterfactual: GPU-Only Forced to <=3.5 MW 4CP Cap (Violates SLO)",
        p_gpu_force, p_gpu_force, b_shifted, zeros, f_force_4cp, t_force, zeros, zeros, zeros,
        prices, t_amb, is_4cp_window, rrs_15, cp_indices, summer_mask,
        has_bess=False, has_clr=True,
    )

    # Compute exact percentage reductions vs Baseline
    base_net = s_base["annual"]["total_net_cost_usd"]
    base_opex = s_base["annual"]["operating_cost_ex_capex_usd"]
    for s in [s_base, s_gpu, s_bess, s_pr, s_gpu_force]:
        s["annual"]["pct_reduction_vs_baseline_net"] = round(
            100.0 * (base_net - s["annual"]["total_net_cost_usd"]) / base_net, 2
        )
        s["annual"]["pct_reduction_vs_baseline_ex_as"] = round(
            100.0 * (base_net - s["annual"]["total_cost_ex_as_usd"]) / base_net, 2
        )
        s["annual"]["pct_reduction_vs_baseline_opex"] = round(
            100.0 * (base_opex - s["annual"]["operating_cost_ex_capex_usd"]) / base_opex, 2
        )

    # Sanity assertions mirroring Lean 4 theorems (never forcing greenfield < infeasible GPU-only!)
    assert not s_base["invariants"]["all_invariants_certified"]
    assert not s_gpu["invariants"]["inv4_ercot_4cp_cap_met"], (
        "Carrier A deadlock: SLO-safe GPU-only cannot meet 3.5 MW 4CP cap"
    )
    assert s_gpu_force["invariants"]["slo_violations_count"] == 876, (
        "Carrier A deadlock: forcing <=3.5 MW breaches SLO on all 876 4CP alert intervals"
    )
    assert not s_bess["invariants"]["inv3_bess_soc_and_deg_safe"], (
        "Carrier B deadlock: uncoordinated BESS breaches step-stress redline"
    )
    assert not s_bess["invariants"]["inv4_ercot_4cp_cap_met"], (
        "Carrier B deadlock: 2-hr BESS drains before 17:00 CDT 4CP"
    )
    assert s_pr["invariants"]["all_invariants_certified"], "PhysRule tensor must certify ALL 4 invariants"
    assert s_pr["annual"]["total_net_cost_usd"] < s_base["annual"]["total_net_cost_usd"]
    assert s_pr["annual"]["total_net_cost_usd"] < s_bess["annual"]["total_net_cost_usd"]
    assert s_pr["annual"]["operating_cost_ex_capex_usd"] < s_gpu["annual"]["operating_cost_ex_capex_usd"]

    # Export focal-day 96-interval trajectory CSVs (`timestamp_cpt`)
    strat_arrays = {
        "baseline": {"net_kw": net_base, "gpu_kw": p_gpu_base, "batch_kw": b_flat, "bess_kw": zeros, "freq_pct": f_base, "temp_c": t_base, "soc": zeros, "deg": zeros},
        "gpu_only": {"net_kw": net_gpu_only, "gpu_kw": p_gpu_dvfs, "batch_kw": b_shifted, "bess_kw": zeros, "freq_pct": f_dvfs, "temp_c": t_dvfs, "soc": zeros, "deg": zeros},
        "bess_only": {"net_kw": net_bess_only, "gpu_kw": p_gpu_base, "batch_kw": b_flat, "bess_kw": p_bess_only, "freq_pct": f_base, "temp_c": t_base, "soc": soc_e_bo, "deg": deg_bess_only},
        "physrule": {"net_kw": net_physrule, "gpu_kw": p_gpu_dvfs, "batch_kw": b_shifted, "bess_kw": p_bess_pr, "freq_pct": f_dvfs, "temp_c": t_dvfs, "soc": soc_e_pr, "deg": deg_pr},
    }
    cp_index_set = set(cp_indices)
    focal_4cp_summary = write_focal_day_csv(
        DATA_DIR / "trajectories_4cp_peak.csv",
        MARKET_PARAMS.focal_4cp_peak_date,
        data, is_4cp_window, cp_index_set, strat_arrays,
    )
    focal_neg_summary = write_focal_day_csv(
        DATA_DIR / "trajectories_neg_price.csv",
        MARKET_PARAMS.focal_neg_price_date,
        data, is_4cp_window, cp_index_set, strat_arrays,
    )

    # Honest sensitivity analysis (CAPEX, s48E ITC, whole-hour RRS vs ECRS-only vs Ex-AS, brownfield OpEx)
    # Use unrounded float totals so every sensitivity case matches strategy totals to the exact cent.
    pr_fade = float(np.sum(deg_pr))
    pr_spot = float(np.sum(net_physrule * prices * MARKET_PARAMS.dt_hours / 1000.0))
    pr_cp = float(s_pr["invariants"]["cp4_avg_kw"]) * MARKET_PARAMS.tariff_4cp_usd_per_kw_yr
    pr_rev_bess, pr_rev_clr = compute_as_revenue_series(
        p_bess_pr, soc_s_pr, soc_e_pr, f_dvfs, is_4cp_window, rrs_15, has_bess=True, has_clr=True
    )
    pr_as_clr = float(np.sum(pr_rev_clr))
    pr_as_rrs = float(np.sum(pr_rev_bess)) + pr_as_clr
    pr_as_ecrs_bess = compute_hourly_ecrs_only_revenue(
        p_bess_pr, soc_s_pr, soc_e_pr, is_4cp_window, ecrs_15
    )
    pr_as_ecrs_total = pr_as_ecrs_bess + pr_as_clr
    pr_deg = (pr_fade / BESS_PARAMS.eol_fade_frac) * BESS_PARAMS.pack_replacement_cost_usd
    gpu_net_exact = float(np.sum(net_gpu_only * prices * MARKET_PARAMS.dt_hours / 1000.0)) + (
        float(s_gpu["invariants"]["cp4_avg_kw"]) * MARKET_PARAMS.tariff_4cp_usd_per_kw_yr
    ) - pr_as_clr
    gpu_ex_as_exact = gpu_net_exact + pr_as_clr
    base_net_exact = float(np.sum(net_base * prices * MARKET_PARAMS.dt_hours / 1000.0)) + (
        float(s_base["invariants"]["cp4_avg_kw"]) * MARKET_PARAMS.tariff_4cp_usd_per_kw_yr
    )

    def fmt_signed_usd(val: float) -> str:
        return f"+${val:,.0f}" if val >= 0 else f"-${abs(val):,.0f}"

    def capex_case(
        occ_kw: float,
        itc: float,
        include_as: bool,
        keep_deg_cost: bool = False,
        custom_as_usd: float | None = None,
    ) -> Dict[str, float]:
        net_cap = BESS_PARAMS.p_max_kw * occ_kw * (1.0 - itc)
        ann_cap = net_cap * BESS_PARAMS.crf
        if keep_deg_cost:
            deg_c = pr_deg
        else:
            deg_c = (pr_fade / BESS_PARAMS.eol_fade_frac) * (net_cap * BESS_PARAMS.pack_replacement_share)
        as_credit = (custom_as_usd if custom_as_usd is not None else pr_as_rrs) if include_as else 0.0
        tot = pr_spot + pr_cp + deg_c + ann_cap - as_credit
        return {
            "annualized_bess_capex_usd": round(ann_cap, 2),
            "physrule_total_cost_usd": round(tot, 2),
            "pct_vs_baseline": round(100.0 * (base_net_exact - tot) / base_net_exact, 2),
            "delta_vs_gpu_only_usd": round(tot - (gpu_net_exact if include_as else gpu_ex_as_exact), 2),
        }

    opex_save_vs_gpu = s_gpu["annual"]["operating_cost_ex_capex_usd"] - s_pr["annual"]["operating_cost_ex_capex_usd"]
    opex_save_vs_base = s_base["annual"]["operating_cost_ex_capex_usd"] - s_pr["annual"]["operating_cost_ex_capex_usd"]
    greenfield_delta_vs_gpu = s_pr["annual"]["total_net_cost_usd"] - s_gpu["annual"]["total_net_cost_usd"]
    no_as_case = capex_case(BESS_PARAMS.occ_usd_per_kw, 0.30, False)
    no_itc_case = capex_case(BESS_PARAMS.occ_usd_per_kw, 0.00, True)
    ecrs_only_case = capex_case(BESS_PARAMS.occ_usd_per_kw, 0.30, True, custom_as_usd=pr_as_ecrs_total)
    adv_case = capex_case(737.3894, 0.30, True)

    if greenfield_delta_vs_gpu > 0:
        gf_phrase = (
            f"carries an honest +${greenfield_delta_vs_gpu:,.0f}/yr "
            f"(+{100.0 * greenfield_delta_vs_gpu / gpu_net_exact:.2f}%) greenfield compliance premium vs "
            f"infeasible GPU-Only DVFS (which breaches the 3.50 MW 4CP cap at 4.53 MW), while saving "
            f"${base_net - s_pr['annual']['total_net_cost_usd']:,.0f}/yr "
            f"(-{s_pr['annual']['pct_reduction_vs_baseline_net']:.2f}%) vs Baseline and "
            f"${s_bess['annual']['total_net_cost_usd'] - s_pr['annual']['total_net_cost_usd']:,.0f}/yr vs BESS-Only"
        )
    else:
        gf_phrase = (
            f"beats even infeasible GPU-Only DVFS by ${-greenfield_delta_vs_gpu:,.0f}/yr on all-in "
            f"annualized cost while certifying all 4 invariants"
        )

    sensitivity = {
        "notes": (
            f"Strict whole-hour ERCOT DAM Ancillary Service settlement (single committed hourly DAM RRS "
            f"service with zero ex-post RRS/ECRS switching, zero award during 4CP or BESS-charging hours, "
            f"whole-hour min inverter headroom & 1-hr sustained energy reserve across start/end of all 4 "
            f"intervals, and whole-hour full-clock GPU CLR = {clr_rrs_committed_mw():.2f} MW at 80% capture). "
            f"On direct operating cost (Brownfield OpEx, e.g., Tier-III datacenters with pre-existing "
            f"Li-ion UPS/BESS at $0 incremental CAPEX), PhysRule saves ${opex_save_vs_gpu:,.0f}/yr vs "
            f"GPU-Only (${opex_save_vs_base:,.0f}/yr or -{s_pr['annual']['pct_reduction_vs_baseline_opex']:.2f}% "
            f"vs Baseline) while certifying all 4 invariants. On greenfield all-in annualized cost "
            f"(charging 100% of a brand-new 5 MW / 10 MWh BESS at NREL ATB 2024 2025 Moderate OCC "
            f"${BESS_PARAMS.occ_usd_per_kw:.2f}/kW with 30% IRA s48E ITC), PhysRule {gf_phrase}. Under "
            f"NREL ATB 2025 Advanced OCC ($737.39/kW), greenfield PhysRule reaches "
            f"{fmt_signed_usd(adv_case['delta_vs_gpu_only_usd'])}/yr vs infeasible GPU-Only. Without AS credit "
            f"({fmt_signed_usd(no_as_case['delta_vs_gpu_only_usd'])}/yr) or without s48E ITC "
            f"({fmt_signed_usd(no_itc_case['delta_vs_gpu_only_usd'])}/yr), the compliance premium reflects the "
            f"true physical cost of guaranteeing <=3.50 MW 4CP compliance with zero LLM SLO violations."
        ),
        "as_settlement_methodology": {
            "bess_service": "Single committed hourly DAM RRS (1-hr sustained energy reserve, zero ex-post RRS/ECRS switching)",
            "bess_exclusions": "0 MW in any hour containing a 4CP alert OR any 15-min BESS charging interval (p_bess > 0)",
            "bess_hourly_mw_rule": "min_{i in hour h} max(0, min(P_max - max(0, -p_bess[i]), (min(soc_start[i], soc_end[i]) - soc_min) * E_nom * eta_d / 1.0h))",
            "gpu_clr_service": "Whole-hour DAM RRS eligible ONLY when all 4 intervals of hour h have f == 100% and no 4CP alert",
            "gpu_clr_bid_mw": round(clr_rrs_committed_mw(), 4),
            "gpu_clr_bid_basis": f"25% of SLO-safe curtailable headroom ((P(100%)-P(75%))/1000 = {clr_curtailable_headroom_mw():.4f} MW)",
            "dam_capture_factor": MARKET_PARAMS.as_dam_capture_factor,
            "ecrs_only_single_service_bess_credit_usd": round(pr_as_ecrs_bess, 2),
        },
        "foresight_disclosure": {
            "dvfs_dispatch": "strictly causal (current-interval SPP > $35/MWh or active 4CP alert window)",
            "bess_dispatch": "strictly causal (current-interval SPP, SOC, hour-of-day, and daily 4CP alert flag)",
            "batch_scheduler": "24-hr intra-day price ranking (perfect daily price order; identical across gpu_only_dvfs and physrule_tensor)",
            "summer_4cp_alert_flag": "daily afternoon peak T_amb >= 34.5 C during Jun-Sep HE 16-18 (proxy for standard day-ahead 4CP weather alert)",
        },
        "base_case_atb2025_mod_30pct_itc_with_hourly_rrs": capex_case(BESS_PARAMS.occ_usd_per_kw, 0.30, True),
        "ecrs_only_single_service_atb2025_mod_30pct_itc": ecrs_only_case,
        "no_as_revenue_atb2025_mod_30pct_itc": no_as_case,
        "no_48e_itc_0pct_with_as": no_itc_case,
        "atb2024_moderate_occ_1058kw_30pct_itc_with_as": capex_case(1058.3689, 0.30, True),
        "atb2025_advanced_occ_737kw_30pct_itc_with_as": adv_case,
        "atb2025_mod_full_turnkey_with_gcc_1069kw_30pct_itc_with_as": capex_case(1068.8969, 0.30, True),
        "brownfield_existing_ups_bess_0_capex_with_as": capex_case(0.0, 0.30, True, keep_deg_cost=True),
        "tariff_4cp_60_usd_kw_yr_delta_physrule_vs_baseline_usd": round(
            (s_base["invariants"]["cp4_avg_kw"] - s_pr["invariants"]["cp4_avg_kw"]) * 60.0, 2
        ),
        "tariff_4cp_75_usd_kw_yr_delta_physrule_vs_baseline_usd": round(
            (s_base["invariants"]["cp4_avg_kw"] - s_pr["invariants"]["cp4_avg_kw"]) * 75.0, 2
        ),
    }

    elapsed = time.perf_counter() - t0
    results = {
        "metadata": {
            "dataset_year": 2024,
            "settlement_point": MARKET_PARAMS.settlement_point,
            "settlement_point_type": MARKET_PARAMS.settlement_point_type,
            "total_intervals_15min": n,
            "summer_4cp_intervals_15min": int(np.sum(summer_mask)),
            "hot_summer_4cp_alert_days": int(sum(is_4cp_day.values())),
            "hot_summer_4cp_alert_intervals": int(np.sum(is_4cp_window)),
            "utc_alignment_verification": data["utc_alignment_check"],
            "lz_west_2024_spp_stats": {
                "mean_usd_mwh": round(float(np.mean(prices)), 2),
                "median_usd_mwh": round(float(np.median(prices)), 2),
                "min_usd_mwh": round(float(np.min(prices)), 2),
                "max_usd_mwh": round(float(np.max(prices)), 2),
                "negative_intervals_count": int(np.sum(prices < 0.0)),
                "negative_intervals_pct": round(100.0 * float(np.mean(prices < 0.0)), 2),
            },
            "ercot_2024_as_stats": {
                "rrs_mean_usd_mw_hr": round(float(np.mean(rrs_15)), 2),
                "rrs_annual_usd_kw_yr": round(float(np.sum(rrs_15) * MARKET_PARAMS.dt_hours / 1000.0), 2),
                "ecrs_mean_usd_mw_hr": round(float(np.mean(ecrs_15)), 2),
                "ecrs_annual_usd_kw_yr": round(float(np.sum(ecrs_15) * MARKET_PARAMS.dt_hours / 1000.0), 2),
            },
            "abilene_2024_temp_stats": {
                "min_c": round(float(np.min(t_amb)), 2),
                "mean_c": round(float(np.mean(t_amb)), 2),
                "max_c": round(float(np.max(t_amb)), 2),
            },
            "official_ercot_2024_4cp": data["cp_meta"],
            "parameters": {
                "nodes_hgx_h100": GPU_PARAMS.nodes_hgx_h100,
                "total_h100_gpus": GPU_PARAMS.total_h100_gpus,
                "gpu_nameplate_mw": GPU_PARAMS.nameplate_it_kw / 1000.0,
                "gpu_interactive_mw": GPU_PARAMS.interactive_nominal_kw / 1000.0,
                "gpu_static_mw": GPU_PARAMS.p_static_kw / 1000.0,
                "gpu_dyn_mw": GPU_PARAMS.p_dyn_kw / 1000.0,
                "gpu_batch_avg_mw": GPU_PARAMS.batch_avg_kw / 1000.0,
                "bess_power_mw": BESS_PARAMS.p_max_kw / 1000.0,
                "bess_energy_mwh": BESS_PARAMS.e_nom_kwh / 1000.0,
                "bess_rte_pct": round(BESS_PARAMS.rte * 100.0, 2),
                "bess_soc_envelope": [BESS_PARAMS.soc_min, BESS_PARAMS.soc_max],
                "bess_gross_capex_usd": round(BESS_PARAMS.gross_capex_usd, 2),
                "bess_net_capex_48e_usd": round(BESS_PARAMS.net_capex_48e_usd, 2),
                "bess_annualized_net_capex_usd": round(BESS_PARAMS.annualized_net_capex_usd, 2),
                "tariff_4cp_usd_per_kw_yr": MARKET_PARAMS.tariff_4cp_usd_per_kw_yr,
                "cap_4cp_kw": MARKET_PARAMS.cap_4cp_kw,
                "dvfs_price_threshold_usd_mwh": MARKET_PARAMS.dvfs_price_threshold_usd_mwh,
                "as_dam_capture_factor": MARKET_PARAMS.as_dam_capture_factor,
                "clr_rrs_committed_mw": round(clr_rrs_committed_mw(), 4),
            },
            "lean4_alignment": lean_alignment_check(),
            "simulation_runtime_sec": round(elapsed, 3),
        },
        "strategies": {
            "baseline_gpu": s_base,
            "gpu_only_dvfs": s_gpu,
            "bess_only": s_bess,
            "physrule_tensor": s_pr,
        },
        "counterfactuals": {
            "gpu_only_force_4cp": s_gpu_force,
        },
        "focal_days": {
            "cp4_peak_day": focal_4cp_summary,
            "negative_price_day": focal_neg_summary,
        },
        "comparisons": {
            "physrule_vs_baseline_net_savings_usd": round(
                s_base["annual"]["total_net_cost_usd"] - s_pr["annual"]["total_net_cost_usd"], 2
            ),
            "physrule_vs_baseline_net_savings_pct": s_pr["annual"]["pct_reduction_vs_baseline_net"],
            "physrule_vs_baseline_opex_savings_usd": round(
                s_base["annual"]["operating_cost_ex_capex_usd"] - s_pr["annual"]["operating_cost_ex_capex_usd"], 2
            ),
            "physrule_vs_baseline_opex_savings_pct": s_pr["annual"]["pct_reduction_vs_baseline_opex"],
            "physrule_vs_bess_only_net_savings_usd": round(
                s_bess["annual"]["total_net_cost_usd"] - s_pr["annual"]["total_net_cost_usd"], 2
            ),
            "physrule_vs_bess_only_fade_reduction_factor": round(
                s_bess["invariants"]["annual_bess_fade_pct"] / s_pr["invariants"]["annual_bess_fade_pct"], 2
            ),
            "physrule_vs_bess_only_rainflow_fade_reduction_factor": round(
                s_bess["invariants"]["rainflow_annual_fade_pct"] / s_pr["invariants"]["rainflow_annual_fade_pct"], 2
            ),
            "physrule_vs_gpu_only_net_savings_usd": round(
                s_gpu["annual"]["total_net_cost_usd"] - s_pr["annual"]["total_net_cost_usd"], 2
            ),
            "physrule_vs_gpu_only_greenfield_delta_usd": round(
                s_pr["annual"]["total_net_cost_usd"] - s_gpu["annual"]["total_net_cost_usd"], 2
            ),
            "physrule_vs_gpu_only_opex_savings_usd": round(
                s_gpu["annual"]["operating_cost_ex_capex_usd"] - s_pr["annual"]["operating_cost_ex_capex_usd"], 2
            ),
        },
        "sensitivity": sensitivity,
    }

    out_json = DATA_DIR / "results_summary.json"
    with out_json.open("w") as f:
        json.dump(results, f, indent=2)
        f.write("\n")

    return results


def main() -> None:
    res = run_all()
    print(f"PhysRule 2024 ERCOT LZ_WEST Real-Data Simulation Complete ({res['metadata']['simulation_runtime_sec']:.3f}s)")
    print(
        f"{'Strategy':22s} | {'Spot $':>10s} | {'4CP $':>8s} | {'Deg $':>8s} | {'s48E $':>8s} | "
        f"{'AS -$':>8s} | {'Net Total $':>11s} | {'OpEx $':>10s} | {'4CP kW':>7s} | {'Cert':>4s}"
    )
    print("-" * 124)
    for k in ["baseline_gpu", "gpu_only_dvfs", "bess_only", "physrule_tensor"]:
        s = res["strategies"][k]
        a = s["annual"]
        inv = s["invariants"]
        print(
            f"{k:22s} | {a['spot_energy_usd']:10,.0f} | {a['transmission_4cp_usd']:8,.0f} | "
            f"{a['bess_degradation_usd']:8,.0f} | {a['bess_amortized_capex_48e_usd']:8,.0f} | "
            f"{a['ercot_as_total_credit_usd']:8,.0f} | {a['total_net_cost_usd']:11,.0f} | "
            f"{a['operating_cost_ex_capex_usd']:10,.0f} | {inv['cp4_avg_kw']:7.1f} | "
            f"{'PASS' if inv['all_invariants_certified'] else 'FAIL':>4s}"
        )
    cf = res["counterfactuals"]["gpu_only_force_4cp"]
    print(
        f"Counterfactual GPU-only forced <=3.5 MW 4CP: 4CP={cf['invariants']['cp4_avg_kw']:.1f} kW, "
        f"SLO violations={cf['invariants']['slo_violations_count']} (max latency={cf['invariants']['max_latency_ms']:.2f} ms > 115 ms)"
    )
    bo_inv = res["strategies"]["bess_only"]["invariants"]
    pr_inv = res["strategies"]["physrule_tensor"]["invariants"]
    print(
        f"Dual Wear Audit | BESS-Only: step={bo_inv['annual_bess_fade_pct']:.4f}% ({bo_inv['deg_redline_violations_count']} redlines), "
        f"Rainflow={bo_inv['rainflow_annual_fade_pct']:.4f}%, thru={bo_inv['annual_throughput_mwh']:.1f} MWh | "
        f"PhysRule: step={pr_inv['annual_bess_fade_pct']:.4f}% ({pr_inv['deg_redline_violations_count']} redlines), "
        f"Rainflow={pr_inv['rainflow_annual_fade_pct']:.4f}%, thru={pr_inv['annual_throughput_mwh']:.1f} MWh"
    )


if __name__ == "__main__":
    main()
