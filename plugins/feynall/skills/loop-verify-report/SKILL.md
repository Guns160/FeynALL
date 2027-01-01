---
name: loop-verify-report
description: Cross-check analytic SubTropica master integrals against high-precision numeric AMFlow results order by order in epsilon, run the 5-layer physics verification checklist (conventions, gauge invariance, UV/IR poles, transcendental weight, kinematic scaling), and export publication-ready LaTeX, Markdown, standalone Mathematica (.wl), and optional .nb notebooks. Use when verifying loop results, diagnosing analytic-vs-numeric mismatches, or exporting final reports.
---

# Stage 6: Five-Layer Verification & Publication Report Export

Verify every assembled amplitude and master integral to target precision, diagnose any convention mismatch deterministically, and compile clean publication deliverables.

## Workflow
1. **Run Order-by-Order Numerical Verification**:
   - Call `compare_numeric(analytic_path="05_analytic/master_integrals_analytic.json", numeric_path="05_numeric/master_integrals_numeric.json", kin_point={...}, target_digits=25, measure_ratio=...)`.
   - Inspect per-order `abs_err`, `rel_err`, and `matching_digits` for both real and imaginary parts across all requested $\epsilon$ orders.
   - Masters with **no** analytic result (AMFlow-only: `nolr` / `elliptic` / `physicalpoint` / `subtropica_failed`) cannot be verified by `compare_numeric`. If the optional pySecDec check was run, call `compare_pysecdec_aux(workspace_dir=...)`: `consistent` is supporting evidence only, `inconclusive` proves nothing, `inconsistent` blocks PASS (see the `amflow-numeric` skill, pySecDec auxiliary-check reference).
2. **Execute the 5-Layer Verification Audit** (consult `references/verification-checklist.md`):
   - **L1 Model**: `hermiticity_checked == true` and tree-level normalization verified.
   - **L2 Algebra**: Diagram count, fermion-loop signs, zero-Gram-det hygiene, and optional $R_\xi$ gauge-parameter $\xi$ independence across gauge-invariant diagram sums.
   - **L3 IBP**: `reduction_complete == true`, Apple Silicon Kira verified (if on macOS `arm64`), optional direct AMFlow spot-check of 1–2 unreduced LHS integrals.
   - **L4 Analytic vs Numeric**: ≥ 15–30 matching digits at ≥ 2 kinematic points (Euclidean + physical Minkowskian when multi-scale), plus mass-dimension scaling check $M(\lambda s) = \lambda^{\text{dim}} M(s)$.
   - **L5 Physics & Conventions**: Check UV/IR pole structure, uniform/bounded transcendental weight (e.g., $\epsilon^{-2}$ rational, $\epsilon^0$ up to $\pi^2$, $\epsilon^1$ up to $\zeta_3$), and audit `conventions` provenance.
   - **L5b Single-Source Laurent Consistency**: When a calculation splits poles and finite parts across subtracted pieces (e.g., phase-space, real-virtual, or sector decompositions), generate **all** Laurent orders ($\epsilon^{-2L}\dots\epsilon^K$) from **one unified master script** and spot-check the assembled Laurent series against direct unsubtracted numerical evaluation at 2–3 small finite $\epsilon$ values (e.g., $\epsilon = -0.15, -0.05$) — never stitch different $\epsilon$ orders from separate script revisions.
3. **If Analytic vs Numeric Disagrees (Fast Root-Cause Triage)**:
   - Exact opposite sign (`analytic == -numeric`): check SubTropica v1.2.x vs v2.0.0+ sign handling (`external_sign_multiplier` vs `subtropica_builtin_propagator_sign`: v2.0.0+ `STSymanzik` already includes `stPropagatorSignPhase`, so an extra `(-1)^Total[a]` double-negates odd-`Total[a]` integrals) or QFT $i^L$ factor ($i^2 = -1$ at 2 loops).
   - Leading pole matches, subleading poles drift by $\gamma_E$ / $\pi^2/12$: missing $e^{L\gamma_E\epsilon}$ conversion between bare AMFlow and canonical $\overline{\text{MS}}$!
   - Only highest $\epsilon^K$ order disagrees: AMFlow edge-order truncation error — re-run with `amflow_epsorder = K + 2*L + 2`.
   - Imaginary part flipped in physical region: AMFlow ran `"FT"` instead of `"AMF"`, or linear propagator $+i0$ sign was inverted.
   - Still unsure? Run the 5s 1-loop tadpole calibration probe $I(1) = +m^2 (m^2)^{-\epsilon}(1/\epsilon + 1)$ through both SubTropica and AMFlow via `env_doctor(mode="verify")` or `wolfram_eval_quick`, or delegate to the `convention-auditor` subagent (when available).
4. **Export Publication Deliverables**:
   - Consult `references/latex-formatting.md` for clean notation (explicitly state metric, $d = 4 - 2\epsilon$, loop measure, and stripped prefactors).
   - Call `export_report(workspace_dir=..., formats=["latex", "markdown", "mathematica_bundle"], include_diagrams=true)` to generate `06_report/result.tex`, `06_report/result.md`, `06_report/verification_report.json`, and standalone `reproduce_in_mathematica.wl`.

## Layer 6 (Optional): Physical Invariant Checks
For gauge theories and tensor amplitudes, run `physics_invariants.wl.j2` to emit provenance-tracked `06_report/physics_invariants.json`:
- **Ward longitudinal contraction (`ward`)**: contracts the tensor amplitude with $q_\mu$ (`FVD[momentum, index]` via FeynCalc or algebraic contraction), applies optional `momentum_replacements`, `kinematics_wl`, and `transverse_drops`, and checks order-by-order vanishing in $\epsilon$. In algebraic mode, write `q[mu]` for a vector component, `q^2` for its norm squared and `sp[p,q]` for the independent mixed scalar product. The shorthand `2*p*q -> s` is accepted in `kinematics_wl`.
- **Symbolic $R_\xi$ cancellation (`gauge_xi`)**: checks `Simplify[D[expr, xi]] === 0` plus rational spot-checks (`xi -> 1`, `xi -> 7/3`) per $\epsilon$ order; if $\xi$ is absent (e.g., fixed Feynman gauge), reports honest `not_applicable` rather than faking `ok`.
- **4D $\gamma_5$ trace audit (`gamma5_4d_trace_count`)**: counts 4D `DiracGamma[5]` traces before simplification so NDR/BMHV scheme ambiguities are never silent.
- A `failed` verdict sets `blocks_pass: true` (blocking `PASS` in `export_report`), and `provenance.input_sha256` binds the verdict to current workspace input digests.

## Wolfram Official MCP Cooperation
- **Tier A (`feynall`)**: Runs `compare_numeric`, `export_report`, and writes `verification_report.json` + `reproduce_in_mathematica.wl`.
- **Tier B (Wolfram Cloud MCP, if connected)**: Useful for independently checking closed-form `Series` expansions of rational $C_i(\epsilon) \cdot M_i(\epsilon)$ products or evaluating high-precision MZV/PolyLog limits (`N[..., 40]`).
- **Tier C (Wolfram Local MCP `Wolfram/AgentTools`, optional Mathematica 15+)**: If `WriteNotebook` is present in the tool list and the user wants a Mathematica notebook, additionally convert the verified summary and runnable stage code into `06_report/result.nb` via `WriteNotebook` (always keeping `reproduce_in_mathematica.wl` as the universal artifact!).
