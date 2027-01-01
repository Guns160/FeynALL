# Five-Layer Multi-Loop Verification Checklist

| Layer | Mandatory Gate | Diagnostic Signature on Failure |
|---|---|---|
| **L1: Model** | `CheckHermiticity[L] == 0`; tree-level limit matches known analytic normalization | Offending non-Hermitian vertex term or wrong color index slot |
| **L2: Diagrams & Algebra** | Expected diagram count & symmetry factors; fermion-loop $(-1)$ signs; zero-Gram-det clean; $R_\xi$ cancellation for gauge-invariant sums | Residual $\xi$-dependence isolates missing diagrams or wrong symmetry factor |
| **L3: IBP Reduction** | $N = L(L+1)/2 + LE$ full-rank basis; `unreduced_integrals == []`; Apple Silicon Kira verified; LHS vs RHS numerical spot-check | Unreduced integrals → bump $(r,s)$; wrong rational numbers on macOS `arm64` → unpatched Kira 3.1 |
| **L4: Analytic vs Numeric** | Order-by-order agreement to ≥ 15–30 digits across **≥ 2 kinematic points** (Euclidean + physical Minkowskian); dimensional scaling $M(\lambda s) = \lambda^{\text{dim}} M(s)$ | Exact `-1` ratio → missing `(-1)^Total[a]`; $\gamma_E$ drift → missing $e^{L\gamma_E\epsilon}$; edge-order jump → missing AMFlow headroom `+2`; Im-part flip → `"FT"` used in physical region |
| **L4b: AMFlow-only masters (optional)** | pySecDec auxiliary check (`compare_pysecdec_aux`) agrees within 5σ of its own error estimate; never counts as digit verification | `inconsistent` → AMFlow prescription/region/normalization error or wrong `kin_point`; `inconclusive` → raise pySecDec precision or treat as unchecked |
| **L5: Physics & Provenance** | UV/IR pole cancellation or known anomalous dimension match; transcendental weight bound ($\epsilon^{-2}$ rational, $\epsilon^0 \le w_2$, $\epsilon^1 \le w_3$); SHA-256 input provenance | Re-run 1-loop tadpole calibration probe $I(1) = +m^2(m^2)^{-\epsilon}(1/\epsilon + 1)$ to isolate convention bug in <5s |

## Verification Tiers & Precision Deepening

After upgrading from 0.7.x, regenerate the comparison with `compare_numeric`. The binding now covers order diagnostics and decisions. Rerun physics checks if their script, project specification or expression inputs change. For `amflow_cpp`, keep the native `eps_absolute_uncertainty` values alongside the coefficients and distinguish the requested precision from the available precision.

`export_report` emits a mutually exclusive `verification_tier` alongside `verification_status`:

- `DUAL_BACKEND_VERIFIED`: `verification_status == "PASS"` — analytic vs numeric passed with fresh provenance, valid assembly (if present), and no failed/stale auxiliary or physics-invariant gates.
- `BLOCKED_DISAGREEMENT`: Explicit failure in analytic vs numeric comparison, `pySecDec` `inconsistent`, or `physics_invariants` `failed` — blocks `PASS`.
- `STALE_OR_INCOMPLETE`: Stale input digests, stale auxiliary/invariants report, or incomplete assembly — re-run checks before `PASS`.
- `AMFLOW_AUX_CONSISTENT`: AMFlow agrees with auxiliary `pySecDec` (`consistent`) without dual-backend pass; `verification_status` stays `PENDING/CHECK` (never upgraded to `PASS`).
- `SINGLE_BACKEND_UNVERIFIED`: Only one backend ran (or no comparison yet) with no cross-check pass.

**Two-precision deepening (`check_precision_deepening` / `check_candidate_precision_deepening`)**: For PSLQ/fitted candidates or AMFlow-only series, test agreement at two well-separated precisions (e.g., 20 vs 40 digits). True identities gain digits across the step (or reach full `high_dps`); stalled fits fail with `stalled=True`.
