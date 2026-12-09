#!/usr/bin/env bash
# PhysRule 60-Second End-to-End Reproducibility & Verification Pipeline
#
# Executes all five verification stages deterministically:
#   Step 1: Cryptographic SHA-256 provenance verification of real ERCOT & ERA5 datasets
#   Step 2: Pure Lean 4 kernel build (`lake build`) + `#print axioms` gate (0 sorryAx)
#   Step 3: Full-year 2024 4-way physics-economics ODE simulation (35,136 real intervals)
#   Step 4: Publication-grade 300-DPI figure generation (fig1, fig2, fig3)
#   Step 5: Verification summary table & wall-clock timing receipt
#
# Usage:
#   ./reproduce.sh                  # Full end-to-end build & verification (<60s)
#   ./reproduce.sh --clean-lean     # Also runs `lake clean` before `lake build`
#   ./reproduce.sh --reextract      # Also re-parses raw 14.3 MB ERCOT XLSX ZIP bit-for-bit

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$REPO_ROOT"

CLEAN_LEAN=0
REEXTRACT=0
for arg in "$@"; do
  case "$arg" in
    --clean-lean) CLEAN_LEAN=1 ;;
    --reextract|--reextract-check) REEXTRACT=1 ;;
    -h|--help)
      sed -n '2,16p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown argument: $arg" >&2
      exit 2
      ;;
  esac
done

START_TS="$(python3 -c 'import time; print(f"{time.monotonic():.6f}")')"

# Locate Lake / Lean 4 toolchain cleanly across macOS Homebrew and Linux elan
if command -v lake >/dev/null 2>&1; then
  LAKE_BIN="$(command -v lake)"
elif [[ -x /opt/homebrew/bin/lake ]]; then
  LAKE_BIN="/opt/homebrew/bin/lake"
elif [[ -x "$HOME/.elan/bin/lake" ]]; then
  LAKE_BIN="$HOME/.elan/bin/lake"
else
  echo "ERROR: Lean 4 'lake' binary not found in PATH, /opt/homebrew/bin, or ~/.elan/bin." >&2
  exit 1
fi

run_py_numpy() {
  if python3 -c "import numpy" >/dev/null 2>&1; then
    python3 "$@"
  elif command -v uv >/dev/null 2>&1; then
    uv run --quiet --with numpy python "$@"
  else
    echo "ERROR: numpy not available in python3 and 'uv' is not installed." >&2
    exit 1
  fi
}

run_py_mpl() {
  if python3 -c "import matplotlib, numpy" >/dev/null 2>&1; then
    python3 "$@"
  elif command -v uv >/dev/null 2>&1; then
    if uv python find 3.12 >/dev/null 2>&1; then
      uv run --quiet --python 3.12 --with matplotlib --with numpy python "$@"
    else
      uv run --quiet --with matplotlib --with numpy python "$@"
    fi
  else
    echo "ERROR: matplotlib/numpy not available in python3 and 'uv' is not installed." >&2
    exit 1
  fi
}

hr() {
  printf '%s\n' "================================================================================"
}

hr
echo "PhysRule End-to-End Verification Pipeline"
echo "Repository : $REPO_ROOT"
echo "Lean Tool  : $("$LAKE_BIN" --version)"
hr

# ------------------------------------------------------------------------------
# Step 1: Cryptographic SHA-256 Data Provenance Audit
# ------------------------------------------------------------------------------
echo "[Step 1/5] Verifying SHA-256 provenance of real ERCOT 2024 & ERA5 datasets..."
S1_START="$(python3 -c 'import time; print(f"{time.monotonic():.6f}")')"
if [[ "$REEXTRACT" -eq 1 ]]; then
  python3 -m sim.verify_data --reextract-check
else
  python3 -m sim.verify_data
fi
S1_ELAPSED="$(python3 -c "import time; print(f'{time.monotonic() - $S1_START:.2f}')")"
echo "  -> Step 1 PASSED in ${S1_ELAPSED}s"
echo

# ------------------------------------------------------------------------------
# Step 2: Pure Lean 4 Kernel Build & #print axioms Audit (ZERO Mathlib, 0 sorryAx)
# ------------------------------------------------------------------------------
echo "[Step 2/5] Building Lean 4 kernel & running #print axioms audit..."
S2_START="$(python3 -c 'import time; print(f"{time.monotonic():.6f}")')"
(
  cd "$REPO_ROOT/lean"
  if [[ "$CLEAN_LEAN" -eq 1 ]]; then
    "$LAKE_BIN" clean
  fi
  "$LAKE_BIN" build
  LAKE_BIN="$LAKE_BIN" ./audit_axioms.sh
)
S2_ELAPSED="$(python3 -c "import time; print(f'{time.monotonic() - $S2_START:.2f}')")"
echo "  -> Step 2 PASSED in ${S2_ELAPSED}s"
echo

# ------------------------------------------------------------------------------
# Step 3: Real-Data 4-Way Physics-Economics ODE Simulation (35,136 intervals)
# ------------------------------------------------------------------------------
echo "[Step 3/5] Running full-year 2024 4-way ODE simulation (ERCOT LZ_WEST)..."
S3_START="$(python3 -c 'import time; print(f"{time.monotonic():.6f}")')"
run_py_numpy -m sim.run_simulation
S3_ELAPSED="$(python3 -c "import time; print(f'{time.monotonic() - $S3_START:.2f}')")"
echo "  -> Step 3 PASSED in ${S3_ELAPSED}s"
echo

# ------------------------------------------------------------------------------
# Step 4: Publication-Grade 300-DPI Figure Generation
# ------------------------------------------------------------------------------
echo "[Step 4/5] Generating publication-grade 300-DPI figures..."
S4_START="$(python3 -c 'import time; print(f"{time.monotonic():.6f}")')"
run_py_mpl "$REPO_ROOT/figures/plot_figures.py"
S4_ELAPSED="$(python3 -c "import time; print(f'{time.monotonic() - $S4_START:.2f}')")"
echo "  -> Step 4 PASSED in ${S4_ELAPSED}s"
echo

# ------------------------------------------------------------------------------
# Step 5: Verification Summary Table & Wall-Clock Receipt
# ------------------------------------------------------------------------------
TOTAL_ELAPSED="$(python3 -c "import time; print(f'{time.monotonic() - $START_TS:.2f}')")"

echo "[Step 5/5] Verification Summary (Full-Year 2024 ERCOT LZ_WEST · 35,136 Intervals)"
python3 - "$REPO_ROOT/data/results_summary.json" <<'PY'
import json, sys

with open(sys.argv[1], "r") as f:
    d = json.load(f)

order = [
    ("baseline_gpu", "Baseline GPU"),
    ("gpu_only_dvfs", "GPU-Only DVFS"),
    ("bess_only", "BESS-Only"),
    ("physrule_tensor", "PhysRule (GPUxBESS)"),
]

hdr = (
    f"{'Strategy':<20} | {'Spot ($)':>10} | {'4CP ($)':>8} | {'Deg ($)':>7} | "
    f"{'CAPEX ($)':>9} | {'AS Cr ($)':>9} | {'Net ($)':>10} | {'vs Base':>7} | "
    f"{'4CP Max':>7} | {'Step/RF':>13} | {'Cert':>4}"
)
print("-" * len(hdr))
print(hdr)
print("-" * len(hdr))

for key, label in order:
    s = d["strategies"][key]
    a = s["annual"]
    inv = s["invariants"]
    pct = a["pct_reduction_vs_baseline_net"]
    pct_str = "0.00%" if key == "baseline_gpu" else (f"-{pct:.2f}%" if pct >= 0 else f"+{-pct:.2f}%")
    as_val = -a["ercot_as_total_credit_usd"] if a["ercot_as_total_credit_usd"] > 0 else 0.0
    fade_str = (
        f"{inv['annual_bess_fade_pct']:.2f}%/{inv['rainflow_annual_fade_pct']:.2f}%"
        if s["has_bess"]
        else "N/A"
    )
    cert_str = "PASS" if inv["all_invariants_certified"] else "FAIL"
    print(
        f"{label:<20} | {a['spot_energy_usd']:10,.0f} | {a['transmission_4cp_usd']:8,.0f} | "
        f"{a['bess_degradation_usd']:7,.0f} | {a['bess_amortized_capex_48e_usd']:9,.0f} | "
        f"{as_val:9,.0f} | {a['total_net_cost_usd']:10,.0f} | "
        f"{pct_str:>7} | {inv['cp4_max_kw']/1000:5.2f}MW | {fade_str:>13} | {cert_str:>4}"
    )

cf = d["counterfactuals"]["gpu_only_force_4cp"]
print("-" * len(hdr))
print(
    f"Counterfactual GPU-Only <=3.5MW: 4CP={cf['invariants']['cp4_max_kw']/1000:.2f} MW, "
    f"Max Latency={cf['invariants']['max_latency_ms']:.2f} ms > 115 ms "
    f"({cf['invariants']['slo_violations_count']} SLO violations -> FAIL)"
)
comp = d["comparisons"]
pr_a = d["strategies"]["physrule_tensor"]["annual"]
pr_i = d["strategies"]["physrule_tensor"]["invariants"]
bo_i = d["strategies"]["bess_only"]["invariants"]
gf_delta = comp["physrule_vs_gpu_only_greenfield_delta_usd"]
gf_sign = "+" if gf_delta >= 0 else "-"
print(
    f"PhysRule Key Gains : Greenfield Net -${comp['physrule_vs_baseline_net_savings_usd']:,.0f}/yr "
    f"(-{comp['physrule_vs_baseline_net_savings_pct']:.2f}% vs Base; "
    f"{gf_sign}${abs(gf_delta):,.0f}/yr vs infeasible GPU-Only), "
    f"Brownfield OpEx -${comp['physrule_vs_baseline_opex_savings_usd']:,.0f}/yr "
    f"(-{comp['physrule_vs_baseline_opex_savings_pct']:.2f}% vs Base; "
    f"-${comp['physrule_vs_gpu_only_opex_savings_usd']:,.0f}/yr vs GPU-Only)."
)
print(
    f"Dual Wear & Ex-AS  : Step-Stress {pr_i['annual_bess_fade_pct']:.3f}% vs {bo_i['annual_bess_fade_pct']:.3f}%/yr "
    f"({comp['physrule_vs_bess_only_fade_reduction_factor']:.2f}x lower), "
    f"Rainflow DoD {pr_i['rainflow_annual_fade_pct']:.3f}% vs {bo_i['rainflow_annual_fade_pct']:.3f}%/yr "
    f"({comp['physrule_vs_bess_only_rainflow_fade_reduction_factor']:.2f}x lower; "
    f"{pr_i['annual_throughput_mwh']:,.0f} vs {bo_i['annual_throughput_mwh']:,.0f} MWh/yr), "
    f"Ex-AS ${pr_a['total_cost_ex_as_usd']:,.0f}/yr (-{pr_a['pct_reduction_vs_baseline_ex_as']:.2f}%)."
)
PY

hr
echo "ALL 5 VERIFICATION STAGES PASSED."
printf "Stage timings : Data=%ss | Lean4+Axioms=%ss | ODE Sim=%ss | Figures=%ss | TOTAL=%ss\n" \
  "$S1_ELAPSED" "$S2_ELAPSED" "$S3_ELAPSED" "$S4_ELAPSED" "$TOTAL_ELAPSED"
hr
