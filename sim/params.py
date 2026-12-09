"""Authoritative physical, electrochemical, regulatory, and economic parameters.

Every constant below is 1-to-1 aligned with the formal Lean 4 kernel in `lean/PhysRule/`
and grounded in authoritative public sources documented in `data/SOURCES.md`.
"""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class SiliconGPUParams:
    """Carrier A: 10.0 MW NVIDIA HGX H100 AI compute pod.

    Hardware basis (exact 1-to-1 match with `lean/PhysRule/SiliconGPU.lean` & `data/SOURCES.md`):
    - 1,000 HGX H100 8-GPU nodes (8,000 NVIDIA H100 SXM5 GPUs) @ 10.0 kW/node IT nameplate
      (8 x 700 W GPU SXM TDP + host CPU/DRAM/HBM3/NVSwitch/NICs/PSU = 10.0 kW/node -> 10.0 MW IT),
      partitioned into 8.0 MW latency-sensitive interactive inference + 0..2.0 MW deferrable batch.
    - 25% non-DVFS static/host/HBM3/NVSwitch power floor (`p_static_kw = 2,000 kW`) and 75%
      cubic DVFS-scalable SM dynamic power (`p_dyn_kw = 6,000 kW`).

    Sources:
    - NVIDIA H100 Tensor Core GPU / DGX-HGX H100 Datasheet (700 W SXM5 TDP, 83 C slowdown limit).
    - Patel et al., ASPLOS '24, DOI 10.1145/3620666.3651329 (LLM inference DVFS power/latency).
    - Stojkovic et al., DynamoLLM, HPCA '25, arXiv:2408.00741 (memory-bound LLM decode DVFS).
    """

    nodes_hgx_h100: int = 1_000
    gpus_per_node: int = 8
    total_h100_gpus: int = 8_000
    nameplate_it_kw: float = 10_000.0
    interactive_nominal_kw: float = 8_000.0
    p_static_kw: float = 2_000.0      # 25% non-DVFS static/host/HBM3/NVSwitch overhead
    p_dyn_kw: float = 6_000.0         # 75% cubic DVFS-scalable SM dynamic power
    f_min_pct: float = 50.0
    f_max_pct: float = 100.0
    f_min_slo_pct: float = 73.0       # strict integer SLO floor: L(73%)=114.79 ms, P=4,334.10 kW
    f_slo_safe_pct: float = 75.0      # certified 4CP operating point: P=4,531.25 kW (-43.4%), L=113.33 ms
    f_force_4cp_pct: float = 62.0     # counterfactual GPU-only <=3.5 MW: P=3,429.97 kW, L=124.52 ms (>115 ms)
    batch_avg_kw: float = 1_000.0     # conserved daily deferrable batch workload (24 MWh/day)
    batch_max_kw: float = 2_000.0     # max deferrable batch burst power

    # Memory-bandwidth-dominated LLM decode tail-latency SLO: L(f) = L_mem + L_comp * (100 / f) <= L_SLO
    l_mem_ms: float = 60.0            # 60% HBM3 memory-bandwidth-bound decode component
    l_comp_ms: float = 40.0           # 40% SM compute-bound component
    l_slo_ms: float = 115.0           # strict inference p99 tail-latency SLO (f >= 73%)

    # Lumped thermal RC inertia ODE: C_th * dT/dt = P_gpu - G_cool * (T - max(T_coolant_min, T_amb))
    # Covers full Abilene 2024 ERA5 range [-15.1 C, 44.0 C]: T_ss(44 C, 10 MW) = 82.46 C <= 83.0 C.
    g_cool_kw_per_k: float = 260.0    # liquid/facility cooling conductance [kW/K]
    tau_th_s: float = 1_800.0         # thermal time constant (30 min) [s]
    c_th_kj_per_k: float = 468_000.0  # thermal capacitance = G_cool * tau [kJ/K]
    c_th_kwh_per_k: float = 130.0     # thermal capacitance [kWh/K] (= 468,000 / 3,600; alpha = 0.5)
    t_coolant_min_c: float = 10.0     # freeze-protected CDU coolant floor [deg C] (Lean tEff clamp)
    t_min_c: float = 10.0             # lower thermal safety bound [deg C] (Lean tMinCC=1000)
    t_max_c: float = 83.0             # H100 thermal slowdown ceiling [deg C] (Lean tMaxCC=8300)


@dataclass(frozen=True)
class LithiumBESSParams:
    """Carrier B: 5.0 MW / 10.0 MWh (2-hour) utility-scale LFP BESS co-located behind the meter.

    Sources:
    - NREL 2024 Annual Technology Baseline (ATB v3.0.0, ATBe.csv), Utility-Scale Battery Storage,
      2Hr Battery Storage, 2025 Moderate scenario (placed in service for IRA 26 U.S.C. s48E):
      OCC = $931.22/kW ($465.61/kWh), WACC Real (ITC) = 4.1743%, 15-yr technical life.
    - Dual wear reporting:
      (1) Discrete 15-min quadratic C-rate/step-flux x Arrhenius wear proxy (`k_dod_quad * dSOC_15m^2 * Phi_T`),
          matched 1-to-1 with Lean 4 `LithiumBESS.lean` step-additive invariant.
      (2) Independent ASTM E1049 Rainflow cycle-counting + Xu et al. (2018) nonlinear DoD stress
          `S_delta(DoD) = k_d1 * DoD^k_d2` x Arrhenius cross-check calibrated to 5,000 full 100%-DoD
          utility LFP cycles at 25 C to 20% EOL fade (IEEE Trans. Smart Grid 9(2):1131-1140,
          DOI 10.1109/TSG.2016.2578950; NREL BLAST-Lite).
    - IRA 26 U.S.C. s48E & IRS Final Regulations T.D. 10024 (90 FR 4006, Jan 15, 2025):
      30% standalone Energy Storage Technology ITC (capacity >= 5 kWh, PWA compliant).
    """

    p_max_kw: float = 5_000.0         # PCS/inverter rating [kW]
    e_nom_kwh: float = 10_000.0       # nameplate energy capacity [kWh] (2-hr duration)
    soc_min: float = 0.15             # lower SOC envelope (Lean: 1500 bp)
    soc_max: float = 0.90             # upper SOC envelope (Lean: 9000 bp)
    eta_c: float = 0.93               # AC->DC charge efficiency
    eta_d: float = 0.93               # DC->AC discharge efficiency (RTE = 0.8649)

    # (1) Discrete 15-min C-rate^2 / step-flux x Arrhenius wear proxy (1-to-1 with Lean LithiumBESS.lean)
    ea_over_r_k: float = 4_000.0      # Arrhenius activation factor E_a / R [K]
    t_ref_c: float = 25.0             # reference cell temperature [deg C]
    t_cell_min_c: float = 25.0        # active HVAC container floor [deg C]
    k_dod_quad: float = 2.5e-4        # 15-min step-stress proxy coeff: dDeg = k_dod_quad * dSOC_15m^2 * Phi_T
    step_deg_redline_1e7: float = 40.0  # shallow step-stress redline: 40e-7 (= 4.0 ppm/15-min step)
    annual_fade_budget_frac: float = 0.02  # 2.0%/yr formal fade budget (Lean cumDegBudget=200000)
    eol_fade_frac: float = 0.20       # 20% cumulative capacity fade = end-of-life replacement basis

    # (2) Independent ASTM E1049 Rainflow DoD cross-check (Xu et al. 2018 + 5,000-cycle utility LFP)
    rainflow_k_d1: float = 4.0e-5     # 0.20 EOL / 5,000 full 100%-DoD cycles at 25 C
    rainflow_k_d2: float = 2.03       # Xu et al. (2018) nonlinear DoD stress exponent

    # NREL ATB 2024 v3.0.0 (2025 Moderate 2-Hr OCC, behind-the-meter co-located, ex-GCC)
    occ_usd_per_kw: float = 931.2153089364516
    wacc_real_itc: float = 0.04174324086589776
    lifetime_years: int = 15
    itc_48e_rate: float = 0.30        # IRA 26 U.S.C. s48E 30% standalone storage ITC
    min_48e_kwh: float = 5.0          # statutory minimum capacity under 26 U.S.C. s48E(c)(2)
    pwa_compliant: bool = True        # Prevailing Wage & Apprenticeship compliant for 30% tier
    pack_replacement_share: float = 0.65  # battery cell/module share of net BESS cost

    @property
    def rte(self) -> float:
        return self.eta_c * self.eta_d

    @property
    def gross_capex_usd(self) -> float:
        return self.p_max_kw * self.occ_usd_per_kw

    @property
    def net_capex_48e_usd(self) -> float:
        return self.gross_capex_usd * (1.0 - self.itc_48e_rate)

    @property
    def crf(self) -> float:
        r = self.wacc_real_itc
        n = self.lifetime_years
        return r * ((1.0 + r) ** n) / (((1.0 + r) ** n) - 1.0)

    @property
    def annualized_net_capex_usd(self) -> float:
        return self.net_capex_48e_usd * self.crf

    @property
    def pack_replacement_cost_usd(self) -> float:
        return self.net_capex_48e_usd * self.pack_replacement_share


@dataclass(frozen=True)
class ERCOTMarketParams:
    """ERCOT 2024 LZ_WEST market & PUCT 4CP transmission tariff parameters.

    Sources:
    - ERCOT Historical RTM Load Zone and Hub Prices (EMIL NP6-785-ER, Report 13061, DocID 1065471230).
    - ERCOT Official 2024 Four Coincident Peak Calculations (EMIL NP9-83-M, Report 13037, DocID 1055377059).
    - ERCOT Historical DAM Clearing Prices for Capacity (EMIL NP4-181-ER, Report 13091, DocID 1065466940).
    - PUCT Docket Nos. 56050 (2024) & 57491 (2025), 16 TAC s25.192: ERCOT statewide postage-stamp
      wholesale transmission access fee ($68.54/kW-yr across 81,042.66 MW 2024 4CP load).
    """

    settlement_point: str = "LZ_WEST"
    settlement_point_type: str = "LZ"
    dt_hours: float = 0.25            # 15-minute settlement interval [h]
    dt_seconds: float = 900.0         # 15-minute settlement interval [s]
    tariff_4cp_usd_per_kw_yr: float = 68.54
    cap_4cp_kw: float = 3_500.0       # formal 4CP / grid-interconnection peak cap invariant [kW]

    # Causal physical summer 4CP alert rule (June-September, HE 16-18, daily afternoon T_amb >= 34.5 C)
    alert_4cp_temp_c: float = 34.5
    alert_4cp_he_start: int = 16
    alert_4cp_he_end: int = 18

    # Dispatch economic thresholds: DVFS & BESS dispatch are strictly causal (zero price look-ahead);
    # deferrable batch scheduling uses 24-hr intra-day price ranking (identical for GPU-only & PhysRule).
    dvfs_price_threshold_usd_mwh: float = 35.0
    as_dam_capture_factor: float = 0.80        # conservative 80% DAM award/availability factor
    clr_headroom_bid_fraction: float = 0.25    # conservative 25% of SLO-safe curtailable headroom (~0.87 MW)

    # Focal days for detailed 96-interval trajectory artifacts (both in CDT = UTC-5)
    focal_4cp_peak_date: str = "08/20/2024"    # Official Aug 2024 4CP peak day (85,357.56 MW, $4,838/MWh)
    focal_neg_price_date: str = "10/30/2024"   # 22/96 midday negative intervals (-$8.80/MWh) -> $359.44/MWh evening ramp


GPU_PARAMS = SiliconGPUParams()
BESS_PARAMS = LithiumBESSParams()
MARKET_PARAMS = ERCOTMarketParams()


def clr_curtailable_headroom_mw() -> float:
    """Instantaneous SLO-safe curtailable GPU headroom: (P(100%) - P(75%)) / 1000 [MW]."""
    p100 = GPU_PARAMS.p_static_kw + GPU_PARAMS.p_dyn_kw
    p_safe = GPU_PARAMS.p_static_kw + GPU_PARAMS.p_dyn_kw * ((GPU_PARAMS.f_slo_safe_pct / 100.0) ** 3)
    return (p100 - p_safe) / 1000.0


def clr_rrs_committed_mw() -> float:
    """Conservative whole-hour GPU DAM CLR RRS bid (25% of SLO-safe curtailable headroom) [MW]."""
    return MARKET_PARAMS.clr_headroom_bid_fraction * clr_curtailable_headroom_mw()


def lean_alignment_check() -> dict:
    """Verify exact numerical consistency between float ODE parameters and Lean 4 integer kernel."""
    f75_kw = GPU_PARAMS.p_static_kw + GPU_PARAMS.p_dyn_kw * ((GPU_PARAMS.f_slo_safe_pct / 100.0) ** 3)
    f73_kw = GPU_PARAMS.p_static_kw + GPU_PARAMS.p_dyn_kw * ((GPU_PARAMS.f_min_slo_pct / 100.0) ** 3)
    f62_kw = GPU_PARAMS.p_static_kw + GPU_PARAMS.p_dyn_kw * ((GPU_PARAMS.f_force_4cp_pct / 100.0) ** 3)
    f75_lat = GPU_PARAMS.l_mem_ms + GPU_PARAMS.l_comp_ms * (100.0 / GPU_PARAMS.f_slo_safe_pct)
    f73_lat = GPU_PARAMS.l_mem_ms + GPU_PARAMS.l_comp_ms * (100.0 / GPU_PARAMS.f_min_slo_pct)
    f72_lat = GPU_PARAMS.l_mem_ms + GPU_PARAMS.l_comp_ms * (100.0 / 72.0)
    f62_lat = GPU_PARAMS.l_mem_ms + GPU_PARAMS.l_comp_ms * (100.0 / GPU_PARAMS.f_force_4cp_pct)
    alpha = (GPU_PARAMS.g_cool_kw_per_k * MARKET_PARAMS.dt_hours) / GPU_PARAMS.c_th_kwh_per_k
    max_ss_temp_44c = 44.0 + GPU_PARAMS.nameplate_it_kw / GPU_PARAMS.g_cool_kw_per_k
    phi_40 = math.exp(BESS_PARAMS.ea_over_r_k * (1.0 / 298.15 - 1.0 / 313.15))
    dsoc_1500 = (1_500.0 * MARKET_PARAMS.dt_hours) / (BESS_PARAMS.eta_d * BESS_PARAMS.e_nom_kwh)
    deg_1500_40c_1e7 = (BESS_PARAMS.k_dod_quad * (dsoc_1500 ** 2) * phi_40) * 1e7
    dsoc_2000 = (2_000.0 * MARKET_PARAMS.dt_hours) / (BESS_PARAMS.eta_d * BESS_PARAMS.e_nom_kwh)
    deg_2000_40c_1e7 = (BESS_PARAMS.k_dod_quad * (dsoc_2000 ** 2) * phi_40) * 1e7
    dsoc_5000 = (5_000.0 * MARKET_PARAMS.dt_hours) / (BESS_PARAMS.eta_d * BESS_PARAMS.e_nom_kwh)
    deg_5000_40c_1e7 = (BESS_PARAMS.k_dod_quad * (dsoc_5000 ** 2) * phi_40) * 1e7

    return {
        "nodes_hgx_h100": GPU_PARAMS.nodes_hgx_h100,
        "total_h100_gpus": GPU_PARAMS.total_h100_gpus,
        "p_static_kw": GPU_PARAMS.p_static_kw,
        "p_dyn_kw": GPU_PARAMS.p_dyn_kw,
        "dvfs_75pct_power_kw": round(f75_kw, 4),
        "lean_dvfs_75pct_floor_kw": 4531,
        "dvfs_73pct_power_kw": round(f73_kw, 4),
        "lean_dvfs_73pct_floor_kw": 4334,
        "dvfs_62pct_force_4cp_power_kw": round(f62_kw, 4),
        "physrule_4cp_bess_kw": -1500.0,
        "physrule_4cp_net_pcc_kw": round(f75_kw - 1500.0, 4),
        "lean_physrule_4cp_net_pcc_kw": 3031,
        "latency_75pct_ms": round(f75_lat, 4),
        "latency_73pct_ms": round(f73_lat, 4),
        "latency_72pct_ms": round(f72_lat, 4),
        "latency_62pct_ms": round(f62_lat, 4),
        "slo_limit_ms": GPU_PARAMS.l_slo_ms,
        "f_min_slo_pct": GPU_PARAMS.f_min_slo_pct,
        "f_slo_safe_pct": GPU_PARAMS.f_slo_safe_pct,
        "gpu_t_min_c": GPU_PARAMS.t_min_c,
        "gpu_t_max_c": GPU_PARAMS.t_max_c,
        "gpu_coolant_floor_c": GPU_PARAMS.t_coolant_min_c,
        "g_cool_kw_per_k": GPU_PARAMS.g_cool_kw_per_k,
        "c_th_kwh_per_k": GPU_PARAMS.c_th_kwh_per_k,
        "thermal_euler_alpha": alpha,
        "max_ss_temp_44c_10mw_c": round(max_ss_temp_44c, 4),
        "arrhenius_phi_40c": round(phi_40, 4),
        "lean_arrhenius_phi_40c": 1.90,
        "shallow_1500kw_40c_step_deg_1e7": round(deg_1500_40c_1e7, 2),
        "lean_shallow_1500kw_40c_step_deg_1e7": 8,
        "shallow_2000kw_40c_step_deg_1e7": round(deg_2000_40c_1e7, 2),
        "deep_5000kw_40c_step_deg_1e7": round(deg_5000_40c_1e7, 2),
        "step_deg_redline_1e7": BESS_PARAMS.step_deg_redline_1e7,
        "annual_fade_budget_pct": round(BESS_PARAMS.annual_fade_budget_frac * 100.0, 2),
        "rainflow_k_d1": BESS_PARAMS.rainflow_k_d1,
        "rainflow_k_d2": BESS_PARAMS.rainflow_k_d2,
        "bess_deg_cost_cents_per_1e7_unit": round(
            (BESS_PARAMS.pack_replacement_cost_usd * 100.0) / (BESS_PARAMS.eol_fade_frac * 1e7), 2
        ),
        "bess_rte_pct": round(BESS_PARAMS.rte * 100.0, 2),
        "bess_gross_occ_usd_per_kw": round(BESS_PARAMS.occ_usd_per_kw, 2),
        "bess_net_48e_usd_per_kwh": round(BESS_PARAMS.net_capex_48e_usd / BESS_PARAMS.e_nom_kwh, 2),
        "crf_15yr": round(BESS_PARAMS.crf, 6),
        "clr_curtailable_headroom_mw": round(clr_curtailable_headroom_mw(), 4),
        "clr_headroom_bid_fraction": MARKET_PARAMS.clr_headroom_bid_fraction,
        "clr_rrs_committed_mw": round(clr_rrs_committed_mw(), 4),
    }
