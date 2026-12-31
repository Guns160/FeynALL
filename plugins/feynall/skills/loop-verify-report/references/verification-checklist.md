# Five-Layer Multi-Loop Verification Checklist

| Layer | Mandatory Gate | Diagnostic Signature on Failure |
|---|---|---|
| **L1: Model** | `CheckHermiticity[L] == 0`; tree-level limit matches known analytic normalization | Offending non-Hermitian vertex term or wrong color index slot |
| **L2: Diagrams & Algebra** | Expected diagram count & symmetry factors; fermion-loop $(-1)$ signs; zero-Gram-det clean; $R_\xi$ cancellation for gauge-invariant sums | Residual $\xi$-dependence isolates missing diagrams or wrong symmetry factor |
| **L3: IBP Reduction** | $N = L(L+1)/2 + LE$ full-rank basis; `unreduced_integrals == []`; Apple Silicon Kira verified; LHS vs RHS numerical spot-check | Unreduced integrals → bump $(r,s)$; wrong rational numbers on macOS `arm64` → unpatched Kira 3.1 |
| **L4: Analytic vs Numeric** | Order-by-order agreement to ≥ 15–30 digits across **≥ 2 kinematic points** (Euclidean + physical Minkowskian); dimensional scaling $M(\lambda s) = \lambda^{\text{dim}} M(s)$ | Exact `-1` ratio → missing `(-1)^Total[a]`; $\gamma_E$ drift → missing $e^{L\gamma_E\epsilon}$; edge-order jump → missing AMFlow headroom `+2`; Im-part flip → `"FT"` used in physical region |
| **L4b: AMFlow-only masters (optional)** | pySecDec auxiliary check (`compare_pysecdec_aux`) agrees within 5σ of its own error estimate; never counts as digit verification | `inconsistent` → AMFlow prescription/region/normalization error or wrong `kin_point`; `inconclusive` → raise pySecDec precision or treat as unchecked |
| **L5: Physics & Provenance** | UV/IR pole cancellation or known anomalous dimension match; transcendental weight bound ($\epsilon^{-2}$ rational, $\epsilon^0 \le w_2$, $\epsilon^1 \le w_3$); SHA-256 input provenance | Re-run 1-loop tadpole calibration probe $I(1) = +m^2(m^2)^{-\epsilon}(1/\epsilon + 1)$ to isolate convention bug in <5s |
