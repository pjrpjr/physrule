# PhysRule Data & Parameter Provenance (`data/SOURCES.md`)

All time-series inputs and physical, electrochemical, economic, and statutory parameters used in PhysRule are sourced directly from authoritative public archives, peer-reviewed hardware/battery literature, and official U.S. regulatory filings. **Zero synthetic or fabricated price, load, or temperature series are used anywhere in this repository.**

---

## 1. Real Public Time-Series Datasets (Cryptographically Verified in `MANIFEST.json`)

| File | Coverage | Source & Official Identifier | Direct Download / Reference URL | SHA-256 |
|---|---|---|---|---|
| `RTMLZHBSPP_2024.zip` | Full Year 2024 (15-min RTM Settlement Point Prices across all ERCOT hubs & load zones, Central Prevailing Time `CPT`) | ERCOT EMIL `NP6-785-ER`, Report Type `13061`, DocID `1065471230` (published `2025-01-01`) | https://www.ercot.com/misdownload/servlets/mirDownload?doclookupId=1065471230 (Product page: https://www.ercot.com/mp/data-products/data-product-details?id=NP6-785-ER) | `cffa1d6011ca8272af9ba3ba0d0afa397d728ea4ce8d05abe96fe3fe6662adac` |
| `ercot_2024_lz_west_15min.csv` | `35,136` real 15-min intervals (`01/01/2024`–`12/31/2024`, leap year incl. DST skip on `03/10` and 4 DST repeated intervals on `11/03`) | Deterministic lossless extraction from `RTMLZHBSPP_2024.zip` filtering `Settlement Point Name == LZ_WEST` and `Settlement Point Type == LZ` (excludes duplicate `LZEW` rows). Verify bit-for-bit via `python3 -m sim.verify_data --reextract-check`. | Derived locally from `RTMLZHBSPP_2024.zip` | `ee55ade9d95116f9c987bad09c44f383eee2d8df6ae6e54a6070dae4a8c45919` |
| `ERCOT_4CP_2024.xlsx` | Official 2024 ERCOT Four Coincident Peak (4CP) intervals & TDSP MW totals (`4CP20241125.xlsx`, `CDT = UTC-5`) | ERCOT EMIL `NP9-83-M`, Report Type `13037`, DocID `1055377059` (published `2024-11-25`) | https://www.ercot.com/misdownload/servlets/mirDownload?doclookupId=1055377059 (Portal: https://www.ercot.com/mktinfo/data_agg/4cp) | `5440d07ecfee0168f85bb175a54c743b4399b11a64f10e367778e34c5f68701e` |
| `DAMASMCPC_2024.zip` | Full Year 2024 (`8,784` hourly DAM Ancillary Service Market Clearing Prices for Capacity in `CPT`: `RRS`, `ECRS`, `REGUP`, `REGDN`, `NSPIN`) | ERCOT EMIL `NP4-181-ER`, Report Type `13091`, DocID `1065466940` (published `2025-01-01`) | https://www.ercot.com/misdownload/servlets/mirDownload?doclookupId=1065466940 (Product page: https://www.ercot.com/mp/data-products/data-product-details?id=NP4-181-ER) | `da9a6c0c2e9936ed7a092f5e53d19e8820fa7cb59fbc6a509370a9bafecd69cc` |
| `openmeteo_abilene_2024_hourly.json` | Full Year 2024 (`8,784` hourly 2m ambient air temperatures for Abilene, TX: `32.4487°N, -99.7331°W`, heart of ERCOT `LZ_WEST`; fixed `GMT-6`, `utc_offset_seconds = -21600`) | Open-Meteo Historical Weather API / ECMWF Copernicus ERA5 Reanalysis | https://archive-api.open-meteo.com/v1/archive?latitude=32.4487&longitude=-99.7331&start_date=2024-01-01&end_date=2024-12-31&hourly=temperature_2m&timezone=America%2FChicago | `ba7352753874905f2562e3a3be2ee96422d18a705675dc67096fe106b09c4dd1` |

### Programmatic UTC Alignment Verification (`0` Mismatches Across All `8,784` Hours)
- ERCOT RTM (`35,136` 15-min intervals) and ERCOT DAM AS (`8,784` hourly rows) use **Central Prevailing Time (`CPT`, `America/Chicago`)**: `CST` (`UTC-6`) in winter and `CDT` (`UTC-5`) from `2024-03-10 02:00` through `2024-11-03 02:00`, skipping `03/10 HE 03` (`23` hours) and repeating `11/03 HE 02` with `Repeated Hour Flag == 'Y'` (`25` hours).
- Open-Meteo ERA5 returns `8,784` continuous hourly samples in fixed `GMT-6` (`utc_offset_seconds = -21600`). Both `sim/verify_data.py` and `sim/run_simulation.py` explicitly convert every hourly timestamp to UTC and assert **`0` UTC mismatches** across all `8,784` hours of leap year 2024 (including `03/10` spring-forward and `11/03` fall-back).

### Official 2024 ERCOT 4CP Intervals (Parsed Directly from `ERCOT_4CP_2024.xlsx`, All in `CDT = UTC-5`)
- **June 2024:** `06/30/2024 17:45 CDT` (HE 18, Int 3) — ERCOT System Total: `79,749.85 MW`, `LZ_WEST` SPP: `$27.87/MWh`, Abilene `T_amb`: `37.9°C` (`17:00 CDT` HE 18 start; `37.5°C` at `18:00 CDT`)
- **July 2024:** `07/01/2024 17:00 CDT` (HE 17, Int 4) — ERCOT System Total: `81,184.39 MW`, `LZ_WEST` SPP: `$6.26/MWh`, Abilene `T_amb`: `39.3°C` (`16:00 CDT` HE 17 start; `39.5°C` at `17:00 CDT`)
- **August 2024:** `08/20/2024 17:00 CDT` (HE 17, Int 4) — ERCOT System Total: `85,357.56 MW` (all-time 2024 peak), `LZ_WEST` SPP: `$59.60/MWh` (evening scarcity spiked to `$4,838.17/MWh` at `19:45 CDT`), Abilene `T_amb`: `41.7°C` at `16:00 CDT` (HE 17 start) and `42.1°C` at `17:00 CDT` (HE 18 start)
- **September 2024:** `09/20/2024 16:00 CDT` (HE 16, Int 4) — ERCOT System Total: `77,878.82 MW`, `LZ_WEST` SPP: `$14.36/MWh`, Abilene `T_amb`: `35.0°C` (`15:00 CDT` HE 16 start; `35.1°C` at `16:00 CDT`)
- **Official 2024 Average 4CP Load:** `81,042.66 MW` (DC Tie exports, Block Load Transfers, and Wholesale Storage Loads excluded per ERCOT Protocol §9.17.1).

### Dataset Summary Statistics (`LZ_WEST`, Full Year 2024)
- **RTM SPP (`35,136` intervals):** Mean `$35.71/MWh`, Median `$21.95/MWh`, Min `-$31.87/MWh`, Max `$4,981.32/MWh`, **`2,847` negative-price intervals (`8.10%` of the year)**.
- **DAM Ancillary Services (`8,784` hours):** `RRS` mean `$5.67/MW-hr` (`$49.84/kW-yr`), `ECRS` mean `$8.23/MW-hr` (`$72.31/kW-yr`).
- **Abilene 2024 ERA5 Temperature (`8,784` hours):** Min `-15.1°C`, Mean `20.51°C`, Max `44.0°C`.
- **Focal Days Exported (`96` 15-min intervals each, column `timestamp_cpt`, both in `CDT = UTC-5`):**
  - `trajectories_4cp_peak.csv`: **`08/20/2024`** (`CDT`) — Official August 2024 4CP peak day (`85,357.56 MW` at `17:00 CDT`, max SPP `$4,838.17/MWh` at `19:45 CDT`, max `T_amb` `42.1°C` at `17:00 CDT`).
  - `trajectories_neg_price.csv`: **`10/30/2024`** (`CDT`, prior to `11/03` DST end) — West Texas wind-curtailment negative-price day (`22/96` negative midday intervals down to `-$8.80/MWh` at `11:15 CDT`, followed by evening ramp to `$359.44/MWh` at `18:45 CDT`).

---

## 2. Authoritative Physical, Electrochemical & Regulatory Parameters

### Carrier A — Silicon HGX H100 AI Compute Pod (`10.0 MW` IT Nameplate)
- **Hardware Basis & Thermal Ceiling (`1,000` HGX H100 8-GPU Nodes = `8,000` H100 SXM5 GPUs, `T_max = 83.0°C`):**
  - NVIDIA Corporation, *NVIDIA H100 Tensor Core GPU / DGX-HGX H100 Datasheet* (`700 W` SXM5 TDP per GPU; `10.0 kW/node` IT nameplate incl. 8×700 W GPUs + host CPU/DRAM/HBM3/NVSwitch/NICs/PSU; `nvidia-smi` / DCGM thermal slowdown threshold `83°C`): https://resources.nvidia.com/en-us-tensor-core/nvidia-tensor-core-gpu-datasheet
  - Cluster sizing (1-to-1 with `lean/PhysRule/SiliconGPU.lean` and `sim/params.py`): `1,000` HGX H100 8-GPU nodes (`8,000` H100 SXM5 GPUs) @ `10.0 kW/node` = `10.0 MW` IT nameplate, partitioned into `8.0 MW` latency-sensitive interactive inference + `0–2.0 MW` work-conserving deferrable batch (`1.0 MW` daily mean = `8,784 MWh/yr` conserved identically across all 4 strategies).
- **Non-DVFS Static/Host/HBM3 Power Floor & Memory-Bound LLM Decode Latency SLO (`P_static = 2,000 kW` [25%], `P_dyn = 6,000 kW` [75%], `L(f) = 60 + 40*(100/f) <= 115 ms`):**
  - Realistic `25%` non-DVFS static/host/HBM3/NVSwitch/fabric floor (`2,000 kW`) + `75%` cubic DVFS-scalable SM dynamic power (`6,000 kW`): `P(f, b) = 2000 + 6000*(f/100)^3 + b`.
    - Strict integer SLO floor `f = 73%`: `L(73%) = 114.79 ms <= 115 ms`, `P(73%, 0) = 4,334.10 kW > 3,500 kW` (formal Carrier-A 4CP deadlock).
    - Certified operating point `f = 75%`: `L(75%) = 113.33 ms <= 115 ms`, `P(75%, 0) = 4,531.25 kW` (`-43.4%` interactive power).
    - Counterfactual forced 4CP (`<= 3,500 kW` without BESS): requires `f = 62%` (`P(62%, 0) = 3,429.97 kW`), breaching SLO at `L(62%) = 124.52 ms > 115 ms` across all `876` 4CP alert intervals.
  - Pratyush Patel et al., *"Characterizing Power Management Opportunities for LLMs in the Cloud"*, ASPLOS '24, DOI: https://doi.org/10.1145/3620666.3651329
  - Jovan Stojkovic et al., *"DynamoLLM: Designing LLM Inference Clusters for Performance and Energy Efficiency"*, HPCA '25, arXiv: https://arxiv.org/abs/2408.00741
  - Jie You et al., *"Zeus: Understanding and Optimizing GPU Energy Consumption of DNN Training"*, USENIX NSDI '23: https://www.usenix.org/conference/nsdi23/presentation/you
- **Thermal RC Inertia ODE (`G_cool = 260 kW/K`, `tau = 1,800 s`, `C_th = 468,000 kJ/K = 130 kWh/K`, `alpha = 0.5` at `dt = 900 s`, CDU floor `10.0°C`):**
  - Standard first-order lumped datacenter liquid-cooling RC thermal balance `C_th * dT/dt = P_IT(t) - G_cool * (T(t) - max(10.0°C, T_amb(t)))`, matched 1-to-1 with `lean/PhysRule/SiliconGPU.lean`. Covers the full real Abilene 2024 ambient range `[-15.1°C, 44.0°C]`: even at `44.0°C` and full `10.0 MW` nameplate, steady-state `T_ss = 44.0 + 10000/260 = 82.46°C <= 83.0°C`.

### Carrier B — Utility-Scale Li-Ion BESS (`5.0 MW / 10.0 MWh`, 2-Hour LFP)
- **CAPEX, Financing & Efficiency (NREL ATB 2024 v3.0.0):**
  - National Renewable Energy Laboratory (NREL), *2024 Annual Technology Baseline (ATB) — Utility-Scale Battery Storage*: https://atb.nlr.gov/electricity/2024/utility-scale_battery_storage
  - Official OEDI Machine-Readable Dataset (`ATBe.csv` v3.0.0): https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv
  - Supporting NREL Technical Report: W. Cole & A. Karmakar, *"Cost Projections for Utility-Scale Battery Storage: 2023 Update"*, NREL/TP-6A40-85332 (2023): https://www.nrel.gov/docs/fy23osti/85332.pdf
  - Exact extracted values for `Utility-Scale Battery Storage / 2Hr Battery Storage / Moderate / Market / 2025` (placed in service post-Dec 31, 2024 to satisfy IRA §48E effective date):
    - Behind-the-meter co-located Overnight Capital Cost (`OCC`, excluding standalone `$100/kW` GCC): **`$931.22/kW` (`$465.61/kWh`)** -> `$4,656,077` gross for `5 MW / 10 MWh`. (Sensitivity also reports 2024 Moderate OCC `$1,058.37/kW`, 2025 Advanced OCC `$737.39/kW`, 2025 Full Turnkey w/ GCC+CFC `$1,068.90/kW`, and `$0` brownfield existing UPS/BESS.)
    - Real WACC (ITC Market case): **`4.1743%`** over **`15-year`** technical lifetime -> Capital Recovery Factor `CRF = 0.091041`.
    - Round-trip efficiency: `eta_c = eta_d = 0.93` -> `RTE = 86.49%` (aligned with NREL ATB 85% baseline and commercial LFP PCS specs), SOC safety envelope `[0.15, 0.90]`.
- **Dual-Metric Battery Wear Reporting (Step-Stress Formal Proxy + Independent Rainflow DoD Cross-Check):**
  1. **Discrete 15-min C-rate² / Step-Flux × Arrhenius Wear Proxy (`2.5e-4 * dSOC_15m^2 * Phi_T(T)`, `Ea/R = 4,000 K`, redline `40e-7/step`, `20%` EOL):** Step-additive rate/thermal stress proxy matched 1-to-1 with Lean 4 `LithiumBESS.lean` (`stepDegUnits <= 40`, `2.0%/yr` annual budget) and priced against `65%` pack replacement share of net BESS capital basis.
  2. **Independent ASTM E1049 Rainflow Cycle-Counting + Xu et al. (2018) Nonlinear DoD Stress Cross-Check (`S_delta(DoD) = 4.0e-5 * DoD^2.03 * Phi_T(T_cyc)`):** Standard 3-point turning-point ASTM E1049-85 Rainflow extraction (with exact SOC path-length conservation verification) calibrated to commercial utility LFP (`5,000` full 100%-DoD cycles at `25°C` to `20%` EOL fade) and reported side-by-side with annual MWh throughput in `results_summary.json`.
  - Bolun Xu, Alexandre Oudalov, Andreas Ulbig, Göran Andersson, and Daniel S. Kirschen, *"Modeling of Lithium-Ion Battery Degradation for Cell Life Assessment"*, *IEEE Transactions on Smart Grid*, vol. 9, no. 2, pp. 1131–1140, March 2018, DOI: https://doi.org/10.1109/TSG.2016.2578950
  - NREL BLAST-Lite (Battery Lifetime Analysis and Simulation Tool): https://github.com/NREL/BLAST-Lite

### Economic & Statutory Governance (ERCOT 4CP + Whole-Hour DAM Ancillary Services + IRA 26 U.S.C. §48E)
- **PUCT ERCOT 4CP Wholesale Transmission Service Matrix (`$68.54/kW-yr` = `$17.135/kW` per monthly 4CP peak):**
  - Public Utility Commission of Texas (PUCT), 16 TAC § 25.192; Docket No. 56050 (*2024 Wholesale Transmission Service Charges for ERCOT*) and Docket No. 57491 (*2025 Wholesale Transmission Service Charges for ERCOT*, Final Order June 5, 2025): https://interchange.puc.texas.gov/search/filings/?ControlNumber=57491
  - Sensitivity also evaluates `$60/kW-yr` to `$75/kW-yr` TDU TCRF pass-through band (e.g., Oncor/CenterPoint/AEP Texas).
- **Strict Whole-Hour ERCOT DAM Ancillary Service Settlement (Single-Service DAM RRS + Whole-Hour GPU CLR):**
  - ERCOT Nodal Protocols Section 8 (Performance Monitoring) and Day-Ahead Market Ancillary Service rules (hourly `HE 1..24` awards, 1-hour sustained energy duration for RRS, 2-hour duration for ECRS): https://www.ercot.com/mktrules/nprotocols
  - **Zero ex-post switching & zero charging-hour credit:** BESS participates in a **single committed hourly DAM RRS service** (no ex-post `max(RRS, ECRS)` switching). If any 15-min interval in hour `h` is a 4CP alert OR has BESS charging (`p_bess > 0`), the hourly DAM BESS RRS award is strictly `0 MW`. Otherwise, the hourly award equals the minimum across all 4 intervals of `min(P_max - max(0, -p_bess[i]), (min(soc_start[i], soc_end[i]) - soc_min) * E_nom * eta_d / 1.0 h)`, valued at real 2024 hourly `rrs_mcpc_h * 0.80` (conservative `80%` DAM capture). An independent single-service hourly DAM ECRS sensitivity (`deliv_mwh / 2.0 h`, no switching) is also reported in `results_summary.json`.
  - **Whole-hour GPU DAM CLR:** Eligible ONLY in hours where all 4 intervals run at full interactive clock (`f == 100%`) with zero 4CP alert; bids a conservative `25%` of instantaneous SLO-safe curtailable headroom (`0.25 * (P(100%) - P(75%))/1000 = 0.867 MW`) at `rrs_mcpc_h * 0.80`, applied identically to `gpu_only_dvfs` and `physrule_tensor`. Both with-AS, ex-AS, greenfield all-in, and brownfield OpEx (`$0` incremental CAPEX) totals are reported transparently.
- **U.S. Inflation Reduction Act — 26 U.S.C. § 48E Clean Electricity Investment Credit (`30%` Standalone Energy Storage ITC):**
  - Statutory text: https://uscode.house.gov/view.xhtml?req=granuleid:USC-prelim-title26-section48E&num=0&edition=prelim
  - U.S. Treasury / IRS Final Regulations, Treasury Decision 10024 (`90 FR 4006`, published January 15, 2025; effective for energy storage technology `>= 5 kWh` placed in service after December 31, 2024, meeting Prevailing Wage & Apprenticeship requirements for the full `30%` rate): https://www.federalregister.gov/d/2025-00196
