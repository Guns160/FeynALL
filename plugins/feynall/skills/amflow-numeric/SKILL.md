---
name: amflow-numeric
description: Evaluate multi-loop Feynman integrals numerically to 20-100+ digit precision using AMFlow 1.x and AMFlow 2.0 (AMFlowInfo, SolveIntegrals, ReduceIntegrals, SetAMFOptions, RecursionMode AMF vs FT, C++ diffeq_solver, linear propagator Prescriptions). Use when computing high-precision numerical master integrals, cross-checking analytic SubTropica results, or handling elliptic/non-linearly-reducible integrals in Euclidean or physical Minkowskian regions.
---

# Stage 5b: High-Precision Numerical Evaluation with AMFlow 1.x / 2.0

Compute independent 20–100+ digit numerical Laurent series via **AMFlow** (`arXiv:2201.11669`, `arXiv:2201.11636`, AMFlow 2.0 `arXiv:2607.08477`) using non-blocking async compute and strict convention/precision guards.

## Mandatory Safety & Precision Guards
Consult `references/amflow2-api.md` and `references/physical-contours.md` before every run:
1. **`epsorder` + Edge-Order Headroom Guard (CRITICAL)**:
   - `SolveIntegrals[targets, goal, epsorder]` expands from $\epsilon^{-2L}$ to $\epsilon^{\text{epsorder} - 2L}$, AND AMFlow's `FitEps` can corrupt the **highest fitted edge order** on divergent integrals.
   - To obtain accurate coefficients through $\epsilon^K$ at $L$ loops, **ALWAYS** set:
     $$\text{amflow\_epsorder} = K + 2L + 2$$
     (e.g., 2-loop Diagram N11 with $K=0 \implies \text{amflow\_epsorder} = 6$, NOT `2`!).
   - Multiply the **full padded series** by $e^{L\gamma_E\epsilon}$ (converting AMFlow's bare $\prod \frac{d^d k}{i\pi^{d/2}}$ to canonical $\overline{\text{MS}}$) **before** truncating to $\epsilon^K$!
2. **`"RecursionMode"` Physical-Region Guard (AMFlow 2.0)**:
   - `"RecursionMode" -> "FT"` (Feynman's Trick) deforms contours randomly and is **guaranteed ONLY in the Euclidean region**!
   - **ALWAYS** enforce `"RecursionMode" -> "AMF"` whenever ANY kinematic invariant is timelike/physical ($p^2 > 0$, $s > s_{\text{th}}$) OR any linear/eikonal propagator is present.
3. **`Prescription` & `Cut` Cardinality**:
   - `Length[AMFlowInfo["Prescription"]] == Length[AMFlowInfo["Loop"]]` (one entry per **loop** in `{-1, 0, +1}`, default all `+1`).
   - `Length[AMFlowInfo["Cut"]] == Length[AMFlowInfo["Propagator"]]` (`0` uncut, `1` cut).
4. **Isolated Kernels**: Run each integral family in a fresh kernel (global `$D0` and `AMFlowInfo` state can leak across families in a shared session).

## Workflow
1. **Fast-Path Deduplicate & Check Cache**:
   - Call `pak_canonicalize` and `mi_cache_lookup(action="lookup", ...)` first to skip scaleless zeros and reuse cached high-precision numeric evaluations at identical kinematic points.
   - Accept integrals routed directly from `mi_cache_lookup` (`early_route_to_amflow: true`, e.g., `elliptic` / `Genus >= 1`) without waiting on SubTropica.
   - Check `accel_profile(action="status")` to verify whether the accelerated `feynall-fast` (`Guns160/AMFlow` OpenMP C++ `desolver`) channel is enabled.
2. **Translate Family & Pick Numeric Point(s)**:
   - Call `convert_conventions(family_spec_path=..., source_tool="feyncalc", target_tool="amflow", integrals=...)`.
   - For multi-scale integrals, select **at least 2 rational numeric points**: 1 Euclidean point (sanity check) and 1 physical Minkowskian point above threshold (verifies branch cuts & $\pm i0$ prescriptions).
3. **Generate `.wl` Script**:
   - Call `generate_script(stage="amflow", workspace_dir=..., spec_path=..., options={"numeric_point": {...}, "precision_digits": 30, "target_max_eps_order": K, "de_solver": "CPP"|"MMA", "target_workspace_root": "<optional cross-OS path>"})` (`"RecursionMode"` is enforced automatically by `conventions.py`).
   - Generated script records `AbsoluteTiming[...]` (`timing_sec`) and writes schema-compliant `05_numeric/master_integrals_numeric.json` (with `"integrals": [{"id": ...}]`).
4. **Route & Submit Asynchronously (Tier A)**:
   - On **Windows native**, prefer a remote Linux SSH/Slurm profile or WSL2 Linux Wolfram Engine for AMFlow 2.0's C++ `diffeq_solver` (use `"DESolver" -> "MMA"` locally only for tiny 1-loop / simple 2-loop tests).
   - Preview heavy cluster runs with `submit_job(..., dry_run=true)`, then submit via `submit_job(stage="amflow", ...)`.
   - Poll cleanly via `job_status(workspace_dir, job_id, wait_seconds=20)`, inspect progress via `job_logs`, and pull results via `job_fetch_outputs`.
5. **Optional pySecDec Auxiliary Check (AMFlow-only masters ONLY)**: When a master has no trustworthy analytic result (`nolr`, `elliptic`, `physicalpoint`, `subtropica_failed`, `early_route_to_amflow`) and pySecDec is installed (`env_doctor` → optional `tools.pysecdec`), call `generate_script(stage="pysecdec_aux", options={"amflow_only": {"M3": "elliptic"}})`, `submit_job(stage="pysecdec_aux", ...)`, then `compare_pysecdec_aux`. It is a low-precision sanity check (never certifies PASS; `inconsistent` blocks PASS); masters with an analytic result, linear propagators, cuts, or non-`+i0` prescriptions are refused. See `references/pysecdec-aux.md`.
6. **Cross-Check & Log Telemetry**: Pass `05_numeric/master_integrals_numeric.json` directly to `compare_numeric` (`loop-verify-report` skill), store verified points via `mi_cache_lookup(action="store", ...)`, and view speedup comparisons via `accel_profile(action="telemetry")`.

## Wolfram Official MCP Cooperation
- **Tier A (`feynall`)**: Strictly required for all AMFlow execution (never call Wolfram Cloud MCP for AMFlow).
- **Tier B (Wolfram Cloud MCP, if connected)**: Optional ONLY for independently evaluating a closed-form analytic Gamma/PolyLog expression to 35 digits (`N[..., 35]`) to compare against AMFlow's numeric output.
