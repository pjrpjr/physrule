"""Core physics ODEs, battery degradation, market settlement, and formal invariant checkers.

Every physical step equation mirrors the Lean 4 specification in `lean/PhysRule/`:
- SiliconGPU: 25% static/host + 75% cubic DVFS power, memory-bound LLM decode latency SLO,
  discrete thermal RC ODE covering full Abilene [-15.1 C, 44.0 C] range with 10 C CDU floor.
- LithiumBESS: signed PCC SOC envelope, discrete 15-min C-rate^2/step-flux x Arrhenius wear
  proxy (matching Lean 4's step-additive invariant) PLUS an independent ASTM E1049 Rainflow
  cycle-counting + Xu et al. (2018) nonlinear DoD stress x Arrhenius cross-check.
- ERCOTMarket: 15-min RTM SPP settlement, 4CP demand charge, strict whole-hour ERCOT DAM
  Ancillary Service settlement (single-service hourly DAM RRS for BESS and whole-hour GPU CLR,
  zero ex-post RRS/ECRS switching, zero charging-hour credit, zero double counting).
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple
import numpy as np

from .params import BESS_PARAMS, GPU_PARAMS, MARKET_PARAMS, clr_rrs_committed_mw


def gpu_power_kw(freq_pct: float, batch_kw: float) -> float:
    """25% non-DVFS static/host/HBM3/NVSwitch floor + 75% cubic DVFS dynamic power + batch [kW]."""
    return GPU_PARAMS.p_static_kw + GPU_PARAMS.p_dyn_kw * ((freq_pct / 100.0) ** 3) + batch_kw


def gpu_latency_ms(freq_pct: float) -> float:
    """Memory-bandwidth-dominated LLM decode p99 tail latency as a function of SM clock [ms]."""
    return GPU_PARAMS.l_mem_ms + GPU_PARAMS.l_comp_ms * (100.0 / freq_pct)


def thermal_rc_step(t_curr_c: float, p_gpu_kw: float, t_amb_c: float) -> float:
    """Discrete forward-Euler thermal RC inertia step (alpha = G_cool * dt / C_th = 0.5).

    Clamps effective sink temperature at `t_coolant_min_c = 10.0 C` (freeze-protected
    datacenter CDU coolant loop), matching Lean 4 `SiliconGPU.lean` (`tEff` clamp).
    """
    alpha = (GPU_PARAMS.g_cool_kw_per_k * MARKET_PARAMS.dt_hours) / GPU_PARAMS.c_th_kwh_per_k
    t_sink_c = max(GPU_PARAMS.t_coolant_min_c, float(t_amb_c))
    t_ss = t_sink_c + p_gpu_kw / GPU_PARAMS.g_cool_kw_per_k
    return t_curr_c + alpha * (t_ss - t_curr_c)


def simulate_thermal_trajectory(p_gpu_kw_arr: np.ndarray, t_amb_c_arr: np.ndarray) -> np.ndarray:
    """Integrate the GPU cluster thermal RC ODE over all 15-minute intervals."""
    n = len(p_gpu_kw_arr)
    temp_c = np.empty(n, dtype=np.float64)
    t_sink0 = max(GPU_PARAMS.t_coolant_min_c, float(t_amb_c_arr[0]))
    t_curr = t_sink0 + float(p_gpu_kw_arr[0]) / GPU_PARAMS.g_cool_kw_per_k
    for i in range(n):
        t_curr = thermal_rc_step(t_curr, float(p_gpu_kw_arr[i]), float(t_amb_c_arr[i]))
        temp_c[i] = t_curr
    return temp_c


def arrhenius_stress(t_cell_c: float) -> float:
    """Arrhenius thermal acceleration factor Phi_T(T) relative to T_ref = 25 C."""
    t_eff = max(BESS_PARAMS.t_cell_min_c, float(t_cell_c))
    t_ref_k = 273.15 + BESS_PARAMS.t_ref_c
    t_k = 273.15 + t_eff
    return math.exp(BESS_PARAMS.ea_over_r_k * (1.0 / t_ref_k - 1.0 / t_k))


def bess_step(
    soc: float,
    p_cmd_kw: float,
    t_amb_c: float,
    dt_h: float = MARKET_PARAMS.dt_hours,
) -> Tuple[float, float, float, float]:
    """Execute one physical 15-min BESS step under signed PCC convention (+charge, -discharge).

    Wear metric (`step_deg_frac`):
        Discrete 15-min C-rate^2 / step-flux x Arrhenius wear proxy:
        `step_deg_frac = k_dod_quad * dSOC_15m^2 * Phi_T(T_cell)`, matched 1-to-1 with the
        step-additive formal invariant in Lean 4 `LithiumBESS.lean`. Paired independently
        with ASTM E1049 Rainflow DoD cycle counting (`rainflow_cycles`) for full-year reporting.

    Returns:
        (p_actual_kw, soc_next, dsoc, step_deg_frac)
    """
    e_nom = BESS_PARAMS.e_nom_kwh
    eta_c = BESS_PARAMS.eta_c
    eta_d = BESS_PARAMS.eta_d

    if p_cmd_kw > 0.0:
        max_charge_kw = max(0.0, (BESS_PARAMS.soc_max - soc) * e_nom / (eta_c * dt_h))
        p_actual = min(p_cmd_kw, max_charge_kw, BESS_PARAMS.p_max_kw)
        dsoc = (eta_c * p_actual * dt_h) / e_nom
    elif p_cmd_kw < 0.0:
        max_discharge_kw = max(0.0, (soc - BESS_PARAMS.soc_min) * e_nom * eta_d / dt_h)
        d_kw = min(-p_cmd_kw, max_discharge_kw, BESS_PARAMS.p_max_kw)
        p_actual = -d_kw
        dsoc = -(d_kw * dt_h) / (eta_d * e_nom)
    else:
        p_actual = 0.0
        dsoc = 0.0

    soc_next = soc + dsoc
    # Numerical guard for floating-point rounding right on the boundary
    soc_next = min(BESS_PARAMS.soc_max, max(BESS_PARAMS.soc_min, soc_next))
    phi_t = arrhenius_stress(t_amb_c)
    step_deg_frac = BESS_PARAMS.k_dod_quad * (dsoc ** 2) * phi_t
    return p_actual, soc_next, dsoc, step_deg_frac


def rainflow_cycles(
    soc_start: np.ndarray,
    soc_end: np.ndarray,
    t_amb_c: np.ndarray,
) -> Dict[str, object]:
    """ASTM E1049 Rainflow cycle-counting + Xu et al. (2018) nonlinear DoD stress x Arrhenius.

    Extracts exact full cycles (`count=1.0`) and residual half-cycles (`count=0.5`) from the
    full SOC trajectory `[soc_start[0], soc_end[0], ..., soc_end[N-1]]` via the standard
    3-point turning-point stack algorithm (ASTM E1049-85 Section 5.4.4), verifies exact SOC
    path-length conservation `sum(2 * count * DoD) == sum(|dSOC|)`, and evaluates cycle aging:
        `D_rf = sum_k count_k * (k_d1 * DoD_k^k_d2) * mean_Phi_T(cycle_k)`
    calibrated to commercial utility LFP (5,000 full 100%-DoD cycles at 25 C to 20% EOL fade;
    `k_d1 = 4.0e-5`, `k_d2 = 2.03` per Xu et al., IEEE Trans. Smart Grid 2018).
    """
    n = len(soc_end)
    soc_full = np.empty(n + 1, dtype=np.float64)
    soc_full[0] = float(soc_start[0])
    soc_full[1:] = soc_end

    # Collapse consecutive flat points while retaining exact time index
    pts: List[Tuple[float, int]] = [(float(soc_full[0]), 0)]
    for i in range(1, n + 1):
        val = float(soc_full[i])
        if abs(val - pts[-1][0]) > 1e-12:
            pts.append((val, i))

    if len(pts) < 2:
        return {
            "rainflow_annual_fade_frac": 0.0,
            "rainflow_annual_fade_pct": 0.0,
            "rainflow_implied_cycling_life_years": None,
            "rainflow_cycle_count": 0,
            "rainflow_full_equivalent_cycles": 0.0,
            "rainflow_mean_dod_pct": 0.0,
            "rainflow_max_dod_pct": 0.0,
        }

    # Extract strict local turning points (peaks & valleys) plus endpoints
    reversals: List[Tuple[float, int]] = [pts[0]]
    for k in range(1, len(pts) - 1):
        d1 = pts[k][0] - pts[k - 1][0]
        d2 = pts[k + 1][0] - pts[k][0]
        if (d1 > 0.0 and d2 < 0.0) or (d1 < 0.0 and d2 > 0.0):
            reversals.append(pts[k])
    reversals.append(pts[-1])

    # Standard ASTM E1049 3-point stack extraction
    stack: List[Tuple[float, int]] = []
    cycles: List[Tuple[float, float, int, int]] = []  # (count, dod, idx_a, idx_b)
    for pt in reversals:
        stack.append(pt)
        while len(stack) >= 3:
            y = abs(stack[-2][0] - stack[-3][0])
            x = abs(stack[-1][0] - stack[-2][0])
            if x < y:
                break
            if len(stack) == 3:
                cycles.append((0.5, y, stack[0][1], stack[1][1]))
                stack.pop(0)
            else:
                cycles.append((1.0, y, stack[-3][1], stack[-2][1]))
                stack.pop(-2)
                stack.pop(-2)

    for k in range(len(stack) - 1):
        y = abs(stack[k + 1][0] - stack[k][0])
        cycles.append((0.5, y, stack[k][1], stack[k + 1][1]))

    # Exact path-length conservation sanity check
    rf_path = sum(2.0 * cnt * dod for cnt, dod, _, _ in cycles)
    raw_path = float(np.sum(np.abs(np.diff(soc_full))))
    if abs(rf_path - raw_path) > 1e-8:
        raise AssertionError(
            f"ASTM E1049 Rainflow path conservation failed: rf={rf_path:.10f} vs raw={raw_path:.10f}"
        )

    phi_arr = np.array([arrhenius_stress(float(tc)) for tc in t_amb_c], dtype=np.float64)
    k_d1 = BESS_PARAMS.rainflow_k_d1
    k_d2 = BESS_PARAMS.rainflow_k_d2

    total_fade = 0.0
    weighted_dod_sum = 0.0
    total_count = 0.0
    max_dod = 0.0
    for cnt, dod, i0, i1 in cycles:
        lo, hi = (i0, i1) if i0 <= i1 else (i1, i0)
        if hi > lo:
            phi_mean = float(np.mean(phi_arr[lo:hi]))
        else:
            phi_mean = float(phi_arr[min(lo, n - 1)])
        total_fade += cnt * (k_d1 * (dod ** k_d2)) * phi_mean
        weighted_dod_sum += cnt * dod
        total_count += cnt
        if dod > max_dod:
            max_dod = dod

    return {
        "rainflow_annual_fade_frac": total_fade,
        "rainflow_annual_fade_pct": round(total_fade * 100.0, 4),
        "rainflow_implied_cycling_life_years": (
            round(BESS_PARAMS.eol_fade_frac / total_fade, 1) if total_fade > 0.0 else None
        ),
        "rainflow_cycle_count": len(cycles),
        "rainflow_full_equivalent_cycles": round(weighted_dod_sum, 2),
        "rainflow_mean_dod_pct": round(100.0 * weighted_dod_sum / total_count, 2) if total_count > 0.0 else 0.0,
        "rainflow_max_dod_pct": round(100.0 * max_dod, 2),
    }


def compute_as_revenue_series(
    p_bess_kw: np.ndarray,
    soc_start: np.ndarray,
    soc_end: np.ndarray,
    freq_pct_arr: np.ndarray,
    is_4cp_window: np.ndarray,
    rrs_mcpc: np.ndarray,
    has_bess: bool,
    has_clr: bool,
) -> Tuple[np.ndarray, np.ndarray]:
    """Strict whole-hour ERCOT DAM Ancillary Service settlement (single-service RRS + CLR).

    Eliminates ex-post 15-min RRS/ECRS cherry-picking and mid-hour commitment violations.
    Rules enforced identically across all strategies over every whole hour `h` (`4h..4h+3`):
    - **Zero 4CP conflict**: If ANY interval in hour `h` is a 4CP alert, both BESS DAM RRS and
      GPU DAM CLR hourly awards = `0 MW`.
    - **BESS DAM RRS (single committed hourly service — NO ex-post RRS/ECRS switching)**:
      If ANY interval in hour `h` has BESS charging (`p_bess > 0`), hourly award = `0 MW`.
      Otherwise, committed hourly MW is the tightest minimum across all 4 intervals of hour `h`
      evaluating both unused discharge inverter headroom `P_max - max(0, -p_bess[i])` AND
      1-hour sustained deliverable energy reserve `(min(soc_start[i], soc_end[i]) - soc_min)
      * E_nom * eta_d / 1.0 h`. Valued at `rrs_mcpc_h * 0.80` (conservative 80% DAM capture).
    - **GPU DAM CLR (RRS)**: Eligible ONLY if ALL 4 intervals of hour `h` operate at full
      baseline interactive clock (`f == 100%`, zero mid-hour DVFS trigger) with no 4CP alert.
      Committed hourly bid = `0.25 * (P(100%) - P(75%)) / 1000` (`0.8672 MW`, conservative 25%
      of SLO-safe curtailable headroom), valued at `rrs_mcpc_h * 0.80` (zero double counting).
    """
    n = len(p_bess_kw)
    if n % 4 != 0:
        raise ValueError(f"Expected multiple of 4 15-min intervals for hourly DAM AS, got {n}")

    rev_bess = np.zeros(n, dtype=np.float64)
    rev_clr = np.zeros(n, dtype=np.float64)
    cap_factor = MARKET_PARAMS.as_dam_capture_factor
    clr_mw = clr_rrs_committed_mw()

    for h in range(n // 4):
        s0 = 4 * h
        s1 = s0 + 4
        # Verify constant hourly DAM MCPC across the 4 intervals of hour h
        rrs_h = float(rrs_mcpc[s0])
        if np.max(np.abs(rrs_mcpc[s0:s1] - rrs_h)) > 1e-9:
            raise AssertionError(f"Non-constant hourly DAM RRS MCPC inside hour index {h}")

        if bool(np.any(is_4cp_window[s0:s1])):
            continue

        if has_bess and not bool(np.any(p_bess_kw[s0:s1] > 1e-9)):
            mw_candidates: List[float] = []
            for i in range(s0, s1):
                rem_mw = max(0.0, (BESS_PARAMS.p_max_kw - max(0.0, -float(p_bess_kw[i]))) / 1000.0)
                soc_worst = min(float(soc_start[i]), float(soc_end[i]))
                deliv_mw_1h = max(
                    0.0,
                    (soc_worst - BESS_PARAMS.soc_min)
                    * BESS_PARAMS.e_nom_kwh
                    * BESS_PARAMS.eta_d
                    / 1000.0
                    / 1.0,
                )
                mw_candidates.append(max(0.0, min(rem_mw, deliv_mw_1h)))
            mw_rrs_h = min(mw_candidates)
            rev_bess[s0:s1] = (cap_factor * mw_rrs_h * rrs_h) / 4.0

        if has_clr and bool(np.all(freq_pct_arr[s0:s1] >= 99.99)):
            rev_clr[s0:s1] = (cap_factor * clr_mw * rrs_h) / 4.0

    return rev_bess, rev_clr


def compute_hourly_ecrs_only_revenue(
    p_bess_kw: np.ndarray,
    soc_start: np.ndarray,
    soc_end: np.ndarray,
    is_4cp_window: np.ndarray,
    ecrs_mcpc: np.ndarray,
) -> float:
    """Single-service whole-hour DAM ECRS sensitivity (2-hr sustained energy reserve, no switching)."""
    n = len(p_bess_kw)
    if n % 4 != 0:
        raise ValueError(f"Expected multiple of 4 15-min intervals, got {n}")
    cap_factor = MARKET_PARAMS.as_dam_capture_factor
    total = 0.0
    for h in range(n // 4):
        s0 = 4 * h
        s1 = s0 + 4
        if bool(np.any(is_4cp_window[s0:s1])) or bool(np.any(p_bess_kw[s0:s1] > 1e-9)):
            continue
        ecrs_h = float(ecrs_mcpc[s0])
        mw_candidates = []
        for i in range(s0, s1):
            rem_mw = max(0.0, (BESS_PARAMS.p_max_kw - max(0.0, -float(p_bess_kw[i]))) / 1000.0)
            soc_worst = min(float(soc_start[i]), float(soc_end[i]))
            deliv_mw_2h = max(
                0.0,
                (soc_worst - BESS_PARAMS.soc_min)
                * BESS_PARAMS.e_nom_kwh
                * BESS_PARAMS.eta_d
                / 1000.0
                / 2.0,
            )
            mw_candidates.append(max(0.0, min(rem_mw, deliv_mw_2h)))
        total += cap_factor * min(mw_candidates) * ecrs_h
    return total


def evaluate_invariants(
    temp_c: np.ndarray,
    freq_pct: np.ndarray,
    soc_start: np.ndarray,
    soc_end: np.ndarray,
    p_bess_kw: np.ndarray,
    t_amb_c: np.ndarray,
    step_deg_frac: np.ndarray,
    net_kw: np.ndarray,
    cp_indices: List[int],
    has_bess: bool,
) -> Dict[str, object]:
    """Check all 4 cross-universe formal invariants matching Lean 4 TensorTheorem.lean."""
    lat_ms = np.array([gpu_latency_ms(float(f)) for f in freq_pct], dtype=np.float64)
    slo_violations = int(np.sum(lat_ms > GPU_PARAMS.l_slo_ms + 1e-9))
    min_temp_c = float(np.min(temp_c))
    max_temp_c = float(np.max(temp_c))
    thermal_ok = bool(
        (min_temp_c >= GPU_PARAMS.t_min_c - 1e-9)
        and (max_temp_c <= GPU_PARAMS.t_max_c + 1e-9)
    )
    slo_ok = bool(slo_violations == 0)

    cp_peaks_kw = [float(net_kw[idx]) for idx in cp_indices]
    cp_avg_kw = float(np.mean(cp_peaks_kw))
    cp_max_kw = float(np.max(cp_peaks_kw))
    ercot_4cp_ok = bool(cp_max_kw <= MARKET_PARAMS.cap_4cp_kw + 1e-6)

    if has_bess:
        soc_min_obs = float(min(np.min(soc_start), np.min(soc_end)))
        soc_max_obs = float(max(np.max(soc_start), np.max(soc_end)))
        soc_ok = bool(
            (soc_min_obs >= BESS_PARAMS.soc_min - 1e-9)
            and (soc_max_obs <= BESS_PARAMS.soc_max + 1e-9)
        )
        step_deg_1e7 = step_deg_frac * 1e7
        max_step_deg_1e7 = float(np.max(step_deg_1e7))
        deg_redline_violations = int(np.sum(step_deg_1e7 > BESS_PARAMS.step_deg_redline_1e7 + 1e-9))
        annual_fade_frac = float(np.sum(step_deg_frac))
        bess_deg_ok = bool(
            (deg_redline_violations == 0)
            and (annual_fade_frac <= BESS_PARAMS.annual_fade_budget_frac + 1e-9)
        )
        s48e_ok = bool(
            (BESS_PARAMS.e_nom_kwh >= BESS_PARAMS.min_48e_kwh) and BESS_PARAMS.pwa_compliant
        )
        rf = rainflow_cycles(soc_start, soc_end, t_amb_c)
        dt = MARKET_PARAMS.dt_hours
        annual_charge_mwh = float(np.sum(np.maximum(0.0, p_bess_kw) * dt / 1000.0))
        annual_discharge_mwh = float(np.sum(np.maximum(0.0, -p_bess_kw) * dt / 1000.0))
        annual_throughput_mwh = annual_charge_mwh + annual_discharge_mwh
    else:
        soc_min_obs = 0.0
        soc_max_obs = 0.0
        soc_ok = True
        max_step_deg_1e7 = 0.0
        deg_redline_violations = 0
        annual_fade_frac = 0.0
        bess_deg_ok = True
        s48e_ok = False  # No standalone storage asset eligible for s48E
        rf = {
            "rainflow_annual_fade_frac": 0.0,
            "rainflow_annual_fade_pct": 0.0,
            "rainflow_implied_cycling_life_years": None,
            "rainflow_cycle_count": 0,
            "rainflow_full_equivalent_cycles": 0.0,
            "rainflow_mean_dod_pct": 0.0,
            "rainflow_max_dod_pct": 0.0,
        }
        annual_charge_mwh = 0.0
        annual_discharge_mwh = 0.0
        annual_throughput_mwh = 0.0

    # Invariant 3: BESS SOC & shallow-step wear budget; Invariant 4: ERCOT 4CP cap & s48E compliance
    bess_inv_ok = bool(soc_ok and bess_deg_ok)
    market_inv_ok = bool(ercot_4cp_ok and (s48e_ok if has_bess else True))
    all_four_ok = bool(thermal_ok and slo_ok and bess_inv_ok and ercot_4cp_ok and (s48e_ok if has_bess else False))

    return {
        "inv1_silicon_thermal_safe": thermal_ok,
        "inv2_inference_slo_preserved": slo_ok,
        "inv3_bess_soc_and_deg_safe": bess_inv_ok,
        "inv4_ercot_4cp_cap_met": ercot_4cp_ok,
        "inv4_ira_48e_eligible": s48e_ok,
        "all_invariants_certified": all_four_ok,
        "min_gpu_temp_c": round(min_temp_c, 3),
        "max_gpu_temp_c": round(max_temp_c, 3),
        "max_latency_ms": round(float(np.max(lat_ms)), 3),
        "slo_violations_count": slo_violations,
        "min_soc": round(soc_min_obs, 4),
        "max_soc": round(soc_max_obs, 4),
        "wear_step_stress_label": "discrete 15-min C-rate^2 x Arrhenius step-stress proxy (Lean 4 matched)",
        "max_step_deg_1e7": round(max_step_deg_1e7, 3),
        "deg_redline_violations_count": deg_redline_violations,
        "annual_bess_fade_pct": round(annual_fade_frac * 100.0, 4),
        "implied_cycling_life_years": (
            round(BESS_PARAMS.eol_fade_frac / annual_fade_frac, 1)
            if has_bess and annual_fade_frac > 0.0
            else None
        ),
        "wear_rainflow_label": "ASTM E1049 Rainflow cycle-counting + Xu et al. (2018) DoD stress x Arrhenius",
        "rainflow_annual_fade_pct": rf["rainflow_annual_fade_pct"],
        "rainflow_implied_cycling_life_years": rf["rainflow_implied_cycling_life_years"],
        "rainflow_cycle_count": rf["rainflow_cycle_count"],
        "rainflow_full_equivalent_cycles": rf["rainflow_full_equivalent_cycles"],
        "rainflow_mean_dod_pct": rf["rainflow_mean_dod_pct"],
        "rainflow_max_dod_pct": rf["rainflow_max_dod_pct"],
        "annual_throughput_mwh": round(annual_throughput_mwh, 2),
        "annual_discharge_mwh": round(annual_discharge_mwh, 2),
        "annual_charge_mwh": round(annual_charge_mwh, 2),
        "cp4_monthly_peaks_kw": [round(x, 2) for x in cp_peaks_kw],
        "cp4_avg_kw": round(cp_avg_kw, 2),
        "cp4_max_kw": round(cp_max_kw, 2),
        "market_inv_ok": market_inv_ok,
    }
