import PhysRule.Core

/-!
# PhysRule.ERCOT — Composable ERCOT & IRA §48E Economic/Regulatory Rules

Instantiates `EconRule ERCOTEnv` onto `PhysRule.Core`'s carrier-agnostic monoidal
interface (`PhysPort`), demonstrating that independent tariff, demand-cliff,
demand-response, and federal statutory tax-credit rules compose via the exact
same monoidal tensor (`⊗`).

Units & sign conventions (15-min interval, `Δt = 0.25 h`):
- Power: `kW` (signed at PCC: `+` grid import, `-` grid export/discharge)
- Energy price (`sppCentsPerMWh`): integer cents/MWh (explicitly supports `< 0`)
- Currency (`settlement`): integer cents (`$0.01`); `< 0` denotes net revenue/rebate
- 4CP transmission tariff: `cents/kW` per 4CP 15-min peak
  (`$68.54/kW-yr ÷ 4 ≈ 1714 ¢/kW`, PUCT Docket Nos. 56050/57491 statewide postage stamp)
- IRA 26 U.S.C. §48E standalone storage ITC (NREL ATB 2024 2-hr BESS 2025 Moderate OCC
  `$465.61/kWh` gross -> `$139.68/kWh` 30% ITC, 15-yr CRF `0.09104` -> `1272 ¢/kWh-yr`
  credit amortized across `35,136` 15-min intervals in leap year 2024 -> `362 ¢/step` for 10 MWh).
-/

namespace PhysRule

/-- Shared 15-minute ERCOT grid, ambient weather, and statutory environment. -/
structure ERCOTEnv where
  sppCentsPerMWh       : Int   -- 15-min Settlement Point Price (cents/MWh; `< 0` allowed)
  ambientTempCC        : Int   -- Facility ambient/coolant temperature (centi-°C)
  is4CP                : Bool  -- True during an ERCOT Summer 4CP coincident-peak window
  peakCapKW            : Int   -- Hard 4CP transmission demand ceiling at PCC (kW)
  fourCPRateCentsPerKW : Int   -- 4CP demand charge per peak interval (cents/kW)
  isCLREvent           : Bool  -- True during ERCOT CLR/RRS demand-response event
  clrMinCurtailKW      : Int   -- Minimum baseline-relative curtailment for CLR credit (kW)
  clrPriceCentsPerMWh  : Int   -- CLR/RRS payment rate (cents/MWh; 0 when conservative/off)
  pwaCompliant         : Bool  -- Prevailing Wage & Apprenticeship flag for §48E 30% ITC
  require48E           : Bool  -- Whether §48E standalone storage eligibility is mandated

namespace ERCOT

/-- Canonical Texas summer 4CP peak scarcity interval:
    `$500/MWh` SPP, `40.00°C` heatwave ambient, `3,500 kW` 4CP cap,
    `$17.14/kW` per-peak 4CP charge (`$68.54/kW-yr ÷ 4`, PUCT Dockets 56050/57491),
    conservative `CLR = $0`. -/
def summer4CPPeakEnv : ERCOTEnv :=
  { sppCentsPerMWh := 50000
    ambientTempCC := 4000
    is4CP := true
    peakCapKW := 3500
    fourCPRateCentsPerKW := 1714
    isCLREvent := true
    clrMinCurtailKW := 5000
    clrPriceCentsPerMWh := 0
    pwaCompliant := true
    require48E := true }

/-- Same 4CP peak interval without mandating §48E (for fair single-carrier GPU evaluation). -/
def summer4CPGridOnlyEnv : ERCOTEnv :=
  { summer4CPPeakEnv with require48E := false }

/-- Canonical ERCOT West Texas wind-curtailment negative-price interval:
    `-$25/MWh` SPP (`< 0`), `25.00°C` mild night ambient, non-4CP. -/
def windNegativePriceEnv : ERCOTEnv :=
  { sppCentsPerMWh := -2500
    ambientTempCC := 2500
    is4CP := false
    peakCapKW := 15000
    fourCPRateCentsPerKW := 1714
    isCLREvent := false
    clrMinCurtailKW := 0
    clrPriceCentsPerMWh := 0
    pwaCompliant := true
    require48E := true }

/-- 1. ERCOT 15-minute Real-Time Spot Energy settlement (`kW × ¢/MWh ÷ 4000 = ¢`).
    Explicitly preserves negative-price payments when `sppCentsPerMWh < 0`. -/
def spotRule : EconRule ERCOTEnv where
  compliant := fun _ _ => True
  settlement := fun e p => (p.netPowerKW * e.sppCentsPerMWh) / 4000

/-- Negative ERCOT prices strictly yield cash inflow (`settlement < 0`) for positive load. -/
theorem spot_negative_price_harvest (e : ERCOTEnv) (p : PhysPort)
    (hNeg : e.sppCentsPerMWh < 0) (hLoad : p.netPowerKW > 0) :
    spotRule.settlement e p < 0 := by
  simp only [spotRule]
  have hProd : p.netPowerKW * e.sppCentsPerMWh < 0 :=
    Int.mul_neg_of_pos_of_neg hLoad hNeg
  omega

/-- 2. ERCOT Summer 4CP Coincident-Peak Transmission Demand Cliff & Charge. -/
def fourCPRule : EconRule ERCOTEnv where
  compliant := fun e p => e.is4CP = true → p.netPowerKW ≤ e.peakCapKW
  settlement := fun e p =>
    if e.is4CP then
      if p.netPowerKW > 0 then p.netPowerKW * e.fourCPRateCentsPerKW else 0
    else 0

/-- 3. ERCOT Controllable Load Resource (CLR) / RRS Demand-Response Rebate. -/
def clrRule : EconRule ERCOTEnv where
  compliant := fun e p => e.isCLREvent = true → p.curtailmentKW ≥ e.clrMinCurtailKW
  settlement := fun e p =>
    if e.isCLREvent = true ∧ p.curtailmentKW ≥ e.clrMinCurtailKW then
      -((p.curtailmentKW * e.clrPriceCentsPerMWh) / 4000)
    else 0

/-- US IRA 26 U.S.C. §48E(c)(2) standalone energy storage statutory eligibility:
    nameplate capacity `≥ 5 kWh` and prevailing-wage/apprenticeship compliance
    for the full 30% Investment Tax Credit (grid charging explicitly permitted). -/
def ira48EEligible (e : ERCOTEnv) (p : PhysPort) : Prop :=
  p.storageCapKWh ≥ 5 ∧ e.pwaCompliant = true

/-- 4. US IRA 26 U.S.C. §48E Standalone Storage 30% ITC Amortized Credit Rule.
    NREL ATB 2024 2-hr BESS OCC `$465.61/kWh` × 30% ITC × 15-yr CRF `0.09104`
    `= 1,272 ¢/kWh-yr` amortized over `35,136` 15-min intervals (2024). -/
def ira48ERule : EconRule ERCOTEnv where
  compliant := fun e p => e.require48E = true → ira48EEligible e p
  settlement := fun e p =>
    if p.storageCapKWh ≥ 5 ∧ e.pwaCompliant = true then
      -(((p.storageCapKWh : Int) * 1272) / 35136)
    else 0

/-- Composed ERCOT grid rule (Spot ⊗ 4CP ⊗ CLR) without storage tax mandate. -/
def gridRule : EconRule ERCOTEnv :=
  spotRule ⊗ fourCPRule ⊗ clrRule

/-- Full composed market + statutory rule (Spot ⊗ 4CP ⊗ CLR ⊗ IRA §48E). -/
def fullMarketRule : EconRule ERCOTEnv :=
  spotRule ⊗ fourCPRule ⊗ clrRule ⊗ ira48ERule

/-- Compliance with `fullMarketRule` during a 4CP interval entails `netPowerKW ≤ peakCapKW`. -/
theorem fullMarketRule_implies_4cp_cap (e : ERCOTEnv) (p : PhysPort)
    (h4cp : e.is4CP = true) (hComp : fullMarketRule.compliant e p) :
    p.netPowerKW ≤ e.peakCapKW :=
  hComp.1.1.2 h4cp

/-- Compliance with `gridRule` during a 4CP interval entails `netPowerKW ≤ peakCapKW`. -/
theorem gridRule_implies_4cp_cap (e : ERCOTEnv) (p : PhysPort)
    (h4cp : e.is4CP = true) (hComp : gridRule.compliant e p) :
    p.netPowerKW ≤ e.peakCapKW :=
  hComp.1.2 h4cp

end ERCOT
end PhysRule
