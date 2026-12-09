import PhysRule.Core
import PhysRule.ERCOT

/-!
# PhysRule.LithiumBESS — Carrier B: Utility-Scale Li-Ion BESS (`PhysDyn ERCOTEnv`)

Instantiates the EXACT SAME `PhysRule.Core.PhysDyn` interface for a completely
different physical domain: a 5.0 MW / 10.0 MWh utility-scale Lithium-ion Battery
Energy Storage System (2-hour duration, NREL ATB 2024 parameters):
1. State-of-Charge (SOC) safety envelope: `[0.15, 0.90]` (`[1500, 9000]` bp, `1 bp = 1 kWh`).
2. Asymmetric round-trip efficiency dynamics (`η_c = 93%`, `η_d = 93%`, `η_RT = 86.49%`).
3. Discrete 15-min quadratic C-rate/step-flux × Arrhenius wear proxy (calibrated to
   LFP rate/thermal stress, paired with an independent Rainflow cycle-DoD cross-check
   in `sim/`) with strict per-step shallow-cycling redline (`≤ 40`) & annual budget (`≤ 200,000`).
4. US IRA 26 U.S.C. §48E standalone storage eligibility exposed via `PhysPort.storageCapKWh`.
-/

namespace PhysRule
namespace LithiumBESS

/-- Physical, electrochemical, and economic wear parameters for utility-scale BESS. -/
structure BESSParams where
  pMaxKW              : Int  -- Inverter power rating (kW; symmetric charge/discharge)
  eNomKWh             : Nat  -- Nameplate energy capacity (kWh)
  socMinBp            : Int  -- Minimum safe SOC (basis points; 1500 = 15.00%)
  socMaxBp            : Int  -- Maximum safe SOC (basis points; 9000 = 90.00%)
  etaChargePct        : Int  -- One-way charge efficiency (%)
  etaDischargePct     : Int  -- One-way discharge efficiency (%)
  stepDegMax          : Int  -- Per-interval shallow-cycling degradation redline (1e-7 cap units)
  cumDegBudget        : Int  -- Cumulative annual fade budget (1e-7 units; 200,000 = 2.0%/yr)
  capexCentsPerStep   : Int  -- Amortized gross CAPEX per 15-min interval (cents)
  degCostCentsPerUnit : Int  -- Marginal replacement cost per 1e-7 capacity fade unit (cents)

/-- Canonical 5.0 MW / 10.0 MWh utility-scale Li-ion BESS (NREL ATB 2024 v3.0.0):
    - `η_c = η_d = 93%` (`η_RT = 86.49%`), SOC envelope `[15%, 90%]`
    - 2025 Moderate OCC `$465.61/kWh × 10,000 kWh = $4.656M` gross (`15-yr CRF 0.09104`
      -> `$423,891/yr = 1,206 ¢/step`); after 30% IRA §48E ITC (`-362 ¢/step`),
      net annualized CAPEX = `844 ¢/step` (`$325.93/kWh` net = `$3.259M`)
    - Replacement wear (NREL bottom-up 65% cell/module pack share of net CAPEX):
      `0.65 × $3.259M = $2.119M` ÷ `2,000,000` units (20% EOL) = `106 ¢/unit`. -/
def bess5MW10MWh : BESSParams :=
  { pMaxKW := 5000
    eNomKWh := 10000
    socMinBp := 1500
    socMaxBp := 9000
    etaChargePct := 93
    etaDischargePct := 93
    stepDegMax := 40
    cumDegBudget := 200000
    capexCentsPerStep := 1206
    degCostCentsPerUnit := 106 }

/-- Internal electrochemical state: SOC (bp) and cumulative capacity fade (`1e-7` units). -/
structure BESSState where
  socBp  : Int
  cumDeg : Int
  deriving DecidableEq, Repr

/-- BESS power command in universal PCC sign convention:
    `powerKW > 0` = charge from grid; `powerKW < 0` = discharge to site/grid. -/
structure BESSCtrl where
  powerKW : Int
  deriving DecidableEq, Repr

/-- Exact 15-minute (`0.25 h`) SOC change in basis points (`10000 = 100%`),
    with conservative rounding (floor on charging, ceiling on discharge draw). -/
def deltaSocBp (cfg : BESSParams) (pKW : Int) : Int :=
  if pKW ≥ 0 then
    (25 * cfg.etaChargePct * pKW) / (cfg.eNomKWh : Int)
  else
    let d := -pKW
    let denom := cfg.etaDischargePct * (cfg.eNomKWh : Int)
    0 - (250000 * d + denom - 1) / denom

/-- Calibrated integer Arrhenius temperature acceleration factor (% of 25°C baseline):
    matches `100 * exp((Ea/R) * (1/298.15 - 1/(273.15 + T)))` (`Ea/R = 4000 K`) within ~1%
    across `[25°C, 45°C]` (`100` at 25°C, `155` at 35°C, `190` at 40°C). -/
def arrheniusPct (tCellCC : Int) : Int :=
  let dT := if tCellCC > 2500 then tCellCC - 2500 else 0
  100 + (45000 * dT + 10 * (dT * dT)) / 1000000

/-- Discrete 15-min quadratic C-rate/step-flux × Arrhenius wear proxy (`1e-7` units),
    calibrated to LFP rate/thermal stress (paired with an independent Rainflow cycle-DoD
    cross-check in `sim/`). Exact `0` when idle (`pKW = 0`), conservative ceiling rounding
    for nonzero throughput. -/
def stepDegUnits (cfg : BESSParams) (tCellCC pKW : Int) : Int :=
  let dSoc : Int := (Int.natAbs (deltaSocBp cfg pKW) : Int)
  (25 * dSoc * dSoc * arrheniusPct tCellCC + 99999999) / 100000000

/-- Carrier B instantiation onto `PhysRule.Core.PhysDyn`. -/
def lithiumBESSDyn (cfg : BESSParams) : PhysDyn ERCOTEnv where
  State := BESSState
  Ctrl := BESSCtrl
  step := fun e s u =>
    { socBp := s.socBp + deltaSocBp cfg u.powerKW
      cumDeg := s.cumDeg + stepDegUnits cfg e.ambientTempCC u.powerKW }
  observe := fun e _ u =>
    { netPowerKW := u.powerKW
      basePowerKW := 0
      storageCapKWh := cfg.eNomKWh
      serviceOk := stepDegUnits cfg e.ambientTempCC u.powerKW ≤ cfg.stepDegMax }
  stateSafe := fun s =>
    cfg.socMinBp ≤ s.socBp ∧ s.socBp ≤ cfg.socMaxBp ∧
    0 ≤ s.cumDeg ∧ s.cumDeg ≤ cfg.cumDegBudget
  ctrlAdm := fun _ _ u =>
    -cfg.pMaxKW ≤ u.powerKW ∧ u.powerKW ≤ cfg.pMaxKW
  wearCost := fun e _ u =>
    cfg.capexCentsPerStep + stepDegUnits cfg e.ambientTempCC u.powerKW * cfg.degCostCentsPerUnit

/-- Canonical 5 MW / 10 MWh BESS carrier instance. -/
def bessDyn : PhysDyn ERCOTEnv := lithiumBESSDyn bess5MW10MWh

/-! ## Physical & Degradation Lemmas for Carrier B -/

theorem arrhenius_at_25C : arrheniusPct 2500 = 100 := by decide
theorem arrhenius_at_35C : arrheniusPct 3500 = 155 := by decide
theorem arrhenius_at_40C : arrheniusPct 4000 = 190 := by decide

/-- Arrhenius acceleration is monotonically non-decreasing in temperature for `T ≥ 25°C`
    and exceeds `190%` during `≥ 40°C` Texas summer peaks. -/
theorem arrhenius_ge_190_of_hot (tCC : Int) (hHot : 4000 ≤ tCC) :
    190 ≤ arrheniusPct tCC := by
  unfold arrheniusPct
  have hGt : tCC > 2500 := by omega
  simp only [hGt, ↓reduceIte]
  have hdT : 1500 ≤ tCC - 2500 := by omega
  have hSq : 1500 * 1500 ≤ (tCC - 2500) * (tCC - 2500) :=
    Int.mul_le_mul hdT hdT (by omega) (by omega)
  omega

/-- Shallow 15-min BESS discharge (`-1,500 kW` = `0.15C` at `40°C`) withdraws only `4.04%` SOC
    and incurs `8` wear-proxy units (`0.8 ppm`), 5× below the `40`-unit redline. -/
theorem bess_shallow_discharge_metrics :
    deltaSocBp bess5MW10MWh (-1500) = -404 ∧
    stepDegUnits bess5MW10MWh 4000 (-1500) = 8 := by
  decide

/-- Shallow 15-min BESS charge (`+2,000 kW` at `25°C` negative-price wind window)
    adds `+4.65%` SOC and incurs only `6` degradation units (`0.6 ppm`). -/
theorem bess_shallow_charge_metrics :
    deltaSocBp bess5MW10MWh 2000 = 465 ∧
    stepDegUnits bess5MW10MWh 2500 2000 = 6 := by
  decide

/-- Deep 15-min BESS-only discharge (`-4,500 kW` or `-5,000 kW` at `40°C`)
    smashes through the `40`-unit shallow-cycling degradation redline (`70` and `86`). -/
theorem bess_deep_discharge_metrics :
    deltaSocBp bess5MW10MWh (-4500) = -1210 ∧
    stepDegUnits bess5MW10MWh 4000 (-4500) = 70 ∧
    deltaSocBp bess5MW10MWh (-5000) = -1345 ∧
    stepDegUnits bess5MW10MWh 4000 (-5000) = 86 := by
  decide

/-- For any deep discharge `pKW ≤ -4,500 kW`, one 15-min step withdraws at least `1,210 bp` (`12.1%` SOC). -/
theorem bess_deep_discharge_soc_drop (pKW : Int) (hDeep : pKW ≤ -4500) :
    deltaSocBp bess5MW10MWh pKW ≤ -1210 := by
  unfold deltaSocBp bess5MW10MWh
  dsimp only
  have hNeg : ¬ (pKW ≥ 0) := by omega
  simp only [hNeg, ↓reduceIte]
  omega

/-- **Degradation Redline Breach Lemma**: Under a `≥ 40°C` Texas summer peak,
    ANY BESS discharge of `≥ 4,500 kW` (`pKW ≤ -4500`) provably violates the
    `stepDegMax = 40` shallow-cycling degradation redline (`stepDegUnits ≥ 70 > 40`). -/
theorem bess_deep_discharge_breaches_deg (tCC pKW : Int)
    (hHot : 4000 ≤ tCC) (hDeep : pKW ≤ -4500) :
    bess5MW10MWh.stepDegMax < stepDegUnits bess5MW10MWh tCC pKW := by
  have hDrop : deltaSocBp bess5MW10MWh pKW ≤ -1210 :=
    bess_deep_discharge_soc_drop pKW hDeep
  let dSoc : Int := (Int.natAbs (deltaSocBp bess5MW10MWh pKW) : Int)
  have hAbs : (1210 : Int) ≤ dSoc := by omega
  have hSq : (1210 : Int) * 1210 ≤ dSoc * dSoc :=
    Int.mul_le_mul hAbs hAbs (by omega) (by omega)
  have hArr : 190 ≤ arrheniusPct tCC := arrhenius_ge_190_of_hot tCC hHot
  have hMul25 : 25 * ((1210 : Int) * 1210) ≤ 25 * (dSoc * dSoc) :=
    Int.mul_le_mul_of_nonneg_left hSq (by omega)
  have hAssoc : 25 * dSoc * dSoc = 25 * (dSoc * dSoc) := Int.mul_assoc 25 dSoc dSoc
  have h25Ge : (36602500 : Int) ≤ 25 * dSoc * dSoc := by omega
  have hProd : (36602500 : Int) * 190 ≤ 25 * dSoc * dSoc * arrheniusPct tCC :=
    Int.mul_le_mul h25Ge hArr (by omega) (by omega)
  have hStepMax : bess5MW10MWh.stepDegMax = 40 := rfl
  rw [hStepMax]
  unfold stepDegUnits
  dsimp only [dSoc] at hProd ⊢
  omega

/-- **2-Hour 4CP Physical SOC Exhaustion Lemma**:
    From ANY safe starting state (`soc₀ ≤ 9000 bp`), sustaining a `≥ 4,500 kW`
    discharge across an 8-interval (2-hour) 4CP window withdraws `≥ 9,680 bp`,
    which strictly exceeds the entire usable `[15%, 90%]` window (`7,500 bp`)
    and inevitably breaches `socBp ≥ 1500`. -/
theorem bess_8step_deep_exhausts_soc (soc₀ : Int) (hInit : soc₀ ≤ 9000)
    (p : Fin 8 → Int) (hDeep : ∀ i, p i ≤ -4500) :
    soc₀ + (deltaSocBp bess5MW10MWh (p 0) + deltaSocBp bess5MW10MWh (p 1) +
            deltaSocBp bess5MW10MWh (p 2) + deltaSocBp bess5MW10MWh (p 3) +
            deltaSocBp bess5MW10MWh (p 4) + deltaSocBp bess5MW10MWh (p 5) +
            deltaSocBp bess5MW10MWh (p 6) + deltaSocBp bess5MW10MWh (p 7)) < 1500 := by
  have h0 := bess_deep_discharge_soc_drop (p 0) (hDeep 0)
  have h1 := bess_deep_discharge_soc_drop (p 1) (hDeep 1)
  have h2 := bess_deep_discharge_soc_drop (p 2) (hDeep 2)
  have h3 := bess_deep_discharge_soc_drop (p 3) (hDeep 3)
  have h4 := bess_deep_discharge_soc_drop (p 4) (hDeep 4)
  have h5 := bess_deep_discharge_soc_drop (p 5) (hDeep 5)
  have h6 := bess_deep_discharge_soc_drop (p 6) (hDeep 6)
  have h7 := bess_deep_discharge_soc_drop (p 7) (hDeep 7)
  omega

/-- Step safety helper for shallow discharge (`-1,500 kW` at `40°C`). -/
theorem bess_shallow_discharge_safe (s : BESSState)
    (hSocLo : 1904 ≤ s.socBp) (hSocHi : s.socBp ≤ 9000)
    (hDegLo : 0 ≤ s.cumDeg) (hDegHi : s.cumDeg + 8 ≤ 200000) :
    bessDyn.stateSafe (bessDyn.step ERCOT.summer4CPPeakEnv s ⟨-1500⟩) := by
  have hM := bess_shallow_discharge_metrics
  simp only [bessDyn, lithiumBESSDyn, ERCOT.summer4CPPeakEnv]
  rw [hM.1, hM.2]
  simp only [bess5MW10MWh]
  omega

/-- Step safety helper for shallow charge (`+2,000 kW` at `25°C`). -/
theorem bess_shallow_charge_safe (s : BESSState)
    (hSocLo : 1500 ≤ s.socBp) (hSocHi : s.socBp ≤ 8535)
    (hDegLo : 0 ≤ s.cumDeg) (hDegHi : s.cumDeg + 6 ≤ 200000) :
    bessDyn.stateSafe (bessDyn.step ERCOT.windNegativePriceEnv s ⟨2000⟩) := by
  have hM := bess_shallow_charge_metrics
  simp only [bessDyn, lithiumBESSDyn, ERCOT.windNegativePriceEnv]
  rw [hM.1, hM.2]
  simp only [bess5MW10MWh]
  omega

end LithiumBESS
end PhysRule
