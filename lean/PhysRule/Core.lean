/-!
# PhysRule.Core — Carrier-Agnostic Monoidal Kernel (`PhysDyn ⊗ EconRule`)

Pure Lean 4 categorical and dynamical abstraction for coupling arbitrary physical
carriers (`PhysDyn`) to arbitrary economic/regulatory rules (`EconRule`) through
a single Kirchhoff-conserving electrical/service port (`PhysPort`).

Design invariants:
- ZERO Mathlib, ZERO external dependencies, ZERO `sorry`, ZERO custom axioms.
- 100% carrier-agnostic and market-agnostic: no mention of GPUs, batteries,
  ERCOT, or tax statutes anywhere in this file.
- Exact signed integer arithmetic (`Int`/`Nat`) for machine-checked conservation
  and bound proofs with zero floating-point ambiguity.
-/

namespace PhysRule

universe u

/-- Universal monoidal composition typeclass (`⊗`) shared across ports,
    physical dynamical systems, and economic/regulatory rule modules. -/
class MonoidalTensor (α : Type u) where
  tensor : α → α → α

infixl:70 " ⊗ " => MonoidalTensor.tensor

/-! ## 1. Universal Kirchhoff-Conserving Physical-Economic Port (`PhysPort`) -/

/-- The carrier-agnostic observation exposed at the Point of Common Coupling (PCC).
    Sign convention: `netPowerKW > 0` draws power from the grid;
    `netPowerKW < 0` injects/discharges power toward the meter. -/
structure PhysPort where
  netPowerKW    : Int   -- Signed net power at the meter (kW)
  basePowerKW   : Int   -- Reference uncurtailed baseline demand (kW)
  storageCapKWh : Nat   -- Co-located standalone energy storage nameplate (kWh)
  serviceOk     : Prop  -- Carrier-specific mission/SLO delivery predicate

namespace PhysPort

/-- Monoidal identity port (zero power, zero storage, trivial service). -/
def unit : PhysPort :=
  { netPowerKW := 0, basePowerKW := 0, storageCapKWh := 0, serviceOk := True }

/-- Kirchhoff-conserving parallel composition of two carrier ports at the PCC. -/
def tensor (p₁ p₂ : PhysPort) : PhysPort :=
  { netPowerKW := p₁.netPowerKW + p₂.netPowerKW
    basePowerKW := p₁.basePowerKW + p₂.basePowerKW
    storageCapKWh := p₁.storageCapKWh + p₂.storageCapKWh
    serviceOk := p₁.serviceOk ∧ p₂.serviceOk }

instance : MonoidalTensor PhysPort := ⟨PhysPort.tensor⟩

/-- Baseline-relative downward curtailment delivered at the PCC (kW). -/
def curtailmentKW (p : PhysPort) : Int := p.basePowerKW - p.netPowerKW

/-- Curtailment is a monoid homomorphism from `(PhysPort, ⊗)` to `(Int, +)`. -/
theorem curtailmentKW_tensor (p₁ p₂ : PhysPort) :
    (p₁ ⊗ p₂).curtailmentKW = p₁.curtailmentKW + p₂.curtailmentKW := by
  simp only [MonoidalTensor.tensor, tensor, curtailmentKW]; omega

theorem tensor_assoc (p₁ p₂ p₃ : PhysPort) : (p₁ ⊗ p₂) ⊗ p₃ = p₁ ⊗ (p₂ ⊗ p₃) := by
  cases p₁; cases p₂; cases p₃
  simp only [MonoidalTensor.tensor, tensor, Int.add_assoc, Nat.add_assoc, and_assoc]

theorem unit_tensor (p : PhysPort) : unit ⊗ p = p := by
  cases p; simp only [MonoidalTensor.tensor, tensor, unit, Int.zero_add, Nat.zero_add, true_and]

theorem tensor_unit (p : PhysPort) : p ⊗ unit = p := by
  cases p; simp only [MonoidalTensor.tensor, tensor, unit, Int.add_zero, Nat.add_zero, and_true]

theorem tensor_comm (p₁ p₂ : PhysPort) : p₁ ⊗ p₂ = p₂ ⊗ p₁ := by
  cases p₁; cases p₂
  simp only [MonoidalTensor.tensor, tensor, Int.add_comm, Nat.add_comm, and_comm]

end PhysPort

/-! ## 2. Carrier-Agnostic Physical Dynamical System (`PhysDyn`) -/

/-- A discrete-time physical carrier driven by shared environment `E`.
    Carriers encapsulate internal ODE/conservation states, admissible controls,
    forward safety invariants, physical wear cost, and a Kirchhoff-conserving `observe` map. -/
structure PhysDyn (E : Type) where
  State     : Type
  Ctrl      : Type
  step      : E → State → Ctrl → State
  observe   : E → State → Ctrl → PhysPort
  stateSafe : State → Prop
  ctrlAdm   : E → State → Ctrl → Prop
  wearCost  : E → State → Ctrl → Int

namespace PhysDyn

/-- Trivial zero-load physical carrier (monoidal unit up to state/ctrl isomorphism). -/
def trivial (E : Type) : PhysDyn E :=
  { State := Unit, Ctrl := Unit, step := fun _ _ _ => (), observe := fun _ _ _ => PhysPort.unit
    stateSafe := fun _ => True, ctrlAdm := fun _ _ _ => True, wearCost := fun _ _ _ => 0 }

/-- Monoidal tensor product `A ⊗ B` of two independent physical carriers sharing
    environment `E` and coupled electrically at the Point of Common Coupling. -/
def tensor {E : Type} (A B : PhysDyn E) : PhysDyn E :=
  { State := A.State × B.State
    Ctrl := A.Ctrl × B.Ctrl
    step := fun e s u => (A.step e s.1 u.1, B.step e s.2 u.2)
    observe := fun e s u => (A.observe e s.1 u.1) ⊗ (B.observe e s.2 u.2)
    stateSafe := fun s => A.stateSafe s.1 ∧ B.stateSafe s.2
    ctrlAdm := fun e s u => A.ctrlAdm e s.1 u.1 ∧ B.ctrlAdm e s.2 u.2
    wearCost := fun e s u => A.wearCost e s.1 u.1 + B.wearCost e s.2 u.2 }

instance {E : Type} : MonoidalTensor (PhysDyn E) := ⟨PhysDyn.tensor⟩

/-- Net PCC power of a tensor composite equals the Kirchhoff sum of its carriers. -/
theorem tensor_netPower {E : Type} (A B : PhysDyn E) (e : E)
    (s : (A ⊗ B).State) (u : (A ⊗ B).Ctrl) :
    ((A ⊗ B).observe e s u).netPowerKW =
      (A.observe e s.1 u.1).netPowerKW + (B.observe e s.2 u.2).netPowerKW := rfl

/-- Curtailment of a tensor composite equals the sum of carrier curtailments. -/
theorem tensor_curtailment {E : Type} (A B : PhysDyn E) (e : E)
    (s : (A ⊗ B).State) (u : (A ⊗ B).Ctrl) :
    ((A ⊗ B).observe e s u).curtailmentKW =
      (A.observe e s.1 u.1).curtailmentKW + (B.observe e s.2 u.2).curtailmentKW :=
  PhysPort.curtailmentKW_tensor _ _

end PhysDyn

/-! ## 3. Carrier-Agnostic Economic & Regulatory Rules (`EconRule`) -/

/-- A tariff, market settlement, or statutory eligibility rule over environment `E`.
    Reads ONLY the universal `PhysPort` — completely blind to carrier internals. -/
structure EconRule (E : Type) where
  compliant  : E → PhysPort → Prop
  settlement : E → PhysPort → Int

namespace EconRule

/-- Vacuous economic rule (always compliant, zero settlement). -/
def unit (E : Type) : EconRule E :=
  { compliant := fun _ _ => True, settlement := fun _ _ => 0 }

/-- Monoidal composition of economic/statutory rules (conjunctive compliance, additive settlement). -/
def tensor {E : Type} (R₁ R₂ : EconRule E) : EconRule E :=
  { compliant := fun e p => R₁.compliant e p ∧ R₂.compliant e p
    settlement := fun e p => R₁.settlement e p + R₂.settlement e p }

instance {E : Type} : MonoidalTensor (EconRule E) := ⟨EconRule.tensor⟩

theorem tensor_assoc {E : Type} (R₁ R₂ R₃ : EconRule E) :
    (R₁ ⊗ R₂) ⊗ R₃ = R₁ ⊗ (R₂ ⊗ R₃) := by
  cases R₁; cases R₂; cases R₃
  simp only [MonoidalTensor.tensor, tensor]
  congr 1
  · funext e p; exact propext and_assoc
  · funext e p; exact Int.add_assoc _ _ _

end EconRule

/-! ## 4. Coupled Physical-Economic System & Trajectory Semantics -/

/-- A physical carrier coupled to an economic/regulatory rule over shared environment `E`. -/
structure CoupledSystem (E : Type) where
  phys : PhysDyn E
  econ : EconRule E

namespace CoupledSystem

variable {E : Type}

/-- One-step physical-economic certification predicate:
    safe initial state, admissible control, forward safety preservation,
    carrier service/SLO delivery, and economic/statutory compliance. -/
structure StepFeasible (sys : CoupledSystem E) (e : E)
    (s : sys.phys.State) (u : sys.phys.Ctrl) : Prop where
  safe_curr    : sys.phys.stateSafe s
  adm          : sys.phys.ctrlAdm e s u
  safe_next    : sys.phys.stateSafe (sys.phys.step e s u)
  service_ok   : (sys.phys.observe e s u).serviceOk
  econ_ok      : sys.econ.compliant e (sys.phys.observe e s u)

/-- Exact signed total cost of one step (internal wear + economic settlement). -/
def totalCost (sys : CoupledSystem E) (e : E)
    (s : sys.phys.State) (u : sys.phys.Ctrl) : Int :=
  sys.phys.wearCost e s u + sys.econ.settlement e (sys.phys.observe e s u)

/-- Closed-loop state transition along a finite environment trace under policy `pol`. -/
def runState (sys : CoupledSystem E) (pol : E → sys.phys.State → sys.phys.Ctrl) :
    List E → sys.phys.State → sys.phys.State
  | [], s => s
  | e :: es, s => runState sys pol es (sys.phys.step e s (pol e s))

/-- Exact cumulative cost along a finite environment trace under policy `pol`. -/
def trajectoryCost (sys : CoupledSystem E) (pol : E → sys.phys.State → sys.phys.Ctrl) :
    List E → sys.phys.State → Int
  | [], _ => 0
  | e :: es, s =>
      sys.totalCost e s (pol e s) + trajectoryCost sys pol es (sys.phys.step e s (pol e s))

/-- Inductive multi-step feasibility along a finite environment trace. -/
def TrajectoryFeasible (sys : CoupledSystem E) (pol : E → sys.phys.State → sys.phys.Ctrl) :
    List E → sys.phys.State → Prop
  | [], s => sys.phys.stateSafe s
  | e :: es, s =>
      sys.StepFeasible e s (pol e s) ∧
      TrajectoryFeasible sys pol es (sys.phys.step e s (pol e s))

/-- Forward invariant preservation: any feasible trajectory ends in a safe state. -/
theorem trajectory_preserves_safety (sys : CoupledSystem E)
    (pol : E → sys.phys.State → sys.phys.Ctrl) :
    ∀ (trace : List E) (s : sys.phys.State),
      sys.TrajectoryFeasible pol trace s →
      sys.phys.stateSafe (sys.runState pol trace s)
  | [], _, h => h
  | _ :: es, _, ⟨_, hrest⟩ => trajectory_preserves_safety sys pol es _ hrest

end CoupledSystem

/-! ## 5. Cross-Universe Morphisms & Trajectory Lifting -/

/-- A structure-preserving morphism between coupled physical-economic systems
    that commutes with discrete dynamics, preserves feasibility, and never
    increases total step cost. -/
structure CrossUniverseMor {E : Type} (src dst : CoupledSystem E) where
  mapState : src.phys.State → dst.phys.State
  mapCtrl  : E → src.phys.State → src.phys.Ctrl → dst.phys.Ctrl
  step_comm : ∀ e s u,
    mapState (src.phys.step e s u) = dst.phys.step e (mapState s) (mapCtrl e s u)
  preserves_safe : ∀ s,
    src.phys.stateSafe s → dst.phys.stateSafe (mapState s)
  preserves_feasible : ∀ e s u,
    src.StepFeasible e s u → dst.StepFeasible e (mapState s) (mapCtrl e s u)
  cost_dominates : ∀ e s u,
    src.StepFeasible e s u →
    dst.totalCost e (mapState s) (mapCtrl e s u) ≤ src.totalCost e s u

namespace CrossUniverseMor

variable {E : Type}

/-- Identity cross-universe morphism. -/
def id (sys : CoupledSystem E) : CrossUniverseMor sys sys where
  mapState := fun s => s
  mapCtrl := fun _ _ u => u
  step_comm := fun _ _ _ => rfl
  preserves_safe := fun _ h => h
  preserves_feasible := fun _ _ _ h => h
  cost_dominates := fun _ _ _ _ => Int.le_refl _

/-- Categorical composition of cross-universe morphisms. -/
def comp {S₁ S₂ S₃ : CoupledSystem E}
    (g : CrossUniverseMor S₂ S₃) (f : CrossUniverseMor S₁ S₂) :
    CrossUniverseMor S₁ S₃ where
  mapState := fun s => g.mapState (f.mapState s)
  mapCtrl := fun e s u => g.mapCtrl e (f.mapState s) (f.mapCtrl e s u)
  step_comm := fun e s u => by rw [f.step_comm, g.step_comm]
  preserves_safe := fun s hs => g.preserves_safe _ (f.preserves_safe s hs)
  preserves_feasible := fun e s u h => g.preserves_feasible _ _ _ (f.preserves_feasible e s u h)
  cost_dominates := fun e s u h =>
    Int.le_trans
      (g.cost_dominates e (f.mapState s) (f.mapCtrl e s u) (f.preserves_feasible e s u h))
      (f.cost_dominates e s u h)

/-- Any cross-universe morphism lifts feasible multi-step trajectories while
    preserving cumulative cost dominance. -/
theorem lift_trajectory {src dst : CoupledSystem E}
    (φ : CrossUniverseMor src dst)
    (polSrc : E → src.phys.State → src.phys.Ctrl)
    (polDst : E → dst.phys.State → dst.phys.Ctrl)
    (hpol : ∀ e s, polDst e (φ.mapState s) = φ.mapCtrl e s (polSrc e s)) :
    ∀ (trace : List E) (s : src.phys.State),
      src.TrajectoryFeasible polSrc trace s →
      dst.TrajectoryFeasible polDst trace (φ.mapState s) ∧
      dst.trajectoryCost polDst trace (φ.mapState s) ≤ src.trajectoryCost polSrc trace s
  | [], s, hs => ⟨φ.preserves_safe s hs, Int.le_refl 0⟩
  | e :: es, s, ⟨hstep, hrest⟩ => by
      have hfeas : dst.StepFeasible e (φ.mapState s) (polDst e (φ.mapState s)) := by
        rw [hpol e s]; exact φ.preserves_feasible e s (polSrc e s) hstep
      have hcost : dst.totalCost e (φ.mapState s) (polDst e (φ.mapState s)) ≤
                   src.totalCost e s (polSrc e s) := by
        rw [hpol e s]; exact φ.cost_dominates e s (polSrc e s) hstep
      have hnext : dst.phys.step e (φ.mapState s) (polDst e (φ.mapState s)) =
                   φ.mapState (src.phys.step e s (polSrc e s)) := by
        rw [hpol e s, φ.step_comm]
      have ⟨hrestF, hrestC⟩ := lift_trajectory φ polSrc polDst hpol es _ hrest
      refine ⟨⟨hfeas, ?_⟩, ?_⟩
      · rw [hnext]; exact hrestF
      · simp only [CoupledSystem.trajectoryCost]
        rw [hnext]
        exact Int.add_le_add hcost hrestC

end CrossUniverseMor

/-! ## 6. Abstract Monoidal Tensor Deadlock-Resolution Theorems -/

/-- Exact decomposition of `StepFeasible` for a composite carrier `A ⊗ B`
    coupled to any economic rule `R`. -/
theorem tensor_step_feasible_of_components {E : Type}
    (A B : PhysDyn E) (R : EconRule E)
    (e : E) (sA : A.State) (sB : B.State) (uA : A.Ctrl) (uB : B.Ctrl)
    (hSafeA : A.stateSafe sA) (hSafeB : B.stateSafe sB)
    (hAdmA : A.ctrlAdm e sA uA) (hAdmB : B.ctrlAdm e sB uB)
    (hNextA : A.stateSafe (A.step e sA uA)) (hNextB : B.stateSafe (B.step e sB uB))
    (hSvcA : (A.observe e sA uA).serviceOk) (hSvcB : (B.observe e sB uB).serviceOk)
    (hEcon : R.compliant e ((A.observe e sA uA) ⊗ (B.observe e sB uB))) :
    (CoupledSystem.mk (A ⊗ B) R).StepFeasible e (sA, sB) (uA, uB) :=
  ⟨⟨hSafeA, hSafeB⟩, ⟨hAdmA, hAdmB⟩, ⟨hNextA, hNextB⟩, ⟨hSvcA, hSvcB⟩, hEcon⟩

/-- **Abstract Tensor Deadlock-Resolution Theorem**:
    Suppose an economic rule `R` imposes a hard PCC demand ceiling `netPowerKW ≤ cap`,
    and Carrier `A` alone has an irreducible service floor `P_A > cap` whenever `A`
    preserves safety and service (causing a single-carrier deadlock).
    If Carrier `B` supplies a physically safe negative injection `P_B` such that
    `P_A + P_B ≤ cap` and the composite port satisfies `R`, then:
    1. Carrier `A` alone has NO feasible control under `R`, AND
    2. The monoidal tensor system `(A ⊗ B, R)` HAS a certified feasible control
       whose composite PCC draw strictly respects `cap`. -/
theorem tensor_breaks_cap_deadlock {E : Type}
    (A B : PhysDyn E) (R : EconRule E) (e : E) (cap : Int)
    (hCapReq : ∀ p, R.compliant e p → p.netPowerKW ≤ cap)
    (sA : A.State)
    (hDeadlockA : ∀ uA, A.ctrlAdm e sA uA → (A.observe e sA uA).serviceOk →
      cap < (A.observe e sA uA).netPowerKW)
    (sB : B.State) (uA : A.Ctrl) (uB : B.Ctrl)
    (hSafeA : A.stateSafe sA) (hSafeB : B.stateSafe sB)
    (hAdmA : A.ctrlAdm e sA uA) (hAdmB : B.ctrlAdm e sB uB)
    (hNextA : A.stateSafe (A.step e sA uA)) (hNextB : B.stateSafe (B.step e sB uB))
    (hSvcA : (A.observe e sA uA).serviceOk) (hSvcB : (B.observe e sB uB).serviceOk)
    (hEconAB : R.compliant e ((A.observe e sA uA) ⊗ (B.observe e sB uB))) :
    (∀ u, ¬ (CoupledSystem.mk A R).StepFeasible e sA u) ∧
    (CoupledSystem.mk (A ⊗ B) R).StepFeasible e (sA, sB) (uA, uB) ∧
    ((A ⊗ B).observe e (sA, sB) (uA, uB)).netPowerKW ≤ cap := by
  refine ⟨?_, ?_, ?_⟩
  · intro u hF
    have hGt := hDeadlockA u hF.adm hF.service_ok
    have hLe := hCapReq _ hF.econ_ok
    dsimp only at hLe
    omega
  · exact tensor_step_feasible_of_components A B R e sA sB uA uB
      hSafeA hSafeB hAdmA hAdmB hNextA hNextB hSvcA hSvcB hEconAB
  · exact hCapReq _ hEconAB

end PhysRule
