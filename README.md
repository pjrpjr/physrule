# PhysRule: Pure Lean 4 Monoidal Composition of Heterogeneous Physical Dynamics and Economic Rules (`PhysDyn ⊗ EconRule`)

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Lean 4](https://img.shields.io/badge/Lean-v4.36.0_(Zero_Mathlib)-4B5563.svg)](lean/lean-toolchain)
[![Axioms](https://img.shields.io/badge/Axioms-0_sorryAx_%7C_22_Theorems-059669.svg)](lean/PhysRule/Audit.lean)

**PhysRule** is a zero-dependency Lean 4 formal verification kernel and real-data coupled ODE benchmark demonstrating how heterogeneous physical dynamical systems (`PhysDyn`) compose with exogenous economic and statutory rule engines (`EconRule`) through a single Kirchhoff-conserving monoidal interface (`PhysPort`).

Instantiated onto two physically distinct domains—an **NVIDIA HGX H100 AI compute pod (`1,000` 8-GPU nodes = `8,000` H100 SXM5 GPUs, `10.0 MW` IT nameplate)** and a **utility-scale LFP BESS (`5.0 MW / 10.0 MWh`)**—and evaluated against **35,136 real 15-minute intervals** from the 2024 ERCOT `LZ_WEST` wholesale electricity market, official ERCOT 2024 Four Coincident Peak (4CP) settlement intervals, strict whole-hour ERCOT 2024 DAM Ancillary Service prices, and ECMWF ERA5 West Texas ambient temperatures (`0/8,784` UTC alignment mismatches verified programmatically), PhysRule proves and empirically confirms:

1. **Single-carrier infeasibility (deadlocks):** Under a hard `3.50 MW` ERCOT 4CP transmission demand ceiling and `115 ms` P99 memory-bound LLM decode SLO (`L(f) = 60 + 40·(100/f)` with a realistic `25%` non-DVFS static/host/HBM3/NVSwitch power floor), neither silicon DVFS alone (strict SLO floor `f ≥ 73%` → `4.33 MW`, operating point `f = 75%` → `4.53 MW`; forcing `≤ 3.50 MW` at `f = 62%` triggers `876` SLO violations at `124.52 ms`) nor standalone BESS alone (even steelmanned to strictly positive-NPV `<$15 / >$100` arbitrage thresholds: `505` step-stress wear redline breaches, `15%` SOC exhaustion at `16:30 CDT` prior to the `17:00 CDT` August 4CP peak, and `+4.04%` higher net cost than unmanaged operation) admits a certified feasible policy.
2. **Cross-carrier tensor resolution (`GPU ⊗ BESS ⊗ ERCOT/§48E`) & honest greenfield vs. brownfield economics:** Composing both carriers via `PhysRule.Core`'s monoidal tensor `⊗` (`f = 75%` DVFS to `4.53 MW` + shallow `-1.50 MW` / `0.15C` BESS discharge during 4CP peaks; batch burst + shallow charge during negative-price intervals) is the **sole 4-invariant-certified strategy**, holding PCC demand at **`3.03 MW ≤ 3.50 MW`** across all four official 2024 4CP peaks with `0` SLO violations (`113.33 ms`), `0` thermal breaches (`77.2°C ≤ 83.0°C`), and `0` wear redlines. Under **strict whole-hour ERCOT DAM Ancillary Service settlement** (single committed hourly DAM RRS service, zero ex-post RRS/ECRS switching, zero charging-hour AS credit, and whole-hour full-clock GPU CLR):
   - **vs. Unmanaged Baseline (`$3,440,054/yr`):** PhysRule cuts greenfield all-in net cost by **`36.66%` (`-$1,261,164/yr` → `$2,178,890/yr`)**, Ex-AS greenfield cost by **`33.89%` (`$2,274,291/yr`)**, and brownfield direct OpEx (`$0` incremental CAPEX for existing UPS/BESS datacenters) by **`45.29%` (`-$1,557,889/yr` → `$1,882,165/yr`)**.
   - **vs. Infeasible `GPU-Only DVFS` (`$2,155,892/yr`, breaches 4CP cap at `4.53 MW`):** PhysRule reduces **Brownfield OpEx** by **`-$273,726/yr` (`-12.70%`)**. On **Greenfield All-In Cost** (amortizing 100% of a brand-new BESS at NREL ATB 2025 Moderate OCC `$931.22/kW` with `30%` IRA §48E ITC), PhysRule carries an explicit, modest **`+$22,999/yr` (`+1.07%`)** compliance premium to eliminate the `1.03 MW` 4CP cap violation without breaking inference SLOs—turning into a **`-$45,465/yr`** greenfield net win under NREL ATB 2025 Advanced OCC (`$737.39/kW`).
   - **Dual-metric BESS wear reduction:** Even at `+2.8%` higher annual energy throughput (`2,489` vs. `2,422 MWh/yr`), PhysRule cuts Lean-matched 15-min C-rate² × Arrhenius step-stress fade by **`2.81×`** (`0.304%/yr` vs. `0.855%/yr`) and cuts independent ASTM E1049 Rainflow + Xu et al. (2018) DoD fade by **`1.33×`** (`0.296%/yr` vs. `0.393%/yr`, mean DoD `38.25%` vs. `55.39%`).

---

## 1. Quick Start — 60-Second End-to-End Verification

Every cryptographic checksum, UTC alignment check, Lean 4 theorem, `#print axioms` audit, full-year 2024 ODE trajectory, and publication figure in this repository is regenerated deterministically by a single command:

```bash
./reproduce.sh
```

Optional flags:

```bash
./reproduce.sh --clean-lean   # Runs `lake clean && lake build` from scratch before axiom audit
./reproduce.sh --reextract    # Also re-parses the raw 14.3 MB ERCOT XLSX ZIP bit-for-bit (~25s)
```

Pipeline stages executed by [`reproduce.sh`](reproduce.sh):

| Stage | Command | Verification Gate |
|---|---|---|
| 1. Data Provenance | `python3 -m sim.verify_data` | Verifies SHA-256 hashes, structural row counts, and `0/8,784` UTC alignment mismatches across all 5 real public datasets in `data/MANIFEST.json`. |
| 2. Formal Kernel | `cd lean && lake build && ./audit_axioms.sh` | Compiles pure Lean 4 (`v4.36.0`, zero Mathlib, zero external deps) and hard-fails on any warning, error, `sorryAx`, or axiom outside `{propext, Classical.choice, Quot.sound}`. |
| 3. Coupled ODE Sim | `python3 -m sim.run_simulation` | Re-runs all 4 strategies + counterfactual over `35,136` real 2024 ERCOT `LZ_WEST` intervals (incl. strict whole-hour DAM AS & ASTM E1049 Rainflow check), regenerating `data/results_summary.json` and focal-day CSVs. |
| 4. Figures | `figures/plot_figures.py` | Regenerates all three 300-DPI PNG figures strictly from `data/results_summary.json` and focal-day CSVs. |
| 5. Audit Summary | Embedded summary table | Prints the 4-way quantitative ledger, dual wear metrics, greenfield vs. brownfield deltas, invariant pass/fail status, and wall-clock stage timings. |

**Prerequisites:** Lean 4 (`v4.36.0`, via `elan` or Homebrew `lake`), Python 3.10+ with `numpy` and `matplotlib` (automatically provisioned via `uv` if absent from system `python3`).

---

## 2. Architecture: The Carrier-Agnostic `PhysDyn ⊗ EconRule` Interface

[`lean/PhysRule/Core.lean`](lean/PhysRule/Core.lean) (`340` lines) contains **zero references to GPUs, batteries, ERCOT, or tax statutes**, zero Mathlib imports, and exact integer arithmetic (`Int`/`Nat`) to eliminate floating-point proof ambiguity.

Physical carriers and market/statutory rules interact exclusively through a universal electrical/service port (`PhysPort`):

```text
                    +-------------------+       +-------------------+
                    | Carrier A: PhysDyn|       | Carrier B: PhysDyn|
                    |  (SiliconGPU.lean)|  ⊗    | (LithiumBESS.lean)|
                    | DVFS + RC Thermal |       | SOC + C²×Arrh.    |
                    +---------+---------+       +---------+---------+
                              |                           |
                              v                           v
                    +-----------------------------------------------+
                    |   Universal Kirchhoff Port: PhysPort (⊗)      |
                    |  (netPowerKW, basePowerKW, storageCapKWh,     |
                    |   serviceOk : Prop)                           |
                    +-----------------------+-----------------------+
                                            |
                                            v
                    +-----------------------------------------------+
                    | Composable Market/Statutory Rules: EconRule   |
                    | spotRule ⊗ fourCPRule ⊗ clrRule ⊗ ira48ERule  |
                    | (blind to carrier internals; reads PhysPort)  |
                    +-----------------------------------------------+
```

Core formal primitives in `PhysRule.Core`:

- **`MonoidalTensor (⊗)`**: Shared monoidal operator across `PhysPort`, `PhysDyn E`, and `EconRule E`.
- **`PhysPort`**: Kirchhoff-conserving Point of Common Coupling (PCC) observation (`netPowerKW` additive, `basePowerKW` additive, `storageCapKWh` additive, `serviceOk` conjunctive; curtailment proved to be a monoid homomorphism `(p₁ ⊗ p₂).curtailmentKW = p₁.curtailmentKW + p₂.curtailmentKW`).
- **`PhysDyn E`**: Discrete-time carrier `(State, Ctrl, step, observe, stateSafe, ctrlAdm, wearCost)` composable via `(A ⊗ B)`.
- **`EconRule E`**: Carrier-blind regulatory/settlement predicate `(compliant, settlement)` composable via `(R₁ ⊗ R₂)`.
- **`CoupledSystem E`**: Pair `⟨phys, econ⟩` with single-step certification `StepFeasible`, inductive multi-step `TrajectoryFeasible`, and zero-axiom forward safety invariant `trajectory_preserves_safety`.
- **`CrossUniverseMor src dst`**: Structure-preserving morphism commuting with discrete dynamics (`step_comm`), preserving feasibility (`preserves_feasible`), and dominating step cost (`cost_dominates`), lifting arbitrarily long traces via `lift_trajectory`.
- **`tensor_breaks_cap_deadlock`**: Abstract carrier-agnostic theorem proving that whenever Carrier `A` alone has an irreducible service power floor above a rule ceiling `cap`, tensor composition `A ⊗ B` with a physically safe negative-injection carrier `B` breaks the single-carrier deadlock while preserving all component and regulatory invariants.

---

## 3. Lean 4 Formal Kernel & Axiom Verification

### Module Inventory (`lean/`, `1,500` Lean Lines Across 7 `.lean` Files, `46` Proved Theorems, 0 External Dependencies)

| File | Lines | Role |
|---|---:|---|
| [`lean/PhysRule.lean`](lean/PhysRule.lean) | 5 | Root library module importing all 5 kernel/domain modules. |
| [`lean/PhysRule/Core.lean`](lean/PhysRule/Core.lean) | 340 | Carrier-agnostic & market-agnostic monoidal kernel (`PhysPort`, `PhysDyn`, `EconRule`, `CoupledSystem`, `CrossUniverseMor`, `tensor_breaks_cap_deadlock`; `12` theorems). |
| [`lean/PhysRule/ERCOT.lean`](lean/PhysRule/ERCOT.lean) | 141 | Composable `EconRule ERCOTEnv` instances: `spotRule` (supporting `< 0` prices), `fourCPRule` (`$68.54/kW-yr` PUCT), `clrRule`, and `ira48ERule` (`30%` 26 U.S.C. §48E ITC; `3` theorems). |
| [`lean/PhysRule/SiliconGPU.lean`](lean/PhysRule/SiliconGPU.lean) | 201 | Carrier A (`1,000` HGX H100 nodes = `8,000` GPUs, `10.0 MW` IT): cubic DVFS `P_static = 2,000 kW` (`25%`), `P_dyn = 6,000 kW` (`75%`), division-free LLM decode SLO `L(f) = 60 + 40·(100/f) ≤ 115 ms ⇔ f ≥ 73`, thermal RC ODE (`G_cool = 260 kW/K`, `C_th = 130 kWh/K`, `10.0°C` CDU coolant floor inside `step`, certified up to `T_amb ≤ 44.0°C`; `8` theorems). |
| [`lean/PhysRule/LithiumBESS.lean`](lean/PhysRule/LithiumBESS.lean) | 232 | Carrier B (`5.0 MW / 10.0 MWh` LFP BESS): SOC `[15%, 90%]`, `η_c = η_d = 93%`, discrete 15-min quadratic C-rate/step-flux × Arrhenius wear proxy (`40 × 10⁻⁷/step` redline, `2.0%/yr` budget, `106 ¢/unit` NREL 65% pack share; `12` theorems). |
| [`lean/PhysRule/TensorTheorem.lean`](lean/PhysRule/TensorTheorem.lean) | 544 | Concrete and parametric deadlock, tensor resolution, 8-step trajectory, lifted `GPU ⊗ Trivial` cross-universe morphism (`lift_trajectory`), and strict cost-collapse theorems (`11` theorems). |
| [`lean/PhysRule/Audit.lean`](lean/PhysRule/Audit.lean) | 37 | Emits `#print axioms` across all `22` major theorems. |
| [`lean/lakefile.toml`](lean/lakefile.toml) | 6 | Pure Lean 4 package manifest (`packages = []`, zero Mathlib). |
| [`lean/audit_axioms.sh`](lean/audit_axioms.sh) | 43 | Hard-fail CI gate rejecting any error, warning, `sorryAx`, or non-standard axiom. |

### Principal Machine-Checked Theorems

| Theorem | Formal Statement Summary |
|---|---|
| `Core.tensor_breaks_cap_deadlock` | Abstract deadlock-resolution theorem for any `(A ⊗ B, R)` meeting a hard PCC ceiling `cap` breached by `A` alone. |
| `TensorTheorem.theorem1_gpu_only_deadlock_dichotomy` & `theorem1_gpu_only_infeasible` | Under any 4CP peak window with `peakCapKW ≤ 4,333 kW` (incl. `3,500 kW`), every GPU-only control breaches either the `115 ms` SLO (`f < 73`) or the 4CP cap (`P ≥ 4,334 kW`); `gpuOnlySystem` has **no** feasible step. |
| `TensorTheorem.theorem2_bess_only_deadlock_dichotomy` & `theorem2_bess_only_infeasible` | Under a `≥ 40°C` 4CP peak (`peakCapKW ≤ 3,500 kW`) with an uncoordinated `8,000 kW` H100 load, every BESS-only control breaches either the shallow step-stress wear redline (`> 40 × 10⁻⁷/step`) or the 4CP cap. |
| `TensorTheorem.theorem2c_bess_only_2hr_soc_exhaustion` | Even ignoring degradation, sustaining solo BESS shaving (`8,000 + p_i ≤ 3,500 kW`) over an 8-interval (2-hour) 4CP window drives SOC strictly below the `15%` floor from **any** safe initial state. |
| `TensorTheorem.theorem3a_tensor_4cp_resolution` | Instantiates `Core.tensor_breaks_cap_deadlock` directly (using all three outputs without bypass) to certify all 4 cross-universe invariants for `GPU ⊗ BESS` (`f = 75%`, `batch = 0`, `p_BESS = -1,500 kW` → PCC `3,031 kW ≤ 3,500 kW`, CLR `5,969 ≥ 5,000 kW`, step-wear `8 ≤ 40`, IRA §48E eligible). |
| `TensorTheorem.theorem3b_tensor_negative_price_harvest` | Under `-$25/MWh` SPP, batch burst (`+2,000 kW`) + shallow charge (`+2,000 kW`) is certified and yields net cash inflow `-6,020 ¢` (`-$60.20`) vs. baseline `-5,625 ¢` (`-$56.25`) *after* annualized CAPEX and wear. |
| `TensorTheorem.theorem3c_tensor_8step_4cp_trajectory` | Inductive 8-step (2-hour) 4CP trajectory certification from `(75.00°C, 80.00% SOC, 0)` ending safely at `47.68%` SOC (`4,768 bp`) and `64` wear units (`≤ 200,000`). |
| `TensorTheorem.theorem3d_lifted_gpu_trajectory` | Instantiates `Core.CrossUniverseMor.lift_trajectory` via `gpuToTensorTrivialMor` to lift arbitrary feasible GPU trajectories into `GPU ⊗ Trivial` preserving safety and step-cost dominance. |
| `TensorTheorem.theorem4a_strict_cost_collapse` | Machine-checked strict 4-way 4CP peak-step cost ordering (conservative `CLR = $0`): `PhysRule (5,234,713 ¢)` `< BESS-only (6,915,960 ¢)` `< GPU-only f=73 (7,482,651 ¢)` `< Baseline 9 MW (15,538,500 ¢)` (`> 66%` peak-step reduction vs. baseline). |
| `TensorTheorem.theorem4b_parametric_4cp_dominance` | Parametric dominance proving `GPU ⊗ BESS` (`f = 75%, p_BESS = -1,500 kW`) strictly beats **every** SLO-compliant GPU-only control for all `spp ≥ 0` and `fourCPRate ≥ 500 ¢/kW`. |

### Exact `#print axioms` Audit Output (`lean/audit_axioms.sh`)

```text
'PhysRule.PhysPort.curtailmentKW_tensor' depends on axioms: [propext, Quot.sound]
'PhysRule.PhysPort.tensor_assoc' depends on axioms: [propext]
'PhysRule.CoupledSystem.trajectory_preserves_safety' does not depend on any axioms
'PhysRule.CrossUniverseMor.lift_trajectory' depends on axioms: [propext]
'PhysRule.tensor_breaks_cap_deadlock' depends on axioms: [propext, Quot.sound]
'PhysRule.ERCOT.spot_negative_price_harvest' depends on axioms: [propext, Quot.sound]
'PhysRule.SiliconGPU.dvfs_power_mono' depends on axioms: [propext]
'PhysRule.SiliconGPU.h100_slo_power_floor' depends on axioms: [propext, Classical.choice, Quot.sound]
'PhysRule.SiliconGPU.h100_thermal_step_safe' depends on axioms: [propext, Classical.choice, Quot.sound]
'PhysRule.LithiumBESS.bess_deep_discharge_breaches_deg' depends on axioms: [propext, Quot.sound]
'PhysRule.LithiumBESS.bess_8step_deep_exhausts_soc' depends on axioms: [propext, Quot.sound]
'PhysRule.TensorTheorem.theorem1_gpu_only_deadlock_dichotomy' depends on axioms: [propext, Classical.choice, Quot.sound]
'PhysRule.TensorTheorem.theorem1_gpu_only_infeasible' depends on axioms: [propext, Classical.choice, Quot.sound]
'PhysRule.TensorTheorem.theorem2_bess_only_deadlock_dichotomy' depends on axioms: [propext, Quot.sound]
'PhysRule.TensorTheorem.theorem2_bess_only_infeasible' depends on axioms: [propext, Quot.sound]
'PhysRule.TensorTheorem.theorem2c_bess_only_2hr_soc_exhaustion' depends on axioms: [propext, Quot.sound]
'PhysRule.TensorTheorem.theorem3a_tensor_4cp_resolution' depends on axioms: [propext, Classical.choice, Quot.sound]
'PhysRule.TensorTheorem.theorem3b_tensor_negative_price_harvest' depends on axioms: [propext,
 Classical.choice,
 Quot.sound]
'PhysRule.TensorTheorem.theorem3c_tensor_8step_4cp_trajectory' depends on axioms: [propext,
 Classical.choice,
 Quot.sound]
'PhysRule.TensorTheorem.theorem3d_lifted_gpu_trajectory' depends on axioms: [propext]
'PhysRule.TensorTheorem.theorem4a_strict_cost_collapse' does not depend on any axioms
'PhysRule.TensorTheorem.theorem4b_parametric_4cp_dominance' depends on axioms: [propext, Classical.choice, Quot.sound]
AXIOM AUDIT PASSED: 22 theorems verified; 0 sorryAx; axioms <= ['Classical.choice', 'Quot.sound', 'propext'].
```

**Dual-Host Verification:** Verified with 0 warnings and 0 errors on both **macOS ARM64** (`Lean v4.36.0`, clean build `5.51s`) and clean **Linux x86_64** (`Lean v4.36.0`, clean build `5.24s`).

---

## 4. Real Public Data Provenance & Parameter Sources

All price, coincident-peak, ancillary-service, and ambient-temperature time series are unmodified 2024 public records cryptographically pinned in [`data/MANIFEST.json`](data/MANIFEST.json) and documented in [`data/SOURCES.md`](data/SOURCES.md). **Zero synthetic or fabricated series are used.**

### Cryptographically Pinned 2024 Public Datasets

| Dataset File | Size | Coverage & Source | Direct Public URL | SHA-256 |
|---|---:|---|---|---|
| `data/RTMLZHBSPP_2024.zip` | 14,288,420 B | ERCOT Historical RTM Load Zone & Hub SPP (2024, `CPT`), EMIL `NP6-785-ER`, Report `13061`, DocID `1065471230` | [ERCOT MIS Download](https://www.ercot.com/misdownload/servlets/mirDownload?doclookupId=1065471230) ([Product Page](https://www.ercot.com/mp/data-products/data-product-details?id=NP6-785-ER)) | `cffa1d6011ca8272af9ba3ba0d0afa397d728ea4ce8d05abe96fe3fe6662adac` |
| `data/ercot_2024_lz_west_15min.csv` | 858,979 B | Deterministic lossless extraction of `LZ_WEST` (`type=LZ`, `35,136` intervals; mean `$35.71`, min `-$31.87`, max `$4,981.32/MWh`, `2,847` negative intervals = `8.10%`) | Derived from `RTMLZHBSPP_2024.zip` (verify bit-for-bit via `--reextract`) | `ee55ade9d95116f9c987bad09c44f383eee2d8df6ae6e54a6070dae4a8c45919` |
| `data/ERCOT_4CP_2024.xlsx` | 29,812 B | Official ERCOT 2024 4CP Report (`4CP20241125.xlsx`, `CDT = UTC-5`), EMIL `NP9-83-M`, Report `13037`, DocID `1055377059` | [ERCOT MIS Download](https://www.ercot.com/misdownload/servlets/mirDownload?doclookupId=1055377059) ([Portal](https://www.ercot.com/mktinfo/data_agg/4cp)) | `5440d07ecfee0168f85bb175a54c743b4399b11a64f10e367778e34c5f68701e` |
| `data/DAMASMCPC_2024.zip` | 82,321 B | ERCOT 2024 Hourly DAM AS Clearing Prices (`8,784` hrs, `CPT`; `RRS` `$5.67/MW-hr`, `ECRS` `$8.23/MW-hr`), EMIL `NP4-181-ER`, DocID `1065466940` | [ERCOT MIS Download](https://www.ercot.com/misdownload/servlets/mirDownload?doclookupId=1065466940) ([Product Page](https://www.ercot.com/mp/data-products/data-product-details?id=NP4-181-ER)) | `da9a6c0c2e9936ed7a092f5e53d19e8820fa7cb59fbc6a509370a9bafecd69cc` |
| `data/openmeteo_abilene_2024_hourly.json` | 209,879 B | ECMWF Copernicus ERA5 Hourly 2m Air Temperature for Abilene, TX (`32.4487°N, -99.7331°W`, `LZ_WEST`; `-15.1°C` to `44.0°C`, fixed `GMT-6`) | [Open-Meteo ERA5 API](https://archive-api.open-meteo.com/v1/archive?latitude=32.4487&longitude=-99.7331&start_date=2024-01-01&end_date=2024-12-31&hourly=temperature_2m&timezone=America%2FChicago) | `ba7352753874905f2562e3a3be2ee96422d18a705675dc67096fe106b09c4dd1` |

**Programmatic UTC Alignment (`0/8,784` Mismatches):** Both `sim/verify_data.py` and `sim/run_simulation.py` explicitly align ERCOT's DST-aware Central Prevailing Time (`CPT` / `America/Chicago`: `23` hours on `03/10/2024` spring-forward, `25` hours on `11/03/2024` fall-back) against Open-Meteo's fixed `GMT-6` (`utc_offset_seconds = -21600`) hourly ERA5 grid in UTC, asserting **`0` UTC mismatches** across all `8,784` hours (`35,136` 15-min intervals). All summer 4CP dates and the October 30 focal day fall during Central Daylight Time (**`CDT = UTC-5`**).

**Official 2024 ERCOT 4CP Intervals (`ERCOT_4CP_2024.xlsx`, 4CP Avg = `81,042.66 MW`, All in `CDT`):**
- **June:** `06/30/2024 17:45 CDT` (HE 18, Int 3) — `79,749.85 MW` (`LZ_WEST` SPP `$27.87/MWh`, Abilene ERA5 `37.9°C` at `17:00 CDT` HE 18 start / `37.5°C` at `18:00 CDT`)
- **July:** `07/01/2024 17:00 CDT` (HE 17, Int 4) — `81,184.39 MW` (`LZ_WEST` SPP `$6.26/MWh`, Abilene ERA5 `39.3°C` at `16:00 CDT` HE 17 start / `39.5°C` at `17:00 CDT`)
- **August:** `08/20/2024 17:00 CDT` (HE 17, Int 4) — `85,357.56 MW` (`LZ_WEST` SPP `$59.60/MWh`, evening scarcity `$4,838.17/MWh` at `19:45 CDT`, Abilene ERA5 `41.7°C` at `16:00 CDT` HE 17 start / `42.1°C` at `17:00 CDT` HE 18 start)
- **September:** `09/20/2024 16:00 CDT` (HE 16, Int 4) — `77,878.82 MW` (`LZ_WEST` SPP `$14.36/MWh`, Abilene ERA5 `35.0°C` at `15:00 CDT` HE 16 start / `35.1°C` at `16:00 CDT`)

### Authoritative Physical, Electrochemical & Regulatory Parameters

- **Silicon HGX H100 AI Compute Pod (`1,000` HGX H100 8-GPU Nodes = `8,000` H100 SXM5 GPUs, `10.0 MW` IT = `8.0 MW` interactive + `0–2.0 MW` batch; `8,784.0 MWh/yr` conserved):** NVIDIA H100 Datasheet (`700 W` SXM5 TDP, `10.0 kW/node` IT nameplate, `T_max = 83.0°C`); realistic `25%` non-DVFS static/host/HBM3/NVSwitch floor (`P_static = 2,000 kW`, `P_dyn = 6,000 kW`, `P(f, b) = 2,000 + 6,000·(f/100)³ + b` → `4.53 MW` at `f = 75%`, `4.33 MW` at strict SLO floor `f = 73%`) and memory-bandwidth-dominated LLM decode latency `L(f) = 60 + 40·(100/f) ≤ 115 ms` grounded in Patel et al. (ASPLOS '24, `10.1145/3620666.3651329`), Stojkovic et al. (*DynamoLLM*, HPCA '25, `arXiv:2408.00741`), and You et al. (*Zeus*, NSDI '23). Thermal RC ODE: `G_cool = 260 kW/K`, `C_th = 130 kWh/K` (`468,000 kJ/K`, `τ = 30 min`, `α = 0.5` at `Δt = 15 min`), `10.0°C` freeze-protected CDU coolant floor, covering the full Abilene 2024 ambient range `[-15.1°C, 44.0°C]` (`T_ss(44°C, 10 MW) = 82.46°C ≤ 83.0°C`).
- **Utility-Scale LFP BESS (`5.0 MW / 10.0 MWh`, 2-hr) & Dual-Metric Wear Verification:** NREL ATB 2024 v3.0.0 (`ATBe.csv`, 2025 Moderate OCC `$931.22/kW` = `$465.61/kWh` gross → `$325.93/kWh` net after 30% §48E ITC; `15-yr` real WACC `4.1743%`, `CRF = 0.091041` → `$296,725.28/yr`); `η_c = η_d = 0.93` (`86.49%` RTE); SOC `[0.15, 0.90]`. Battery wear is reported under **two independent models**:
  1. **Discrete 15-min C-rate² × Arrhenius step-stress proxy (`2.5×10⁻⁴·ΔSOC_15m²·Φ_T(T)`, `E_a/R = 4,000 K`, redline `40×10⁻⁷/step`, `65%` pack share = `105.93 ¢/unit`):** Step-additive rate/thermal stress law matching Lean 4's formal invariant (`LithiumBESS.lean`).
  2. **Independent ASTM E1049 Rainflow Cycle-Counting + Xu et al. (2018) Nonlinear DoD Cross-Check (`4.0×10⁻⁵·DoD^2.03·Φ_T(T_cyc)`, 5,000-cycle utility LFP):** Standard 3-point turning-point Rainflow decomposition (path-conservation verified) calibrated to Xu et al. (*IEEE Trans. Smart Grid*, 2018, `10.1109/TSG.2016.2578950`) and NREL BLAST-Lite, reported side-by-side with annual MWh throughput.
- **ERCOT & Federal Governance (Strict Whole-Hour DAM AS Settlement):** PUCT Docket Nos. `56050`/`57491` wholesale 4CP tariff (`$68.54/kW-yr` = `$17.135/kW` per monthly peak); ERCOT Nodal Protocols §8 Day-Ahead Market Ancillary Services settled strictly on **whole-hour (`HE 1..24`) commitments**—a single committed hourly DAM **RRS** service for BESS (zero ex-post RRS/ECRS switching, strictly `0 MW` during any 4CP alert hour or BESS-charging hour, taking the minimum across start/end of all 4 intervals of inverter headroom and 1-hr sustained energy reserve `(soc - soc_min)·E_nom·η_d / 1.0 h`) plus whole-hour GPU DAM **CLR** (eligible only when all 4 intervals of the hour run at `f = 100%` with zero 4CP alert, conservatively bidding `25%` of SLO-safe curtailable headroom = `0.867 MW`), both valued at `80%` DAM capture (`rrs_mcpc_h × 0.80`); single-service hourly DAM ECRS-only (`deliv/2.0 h`) is reported separately in the sensitivity matrix. U.S. IRA `26 U.S.C. §48E` & Treasury Decision `10024` (`90 FR 4006`, `30%` standalone storage ITC with PWA compliance).

---

## 5. Empirical Results (Full-Year 2024 ERCOT `LZ_WEST`, `35,136` Intervals)

### 4-Way Annual Comparative Ledger (`data/results_summary.json`)

All four strategies serve the **exact same interactive inference workload** and complete the **exact same `8,784.0 MWh/yr` deferrable batch workload**.

| Strategy | Spot Energy ($) | 4CP Transm. ($) | BESS Wear ($) | Net BESS CAPEX §48E ($) | Hourly DAM AS Credit ($) | **Greenfield Net ($)** | **vs. Base (Net)** | **Brownfield OpEx ($)** | **Ex-AS Total ($)** | 4CP Avg / Max (kW) | GPU Temp Min–Max (°C) | Max P99 Latency (ms) | BESS Fade: Step / Rainflow (%/yr) | 4-Inv Cert. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| **Baseline GPU** (Fixed-Clock) | 2,823,194 | 616,860 | 0 | 0 | 0 | **3,440,054** | `0.00%` | 3,440,054 | 3,440,054 | 9,000 / 9,000 | 44.6–78.6 | 100.0 | N/A | **FAIL** (4CP) |
| **GPU-Only DVFS** (SLO-Safe) | 1,851,980 | 310,572 | 0 | 0 | −6,660 | **2,155,892** | `−37.33%` | 2,155,892 | 2,162,552 | 4,531 / 4,531 | 27.4–77.2 | 113.3 | N/A | **FAIL** (4CP) |
| **BESS-Only** (Pos-NPV + 4CP) | 2,714,199 | 531,185 | 90,530 | 296,725 | −53,672 | **3,578,968** | `+4.04%` | 3,282,243 | 3,632,640 | 7,750 / 9,000 | 44.6–78.6 | 100.0 | `0.855%` (`505` viol) / `0.393%` | **FAIL** (4CP + Wear) |
| **PhysRule (`GPU ⊗ BESS`)** | 1,737,602 | 207,762 | 32,202 | 296,725 | −95,401 | **2,178,890** | **`−36.66%`** | **1,882,165 (`−45.29%`)** | **2,274,291 (`−33.89%`)** | **3,031 / 3,031** | **27.4–77.2** | **113.3 (`0` viol)** | **`0.304%` (`0` viol) / `0.296%`** | **PASS ALL 4** |
| *Counterfactual: GPU-Only Forced ≤3.5 MW†* | *1,845,071* | *235,090* | *0* | *0* | *−6,660* | *2,073,501* | *−39.72%* | *2,073,501* | *2,080,161* | *3,430 / 3,430* | *27.4–77.2* | ***124.5 (`876` viol)*** | *N/A* | ***FAIL (SLO)*** |

*†Counterfactual verifies Lean Theorem 1 empirically: downclocking the `1,000`-node HGX H100 cluster below `f = 73%` (`f = 62%`, `3.43 MW`) to hit `≤ 3.50 MW` without BESS causes `876` P99 LLM decode SLO violations (`124.52 ms > 115 ms`).*

### Dual-Metric BESS Wear & Throughput Cross-Check (`data/results_summary.json`)

| Strategy | Annual Throughput (MWh/yr) | Disch. / Chg. (MWh/yr) | Step-Stress Proxy (15m C-rate² × Arrh.) | Peak Step-Stress (`×10⁻⁷` vs. `40` Redline) | Independent ASTM E1049 Rainflow + Xu (2018) DoD | Rainflow Cycles / FEC / Mean DoD |
|---|---:|---:|---:|---:|---:|---:|
| **BESS-Only** (Pos-NPV + 4CP) | 2,421.5 | 1,122.3 / 1,299.3 | `0.855%/yr` (`23.4 yr` cycle) | `100.89` (`505` breaches) | `0.393%/yr` (`50.9 yr` cycle) | `346` cyc / `120.75` FEC / `55.39%` |
| **PhysRule (`GPU ⊗ BESS`)** | **2,489.0 (`+2.8%`)** | **1,154.0 / 1,335.0** | **`0.304%/yr` (`2.81×` lower)** | **`14.31` (`0` breaches)** | **`0.296%/yr` (`1.33×` / `−24.5%` lower)** | **`341` cyc / `124.12` FEC / `38.25%`** |

### Real Focal-Day Trajectories & Full-Year Comparative Figures

#### Figure 1 — Real ERCOT Summer 4CP Peak Day (`08/20/2024 CDT`, `85,357.56 MW` Peak, `$4,838.17/MWh` Scarcity)
![Real ERCOT Summer 4CP Peak Day](figures/fig1_4cp_peak_day.png)

*On August 20, 2024 (`CDT`; ERA5 Abilene `T_amb = 41.7°C` at `16:00 CDT` HE 17 start → `42.1°C` at `17:00 CDT` HE 18 start), `BESS-Only` exhausts its `15%` SOC floor at `16:30 CDT` and snaps back to `9.00 MW` during the exact `17:00 CDT` 4CP interval while accruing `72.32 ppm` daily step-stress wear. `GPU-Only DVFS` hits its `4.53 MW` SLO floor (`f = 75%`, breaching `3.50 MW`). `PhysRule (GPU ⊗ BESS)` pairs `f = 75%` DVFS (`4.53 MW`) with shallow `-1.50 MW` BESS discharge to hold `3.03 MW ≤ 3.50 MW` across the full `15:00–18:00 CDT` window (`57.7%` SOC at `17:00 CDT`; `41.6%` SOC reserve entering the evening), rides through all five `$2,070–$4,838/MWh` scarcity intervals (`19:15–20:30 CDT`), cuts daily spot cost by `64.9%` (`$17,231` vs. `$49,040`), and lowers peak-day step-stress fade `2.71×` (`26.64` vs. `72.32 ppm`).*

#### Figure 2 — Real ERCOT Negative-Price Wind-Curtailment Day (`10/30/2024 CDT`, `22/96` Intervals `< $0/MWh`)
![Real ERCOT Negative-Price Wind-Curtailment Day](figures/fig2_negative_price_day.png)

*Across 22 real negative-price intervals on October 30, 2024 (`CDT`, prior to `11/03` DST end), `PhysRule` executes a dual-carrier harvest during **`09:15–10:30 CDT`** (`+2.0 MW` batch burst + `+2.0 MW` shallow BESS charge = `12.0 MW` PCC draw), topping off `90.0%` SOC at `10:45 CDT` (`11.5 MW`). By the **`11:15 CDT`** `-$8.80/MWh` curtailment trough, the BESS is already full at `90%` SOC while the GPU cluster continues `10.0 MW` batch-burst consumption through `14:15 CDT`, producing a `-$232` midday bill drop (`09:00–14:15 CDT`) before shaving the `$359.44/MWh` (`18:45 CDT`) evening ramp at `2.53 MW` (ending at `20.1%` SOC vs. `BESS-Only` hitting `15%` SOC at `21:30 CDT`). Total daily spot cost drops `57.8%` (`$4,666` vs. `$11,066`) at `1.23×` lower step-stress wear (`21.60` vs. `26.52 ppm`).*

#### Figure 3 — Full-Year 2024 All-In Cost Decomposition, Dual-Metric Wear Collapse & Certification Matrix
![Full-Year 2024 Cost Collapse and Invariant Matrix](figures/fig3_cost_and_degradation_collapse.png)

### Transparent Economic Sensitivity Matrix (`data/results_summary.json`)

Greenfield BESS capital recovery is sensitive to federal tax credits, capital-cost vintage, and strict whole-hour ancillary-service market capture. Every boundary case is reported directly:

| Sensitivity Case | Annualized BESS CAPEX ($) | PhysRule Total Cost ($) | vs. Baseline | Delta vs. Infeasible GPU-Only ($) |
|---|---:|---:|---:|---:|
| **Base Case:** NREL ATB 2025 Mod OCC (`$931.22/kW`), `30%` §48E ITC, strict hourly DAM RRS + CLR | 296,725 | **2,178,890** | `−36.66%` | **`+22,999`** (`+1.07%` compliance premium) |
| **Single-Service Hourly DAM ECRS-Only:** Base CAPEX + `30%` §48E ITC (`$83,463` BESS + `$6,660` CLR) | 296,725 | **2,184,167** | `−36.51%` | `+28,276` |
| **Ex-AS Revenue:** Base CAPEX + `30%` §48E ITC, `$0` ERCOT AS credit | 296,725 | **2,274,291** | `−33.89%` | `+111,739` |
| **No §48E ITC (`0%`):** Base CAPEX without ITC, with hourly DAM RRS + CLR | 423,893 | **2,319,859** | `−32.56%` | `+163,968` |
| **ATB 2024 Mod OCC (`$1,058.37/kW`):** `30%` §48E ITC, with hourly DAM RRS + CLR | 337,242 | **2,223,804** | `−35.36%` | `+67,912` |
| **ATB 2025 Full Turnkey w/ GCC (`$1,068.90/kW`):** `30%` §48E ITC, with hourly DAM RRS + CLR | 340,597 | **2,227,523** | `−35.25%` | `+71,631` |
| **ATB 2025 Adv OCC (`$737.39/kW`):** `30%` §48E ITC, with hourly DAM RRS + CLR | 234,964 | **2,110,426** | `−38.65%` | **`−45,465`** (greenfield net win) |
| **Brownfield Existing UPS/BESS (`$0` incremental CAPEX):** with hourly DAM RRS + CLR | 0 | **1,882,165** | **`−45.29%`** | **`−273,726`** (`−12.70%` OpEx win) |

*PUCT 4CP wholesale tariff sensitivity (`$60`–`$75/kW-yr` TDU TCRF pass-through band): PhysRule 4CP transmission savings vs. baseline span `$358,125/yr` to `$447,656/yr` (`$409,098/yr` at `$68.54/kW-yr`).*

---

## 6. Model Scope, Assumptions & Limitations

To maintain strict scientific boundary discipline, the verified guarantees of PhysRule are distinguished from real-world deployment considerations not modeled in this artifact:

1. **Control Foresight Boundary:** DVFS frequency selection (`SPP > $35/MWh` or active 4CP alert) and BESS charge/discharge dispatch are **strictly causal** (zero future price look-ahead). Two exogenous planning proxies are used transparently: (a) the deferrable `1.0 MW`-mean batch scheduler (`24 MWh/day`) ranks realized 24-hour intra-day RTM prices—applied **identically** to both `gpu_only_dvfs` and `physrule_tensor` so zero asymmetric foresight advantage exists between single-carrier and composite strategies; and (b) summer 4CP alert windows (`Jun–Sep HE 16–18`) trigger on days with afternoon peak `T_amb ≥ 34.5°C` (`73` days, `876` intervals), serving as a transparent proxy for commercial day-ahead ERCOT 4CP forecasting alerts.
2. **Lumped Physical & Dual Electrochemical Abstractions:** Silicon thermal dynamics use a first-order lumped liquid-cooling RC balance (`G_cool = 260 kW/K`, `C_th = 130 kWh/K`, `τ = 30 min`, `10.0°C` freeze-protected CDU coolant floor) that abstracts rack-level hot-spot gradients and sub-second power transients. BESS degradation is audited under both a Lean-matched 15-min C-rate² × Arrhenius step-stress proxy (`0.304%/yr` → `65.8 yr` cycling-only EOL) and an independent ASTM E1049 Rainflow + Xu et al. (2018) DoD cross-check (`0.296%/yr` → `67.5 yr` cycling-only EOL vs. `23.4 yr` / `50.9 yr` for `bess_only`); both omit calendar aging, indicating that shallow tensor co-cycling shifts LFP pack retirement from cycle-stress-limited to calendar-limited (~15 years in commercial utility packs).
3. **Honest Greenfield Compliance Premium vs. Brownfield OpEx:** Under strict whole-hour ERCOT DAM Ancillary Service settlement (zero ex-post RRS/ECRS switching, zero charging-hour credit), amortizing 100% of a greenfield `5 MW / 10 MWh` BESS at NREL ATB 2025 Moderate OCC (`$931.22/kW`) with `30%` §48E ITC yields an honest **`+$22,999/yr` (`+1.07%`)** greenfield compliance premium relative to *infeasible* `gpu_only_dvfs` (which violates the `3.50 MW` 4CP cap at `4.53 MW`)—rising to `+$111,739/yr` without AS revenue or `+$163,968/yr` without §48E ITC, and flipping to a **`-$45,465/yr`** greenfield net win under ATB 2025 Advanced OCC (`$737.39/kW`). Conversely, Tier-III AI datacenters repurposing existing Li-ion UPS/BESS assets (`$0` incremental CAPEX) capture **`-$273,726/yr`** in direct OpEx savings over `gpu_only_dvfs` (`-45.29%` vs. baseline) while standing as the sole strategy certifying all four physical and statutory invariants.
4. **Market Scope & Price-Taker Assumption:** Empirical evaluation covers a single load zone (`LZ_WEST`) and a single calendar year (`2024`, leap year). The `10.0 MW` IT pod represents `~0.012%` of ERCOT's `85.36 GW` peak load, justifying a price-taker formulation; real-world deployment additionally requires ERCOT SCED telemetry qualification, QSE settlement integration, inverter ramp compliance testing, and site-specific TDU tariff riders.
5. **Formal Verification Boundary:** The Lean 4 theorems certify exact discrete-time integer/rational-scaled abstractions (`Int`/`Nat`) of the coupled ODE and tariff rules. Hardware deployment requires empirical calibration of cluster-specific DVFS power/latency curves and runtime supervisory interlocks matching the proved invariants.

---

## 7. License & Scholarly Attribution

PhysRule is released under the **[Apache License, Version 2.0](LICENSE)**.

**Relation to Prior Formal-Physical Work (`lamm-mit/FormalGen`):** This repository is an independent codebase built in the broader scholarly lineage of machine-checked physical-domain verification exemplified by MIT LAMM's [`lamm-mit/FormalGen`](https://github.com/lamm-mit/FormalGen) (Apache License 2.0; Marom & Buehler, [`arXiv:2611.41809`](https://arxiv.org/abs/2611.41809), *"FormalGen: Agentic formalization and verification of physical mechanisms for compositional design"*). Whereas `FormalGen` uses LLM agents with Lean 4 + Mathlib and CalculiX/JAX to formalize, mutate, and numerically test compositions of physical-mechanism maps extracted from scientific papers, **PhysRule** introduces a standalone, zero-Mathlib Lean 4 monoidal tensor interface (`PhysDyn ⊗ EconRule`) that composes *heterogeneous physical dynamical carriers* (silicon compute + electrochemical storage) directly with *composable economic and statutory tariff rules* (real-time electricity prices, coincident-peak demand cliffs, whole-hour ancillary services, and federal tax-credit eligibility invariants), validated end-to-end against cryptographically pinned 2024 ERCOT and ERA5 public data. (No code is copied from `FormalGen`.)
