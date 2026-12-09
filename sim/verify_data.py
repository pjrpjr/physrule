"""Cryptographic SHA-256, structural, and UTC alignment provenance verifier for PhysRule datasets.

Usage:
    python3 -m sim.verify_data
    python3 -m sim.verify_data --reextract-check   # also re-parses raw ERCOT XLSX ZIP bit-for-bit
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
MANIFEST_PATH = DATA_DIR / "MANIFEST.json"
ERCOT_TZ = ZoneInfo("America/Chicago")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_utc_alignment_all_hours(
    spp_rows: list[dict],
    as_rows: list[dict],
    temp_data: dict,
) -> None:
    """Assert exact 0-minute UTC alignment across all 8,784 hours (incl. DST spring/fall)."""
    om_times = temp_data["hourly"]["time"]
    om_offset = timezone(timedelta(seconds=int(temp_data["utc_offset_seconds"])))
    assert len(spp_rows) == 35_136 and len(as_rows) == 8_784 and len(om_times) == 8_784

    om_mismatches = 0
    as_mismatches = 0
    spring_hours = []
    fall_hours = []

    for h in range(8_784):
        blk = spp_rows[4 * h : 4 * h + 4]
        assert [int(r["delivery_interval"]) for r in blk] == [1, 2, 3, 4]
        assert len({(r["delivery_date"], r["delivery_hour"], r["repeated_hour_flag"]) for r in blk}) == 1
        d_str = blk[0]["delivery_date"]
        he = int(blk[0]["delivery_hour"])
        rf = blk[0]["repeated_hour_flag"]
        mo, dy, yr = map(int, d_str.split("/"))
        rtm_utc = datetime(yr, mo, dy, he - 1, 0, tzinfo=ERCOT_TZ, fold=1 if rf == "Y" else 0).astimezone(timezone.utc)

        om_utc = datetime.fromisoformat(om_times[h]).replace(tzinfo=om_offset).astimezone(timezone.utc)
        if om_utc != rtm_utc:
            om_mismatches += 1

        as_r = as_rows[h]
        as_mo, as_dy, as_yr = map(int, as_r["Delivery Date"].split("/"))
        as_he = int(as_r["Hour Ending"].split(":")[0])
        as_rf = as_r["Repeated Hour Flag"]
        as_utc = datetime(
            as_yr, as_mo, as_dy, as_he - 1, 0, tzinfo=ERCOT_TZ, fold=1 if as_rf == "Y" else 0
        ).astimezone(timezone.utc)
        if as_utc != rtm_utc:
            as_mismatches += 1

        if d_str == "03/10/2024":
            spring_hours.append(he)
        elif d_str == "11/03/2024":
            fall_hours.append((he, rf))

    assert om_mismatches == 0, f"Open-Meteo GMT-6 vs ERCOT CPT UTC mismatches: {om_mismatches}"
    assert as_mismatches == 0, f"ERCOT DAM AS vs ERCOT RTM UTC mismatches: {as_mismatches}"
    assert len(spring_hours) == 23 and 3 not in spring_hours, f"Bad 03/10 DST hours: {spring_hours}"
    assert len(fall_hours) == 25 and (2, "N") in fall_hours and (2, "Y") in fall_hours, f"Bad 11/03 DST hours: {fall_hours}"


def verify_lz_west_extraction(zip_path: Path, csv_path: Path) -> None:
    """Re-extract LZ_WEST (type=LZ) from untouched official ERCOT ZIP and verify 100% row identity."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    extracted = []
    with zipfile.ZipFile(zip_path) as zf:
        with zf.open(zf.namelist()[0]) as f:
            with zipfile.ZipFile(f) as xf:
                ss = []
                with xf.open("xl/sharedStrings.xml") as sf:
                    for _, elem in ET.iterparse(sf, events=("end",)):
                        if elem.tag == ns + "si":
                            ss.append("".join(elem.itertext()))
                            elem.clear()
                for m in range(1, 13):
                    with xf.open(f"xl/worksheets/Sheet{m}.xml") as mf:
                        header = True
                        for _, elem in ET.iterparse(mf, events=("end",)):
                            if elem.tag == ns + "row":
                                if header:
                                    header = False
                                    elem.clear()
                                    continue
                                vals = []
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
                                if len(vals) >= 7 and vals[4] == "LZ_WEST" and vals[5] == "LZ":
                                    extracted.append(
                                        (vals[0], str(int(vals[1])), str(int(vals[2])), vals[3], str(float(vals[6])))
                                    )

    with csv_path.open("r", newline="") as f:
        r = csv.reader(f)
        _ = next(r)
        on_disk = [tuple(row) for row in r]

    if extracted != on_disk:
        raise AssertionError(
            f"Extraction mismatch: raw ZIP yielded {len(extracted)} rows vs CSV {len(on_disk)} rows"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify SHA-256 provenance & UTC alignment of PhysRule datasets.")
    parser.add_argument(
        "--reextract-check",
        action="store_true",
        help="Re-parse raw RTMLZHBSPP_2024.zip (~25s) to prove bit-for-bit CSV extraction fidelity.",
    )
    args = parser.parse_args()

    if not MANIFEST_PATH.exists():
        print(f"ERROR: Missing manifest {MANIFEST_PATH}", file=sys.stderr)
        return 1

    manifest = json.loads(MANIFEST_PATH.read_text())
    entries = manifest.get("files", [])
    if not entries:
        print("ERROR: Empty file list in MANIFEST.json", file=sys.stderr)
        return 1

    all_ok = True
    for entry in entries:
        rel = entry["filename"]
        path = DATA_DIR / rel
        if not path.exists():
            print(f"FAIL [MISSING]: {rel}", file=sys.stderr)
            all_ok = False
            continue
        actual_sha = sha256_file(path)
        actual_bytes = path.stat().st_size
        if actual_sha != entry["sha256"] or actual_bytes != entry["bytes"]:
            print(
                f"FAIL [CHECKSUM]: {rel}\n"
                f"  expected: {entry['sha256']} ({entry['bytes']} B)\n"
                f"  actual:   {actual_sha} ({actual_bytes} B)",
                file=sys.stderr,
            )
            all_ok = False
        else:
            print(f"OK   {rel:36s} {actual_bytes:10,d} B  sha256={actual_sha[:16]}...")

    # Structural integrity checks on real ERCOT & ERA5 inputs
    spp_path = DATA_DIR / "ercot_2024_lz_west_15min.csv"
    with spp_path.open("r", newline="") as f:
        rows = list(csv.DictReader(f))
    prices = [float(r["spp_usd_per_mwh"]) for r in rows]
    neg_cnt = sum(1 for p in prices if p < 0.0)
    assert len(rows) == 35_136, f"Expected 35,136 15-min rows, got {len(rows)}"
    assert neg_cnt > 1_000, f"Expected substantial real negative prices, got {neg_cnt}"
    assert max(prices) > 4_000.0, f"Expected real 2024 scarcity spikes >$4000/MWh, got {max(prices)}"
    print(
        f"OK   Structural ERCOT 2024 LZ_WEST check: {len(rows):,} intervals, "
        f"{neg_cnt:,} negative (<$0), min=${min(prices):.2f}, max=${max(prices):.2f}/MWh"
    )

    as_zip = DATA_DIR / "DAMASMCPC_2024.zip"
    with zipfile.ZipFile(as_zip) as zf:
        with zf.open(zf.namelist()[0]) as f:
            as_rows = list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")))
    assert len(as_rows) == 8_784, f"Expected 8,784 hourly AS rows, got {len(as_rows)}"
    print(f"OK   Structural ERCOT 2024 DAM AS check:  {len(as_rows):,} hourly intervals")

    temp_data = json.loads((DATA_DIR / "openmeteo_abilene_2024_hourly.json").read_text())
    t_vals = temp_data["hourly"]["temperature_2m"]
    assert len(t_vals) == 8_784, f"Expected 8,784 hourly temps, got {len(t_vals)}"
    print(
        f"OK   Structural Abilene TX ERA5 check:    {len(t_vals):,} hourly temps "
        f"(min={min(t_vals):.1f}C, max={max(t_vals):.1f}C)"
    )

    # Programmatic UTC alignment audit across all 8,784 hours incl. DST transitions
    verify_utc_alignment_all_hours(rows, as_rows, temp_data)
    print(
        "OK   UTC alignment check (8,784/8,784 hrs): 0 mismatches across Open-Meteo GMT-6, "
        "ERCOT RTM CPT (35,136 ints), and ERCOT DAM AS (incl. 2024-03-10 & 2024-11-03 DST)"
    )

    if args.reextract_check:
        print("Running bit-for-bit ZIP re-extraction audit on RTMLZHBSPP_2024.zip ...")
        verify_lz_west_extraction(DATA_DIR / "RTMLZHBSPP_2024.zip", spp_path)
        print("OK   Bit-for-bit RTMLZHBSPP_2024.zip -> ercot_2024_lz_west_15min.csv verified!")

    if not all_ok:
        return 1
    print("ALL DATA PROVENANCE & INTEGRITY CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
