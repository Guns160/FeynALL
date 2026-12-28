# Physical-Region Contours, Prescriptions & Linear Propagators in AMFlow

## `"RecursionMode" -> "AMF"` vs `"FT"`
- **`"AMF"` (Auxiliary Mass Flow)**: Flows a uniform auxiliary mass $\eta$ from $\infty \to i0^-$ along the causal contour, preserving physical Feynman $+i0$ branch cuts rigorously across thresholds, on-shell legs ($p^2 = m^2 > 0$), and linear/eikonal propagators. **Default and mandatory for physical regions and linear propagators.**
- **`"FT"` (Feynman's Trick, AMFlow 2.0)**: Faster on deep multi-scale **strictly Euclidean** points (all $s_{ij} < 0$, all $p_i^2 \le 0$, quadratic propagators only), because random contour deformations are safe only away from physical branch cuts. Never enable `"FT"` when any invariant is positive/timelike!

## Linear / Eikonal Propagators (`arXiv:2201.11636`)
- AMFlow supports linear propagators (`k1*n`, `v*k - w`) directly in `AMFlowInfo["Propagator"]` via auxiliary quadratic deformation.
- Always check the sign of the causal $+i0$ prescription on linear propagators (`k*n + i0` vs `-k*n + i0`!): negating a linear denominator flips both its overall sign $(-1)^{\nu}$ and its causal imaginary part.
- `AMFlowInfo["Prescription"]` sets the causal sign per loop momentum (`+1` for $+i0$, `-1` for $-i0$, `0` for no deformation). Propagators mixing a `+1` loop and a `-1` loop fail closed.

## Precision Stability Checks
- If two orders disagree with SubTropica in the last few digits or near a pseudo-threshold, verify stability by increasing `PrecisionGoal` by `+10` digits (or nudging `WorkingPre`/`XOrder`) and checking that the first $N$ digits stay invariant.
- Always test at least **two** rational kinematic points:
  1. One Euclidean point (verifies real part, rational prefactors, and signs).
  2. One physical Minkowskian point above threshold (verifies imaginary part, $\ln(-s - i0) = \ln|s| - i\pi$, and causal $+i0$ prescriptions).
