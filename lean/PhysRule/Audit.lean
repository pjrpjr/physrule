import PhysRule.Core
import PhysRule.ERCOT
import PhysRule.SiliconGPU
import PhysRule.LithiumBESS
import PhysRule.TensorTheorem

/-!
# PhysRule.Audit — Kernel Axiom Audit for Every Major Theorem

Emits `#print axioms` for every major theorem across `Core`, `ERCOT`, `SiliconGPU`,
`LithiumBESS`, and `TensorTheorem`.
Verification gate: ZERO `sorryAx`, ZERO custom axioms — every theorem must depend
strictly on a subset of `{propext, Classical.choice, Quot.sound}`.
-/

#print axioms PhysRule.PhysPort.curtailmentKW_tensor
#print axioms PhysRule.PhysPort.tensor_assoc
#print axioms PhysRule.CoupledSystem.trajectory_preserves_safety
#print axioms PhysRule.CrossUniverseMor.lift_trajectory
#print axioms PhysRule.tensor_breaks_cap_deadlock
#print axioms PhysRule.ERCOT.spot_negative_price_harvest
#print axioms PhysRule.SiliconGPU.dvfs_power_mono
#print axioms PhysRule.SiliconGPU.h100_slo_power_floor
#print axioms PhysRule.SiliconGPU.h100_thermal_step_safe
#print axioms PhysRule.LithiumBESS.bess_deep_discharge_breaches_deg
#print axioms PhysRule.LithiumBESS.bess_8step_deep_exhausts_soc
#print axioms PhysRule.TensorTheorem.theorem1_gpu_only_deadlock_dichotomy
#print axioms PhysRule.TensorTheorem.theorem1_gpu_only_infeasible
#print axioms PhysRule.TensorTheorem.theorem2_bess_only_deadlock_dichotomy
#print axioms PhysRule.TensorTheorem.theorem2_bess_only_infeasible
#print axioms PhysRule.TensorTheorem.theorem2c_bess_only_2hr_soc_exhaustion
#print axioms PhysRule.TensorTheorem.theorem3a_tensor_4cp_resolution
#print axioms PhysRule.TensorTheorem.theorem3b_tensor_negative_price_harvest
#print axioms PhysRule.TensorTheorem.theorem3c_tensor_8step_4cp_trajectory
#print axioms PhysRule.TensorTheorem.theorem3d_lifted_gpu_trajectory
#print axioms PhysRule.TensorTheorem.theorem4a_strict_cost_collapse
#print axioms PhysRule.TensorTheorem.theorem4b_parametric_4cp_dominance
