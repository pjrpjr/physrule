import PhysRule.Core
import PhysRule.ERCOT

/-!
# PhysRule.SiliconGPU — Carrier A: Silicon H100 AI Compute Cluster (`PhysDyn ERCOTEnv`)

Instantiates `PhysRule.Core.PhysDyn` for a 10.0 MW NVIDIA H100 SXM5 AI compute pod
(`1,000` HGX H100 8-GPU nodes = `8,000` H100 SXM5 GPUs @ `10.0 kW/node`:
`8.0 MW` interactive inference slice + `0..2.0 MW` deferrable batch slice):
1. DVFS cubic CMOS power law with realistic `25%` non-DVFS static/host/HBM3/NVSwitch
   overhead: `P_inf(f) = P_static + P_dyn * (f/100)^3`
   (`P_static = 2,000 kW`, `P_dyn = 6,000 kW`; `f = 75%` cuts 43.4% interactive power
   to `4,531 kW`, while the SLO floor `f = 73%` still draws `4,334 kW > 3,500 kW`).
2. Discrete thermal RC inertia ODE (`Δt = 900 s`, `G_cool = 260 kW/K`,
   `C_th = 130 kWh/K = 468,000 kJ/K`, `τ = 30 min`, `α = 0.5`):
   `C_th * (T_{t+1} - T_t) / Δt = P_t - G_cool * (T_t - max(T_min, T_amb))`,
   covering the full Abilene 2024 ambient range `[-15.1°C, 44.0°C]` with
   `T_t ∈ [10.00°C, 83.00°C]`.
3. Memory-bandwidth-dominated LLM decode tail-latency SLO upper bound
   (Patel ASPLOS '24 / DynamoLLM HPCA '25):
   `L(f) = L_mem + L_comp * (100 / f) ≤ L_SLO` (`60 + 4000/f ≤ 115 ms ⟺ f ≥ 73`).
-/

namespace PhysRule
namespace SiliconGPU

/-- Hardware and thermal parameters for an AI GPU cluster (exact integer units). -/
structure GPUParams where
  pStaticKW   : Nat  -- Non-DVFS static/host/HBM3/NVSwitch power of interactive slice (kW)
  pDynKW      : Nat  -- Nominal DVFS-scalable dynamic CMOS power at f = 100% (kW)
  batchMaxKW  : Nat  -- Maximum deferrable batch compute load (kW)
  baseRefKW   : Int  -- Reference uncurtailed baseline demand for CLR measurement (kW)
  freqMin     : Nat  -- Minimum safe DVFS clock (%)
  freqMax     : Nat  -- Maximum nominal DVFS clock (%)
  latMemMs    : Nat  -- Memory-bandwidth/communication fixed decode latency component (ms)
  latCompMs   : Nat  -- Compute latency component at f = 100% (ms)
  latSloMs    : Nat  -- Hard P99 inference tail-latency SLO ceiling (ms)
  cThKJPerK   : Int  -- Effective coolant + chassis thermal capacitance (kJ/K)
  gCoolKWPerK : Int  -- Cooling conductance (kW/K)
  dtSec       : Int  -- Discrete interval length (s; 900 s = 15 min)
  tMinCC      : Int  -- Minimum safe operating & freeze-protected CDU coolant floor (centi-°C)
  tMaxCC      : Int  -- Maximum junction/thermal throttling limit (centi-°C)

/-- Canonical 10.0 MW NVIDIA H100 SXM5 pod (`1,000 × 8-GPU HGX H100 nodes = 8,000 H100s` @ `10.0 kW/node`):
    - 8.0 MW interactive (`2,000 kW` non-DVFS static/host/HBM3/NVSwitch + `6,000 kW` cubic dynamic)
      + `0..2.0 MW` deferrable batch
    - `L(f) = 60 + 40*(100/f)` (`L(100) = 100 ms`, `L_SLO = 115 ms`) -> sharp threshold `f ≥ 73`
    - `G_cool = 260 kW/K`, `τ = 30 min`, `C_th = 130 kWh/K = 468,000 kJ/K` (`α = 0.5`),
      `T_min = 10.00°C` (CDU freeze-protection floor), `T_max = 83.00°C`. -/
def h100Cluster10MW : GPUParams :=
  { pStaticKW := 2000
    pDynKW := 6000
    batchMaxKW := 2000
    baseRefKW := 9000
    freqMin := 50
    freqMax := 100
    latMemMs := 60
    latCompMs := 40
    latSloMs := 115
    cThKJPerK := 468000
    gCoolKWPerK := 260
    dtSec := 900
    tMinCC := 1000
    tMaxCC := 8300 }

/-- Internal thermal state of the silicon cluster (centi-°C). -/
structure GPUState where
  tempCC : Int
  deriving DecidableEq, Repr

/-- Control input: DVFS clock frequency (%) and deferrable batch power (kW). -/
structure GPUCtrl where
  freqPct : Nat
  batchKW : Nat
  deriving DecidableEq, Repr

/-- DVFS cubic power law for the interactive inference slice (kW). -/
def dvfsPowerKW (cfg : GPUParams) (f : Nat) : Nat :=
  cfg.pStaticKW + (cfg.pDynKW * (f * f * f)) / 1000000

/-- Total GPU cluster electrical draw (kW). -/
def totalPowerKW (cfg : GPUParams) (u : GPUCtrl) : Nat :=
  dvfsPowerKW cfg u.freqPct + u.batchKW

/-- Exact division-free inference tail-latency SLO predicate:
    `L_mem + L_comp * 100 / f ≤ L_SLO` for `f > 0`. -/
def sloHolds (cfg : GPUParams) (f : Nat) : Prop :=
  f > 0 ∧ cfg.latMemMs * f + cfg.latCompMs * 100 ≤ cfg.latSloMs * f

/-- Effective CDU coolant sink temperature (centi-°C), clamped at the
    `10.00°C` freeze-protected coolant floor (`max tMinCC tAmbCC`) to cover
    sub-freezing winter ambients (e.g., Abilene 2024 minimum `-15.1°C`). -/
def effAmbientCC (cfg : GPUParams) (tAmbCC : Int) : Int :=
  max cfg.tMinCC tAmbCC

/-- Forward-Euler discrete thermal RC inertia ODE update (centi-°C):
    `C_th * (T_{t+1} - T_t) / Δt = P_t - G_cool * (T_t - max(T_min, T_amb))`. -/
def nextTempCC (cfg : GPUParams) (tAmbCC tCurrCC pKW : Int) : Int :=
  let tEff := effAmbientCC cfg tAmbCC
  tCurrCC + (100 * cfg.dtSec * pKW - cfg.gCoolKWPerK * cfg.dtSec * (tCurrCC - tEff)) / cfg.cThKJPerK

/-- Carrier A instantiation onto `PhysRule.Core.PhysDyn`. -/
def siliconGPUDyn (cfg : GPUParams) : PhysDyn ERCOTEnv where
  State := GPUState
  Ctrl := GPUCtrl
  step := fun e s u =>
    { tempCC := nextTempCC cfg e.ambientTempCC s.tempCC (totalPowerKW cfg u : Int) }
  observe := fun _ _ u =>
    { netPowerKW := (totalPowerKW cfg u : Int)
      basePowerKW := cfg.baseRefKW
      storageCapKWh := 0
      serviceOk := sloHolds cfg u.freqPct }
  stateSafe := fun s => cfg.tMinCC ≤ s.tempCC ∧ s.tempCC ≤ cfg.tMaxCC
  ctrlAdm := fun _ _ u =>
    cfg.freqMin ≤ u.freqPct ∧ u.freqPct ≤ cfg.freqMax ∧ u.batchKW ≤ cfg.batchMaxKW
  wearCost := fun _ _ _ => 0

/-- Canonical H100 10 MW carrier instance. -/
def h100Dyn : PhysDyn ERCOTEnv := siliconGPUDyn h100Cluster10MW

/-! ## Physical Lemmas for Carrier A -/

theorem nat_cube_mono {a b : Nat} (h : a ≤ b) : a * a * a ≤ b * b * b :=
  Nat.mul_le_mul (Nat.mul_le_mul h h) h

/-- DVFS cubic power is monotonically non-decreasing in clock frequency. -/
theorem dvfs_power_mono (cfg : GPUParams) {f₁ f₂ : Nat} (h : f₁ ≤ f₂) :
    dvfsPowerKW cfg f₁ ≤ dvfsPowerKW cfg f₂ := by
  unfold dvfsPowerKW
  apply Nat.add_le_add_left
  exact Nat.div_le_div_right (Nat.mul_le_mul_left cfg.pDynKW (nat_cube_mono h))

/-- Exact H100 DVFS benchmarks (`25%` static/host/HBM3/NVSwitch + `75%` cubic dynamic):
    - nominal `f = 100%` draws `8,000 kW`
    - 4CP co-control setpoint `f = 75%` draws `4,531 kW` (`-43.4%` interactive power)
    - sharp SLO floor `f = 73%` draws `4,334 kW` (still strictly above `3,500 kW` 4CP cap). -/
theorem h100_dvfs_benchmarks :
    dvfsPowerKW h100Cluster10MW 100 = 8000 ∧
    dvfsPowerKW h100Cluster10MW 75 = 4531 ∧
    dvfsPowerKW h100Cluster10MW 73 = 4334 := by
  decide

/-- Sharp memory-bound LLM decode SLO threshold: `60 + 4000/f ≤ 115 ms ⟺ f ≥ 73`
    (`L(75) = 113.33 ms`, `L(73) = 114.79 ms`, `L(72) = 115.56 ms > 115 ms`). -/
theorem h100_slo_iff_freq_ge_73 (f : Nat) :
    sloHolds h100Cluster10MW f ↔ f ≥ 73 := by
  unfold sloHolds h100Cluster10MW
  dsimp only
  omega

/-- Any SLO-compliant H100 control draws at least `4,334 kW` (irreducible silicon floor,
    strictly exceeding the `3,500 kW` ERCOT 4CP cap). -/
theorem h100_slo_power_floor (u : GPUCtrl) (hSlo : sloHolds h100Cluster10MW u.freqPct) :
    4334 ≤ totalPowerKW h100Cluster10MW u := by
  have hf : 73 ≤ u.freqPct := (h100_slo_iff_freq_ge_73 u.freqPct).mp hSlo
  have hMono : dvfsPowerKW h100Cluster10MW 73 ≤ dvfsPowerKW h100Cluster10MW u.freqPct :=
    dvfs_power_mono h100Cluster10MW hf
  have h73 : dvfsPowerKW h100Cluster10MW 73 = 4334 := h100_dvfs_benchmarks.2.2
  unfold totalPowerKW
  omega

/-- Any admissible H100 control draws at most `10,000 kW` (cluster nameplate). -/
theorem h100_adm_power_le_nameplate (e : ERCOTEnv) (s : GPUState) (u : GPUCtrl)
    (hAdm : h100Dyn.ctrlAdm e s u) :
    totalPowerKW h100Cluster10MW u ≤ 10000 := by
  rcases hAdm with ⟨_, hfMax, hbMax⟩
  have hfMax' : u.freqPct ≤ 100 := hfMax
  have hbMax' : u.batchKW ≤ 2000 := hbMax
  have hMono : dvfsPowerKW h100Cluster10MW u.freqPct ≤ dvfsPowerKW h100Cluster10MW 100 :=
    dvfs_power_mono h100Cluster10MW hfMax'
  have h100 : dvfsPowerKW h100Cluster10MW 100 = 8000 := h100_dvfs_benchmarks.1
  unfold totalPowerKW
  omega

/-- Forward thermal safety invariance of the H100 discrete RC ODE across the ENTIRE
    Abilene 2024 ambient range `[-15.1°C, 44.0°C]` (in fact ALL `T_amb ≤ 44.00°C` via
    the `10.00°C` freeze-protected CDU coolant floor):
    whenever `T_t ∈ [10°C, 83°C]`, `T_amb ≤ 44.00°C`, and `0 ≤ P_t ≤ 10,000 kW`,
    the next temperature `T_{t+1}` remains strictly within `[10°C, 83°C]`.
    (Steady state at `44.00°C` and `10,000 kW`: `44.00 + 10000/260 = 82.46°C ≤ 83.00°C`.) -/
theorem h100_thermal_step_safe (tAmbCC tCurrCC pKW : Int)
    (hAmbHi : tAmbCC ≤ 4400)
    (hCurrLo : 1000 ≤ tCurrCC) (hCurrHi : tCurrCC ≤ 8300)
    (hPLo : 0 ≤ pKW) (hPHi : pKW ≤ 10000) :
    1000 ≤ nextTempCC h100Cluster10MW tAmbCC tCurrCC pKW ∧
    nextTempCC h100Cluster10MW tAmbCC tCurrCC pKW ≤ 8300 := by
  unfold nextTempCC effAmbientCC h100Cluster10MW
  dsimp only
  omega

/-- Lifting `h100_thermal_step_safe` directly onto `h100Dyn.stateSafe`. -/
theorem h100_step_preserves_safe (e : ERCOTEnv) (s : GPUState) (u : GPUCtrl)
    (hSafe : h100Dyn.stateSafe s) (hAdm : h100Dyn.ctrlAdm e s u)
    (hAmbHi : e.ambientTempCC ≤ 4400) :
    h100Dyn.stateSafe (h100Dyn.step e s u) := by
  have hPLe : totalPowerKW h100Cluster10MW u ≤ 10000 := h100_adm_power_le_nameplate e s u hAdm
  exact h100_thermal_step_safe e.ambientTempCC s.tempCC (totalPowerKW h100Cluster10MW u : Int)
    hAmbHi hSafe.1 hSafe.2 (Int.natCast_nonneg _) (by omega)

end SiliconGPU
end PhysRule
