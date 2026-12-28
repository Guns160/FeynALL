---
name: subtropica-analytic
description: Evaluate multi-loop Feynman master integrals analytically using SubTropica (STIntegrate, STVerify, STNIntegrate, CenterDot, HyperFLINT/HyperIntica, bundled library lookup, linear/eikonal propagators, Rationalize, Gauge). Use when computing analytic epsilon expansions of Feynman integrals, handling SubTropica sign/normalization conventions, or troubleshooting linear reducibility (NOLR) and polymake.
---

# Stage 5a: Analytic Evaluation with SubTropica

Compute exact analytic Laurent expansions in $\epsilon = (4-d)/2$ for master integrals using **SubTropica** (v1.2.16+, Giroux, Mizera, Salvatori, `arXiv:2604.20954`) with guaranteed sign and convention fidelity.

## Mandatory Pre-Flight Convention Rules
Consult `references/subtropica-api.md` and `references/linear-propagators.md` before generating any SubTropica call:
1. **Universal Sign Theorem (Form 2)**: Raw `STIntegrate` Form 2 with `"Normalization" -> Automatic` applies $e^{L\gamma_E\epsilon}$ (canonical $\overline{\text{MS}}$) but **omits $(-1)^{\sum_i \nu_i}$**! Always apply:
   $$I_{\text{Mink}}^{\overline{\text{MS}}}(\vec{\nu}) = (-1)^{\sum_{i=1}^M \nu_i}\,\text{STIntegrate}_{\text{Form 2}}(\{D_i\}, \text{"Exponents"} \to \vec{\nu}, \text{"Normalization"} \to \text{Automatic})$$
   unless denominators were pre-negated or a paper-specific `"Normalization"` explicitly absorbs the sign (always let `convert_conventions` compute this!).
2. **Mandatory Context & Syntax Guards**:
   - Explicitly pass `"LoopMomenta" -> {k1, k2, ...}` (never rely on auto-detection of `SubTropica`l[_]`).
   - Bind `eps = SubTropica`eps` inside the generated `.wl` script so pre-loaded `Global`eps` is never misclassified as a kinematic parameter.
   - Write all scalar products with `CenterDot[a, b]` (or `Dot`), never bare `a*b`.
   - Pass `"MethodPolysAndPairs" -> "Standard"` for linear/eikonal or non-standard topologies.
   - Convert `mzv[2] -> Pi^2/6` and `mzv -> Zeta` in post-processing.

## Workflow
1. **Fast-Path Canonicalize & Cache Check First**:
   - Call `pak_canonicalize` to prune scaleless zeros (`0`) and deduplicate symmetric integrals.
   - Call `mi_cache_lookup(action="lookup", ...)` to check `~/.feynall/mi_cache.sqlite` and any locally indexed read-only `SubTropica/library-bundled/`. If an entry is flagged `early_route_to_amflow: true` (`elliptic` / `Genus >= 1`), skip SubTropica and hand straight to `amflow-numeric`!
   - Ensure the warm `polymake` daemon is active (`daemon_manage(action="status"|"start")`) to avoid 1.5–4s cold spawns per integrand.
2. **Translate Master Integrals**: Call `convert_conventions(family_spec_path=..., source_tool="feyncalc", target_tool="subtropica", integrals=...)` to obtain `CenterDot` propagators, kinematic substitutions, and exact sign/normalization metadata.
3. **Generate Reproducible `.wl` Script**: Call `generate_script(stage="subtropica", workspace_dir=..., spec_path=..., options={"order": K, "method_polys_and_pairs": "Standard", "apply_universal_sign": true, ...})`.
   - Generated script automatically wraps evaluation in `AbsoluteTiming[...]` and exports `05_analytic/master_integrals_analytic.json` with per-order symbolic expressions, `HyperFLINT`/`HyperIntica` engine metadata, and `timing_sec`.
4. **Execute (Tier A)**:
   - On **macOS / Linux**, prefer native `HyperFLINT` + warm `polymake` daemon (`accel_profile(action="status")` shows whether `feynall-fast` fork is active).
   - On **Windows**, confirm `polymake-daemon.cmd` (TCP→WSL2 warm daemon) or `polymake-wsl.cmd` is configured via `feynall-setup`.
   - Launch with `submit_job(stage="subtropica", ...)` (or `wolfram_eval_quick` only for trivial 1-loop library lookups).
5. **Failure Escalation Playbook**:
   - **`NOLR` (not linearly reducible) / square-root alphabet**: Retry with `"MethodPolysAndPairs" -> "Standard"`, then `"Rationalize" -> True`, then explicit `"Gauge"` scan.
   - **Elliptic / persistent `NOLR` / `SingularContinuationGuard` / uncancelled `delta` / non-sign-coherent $F$ (Glauber)**: Stop analytic escalation cleanly — **never** accept a corrupted branch — and delegate numerical evaluation to **AMFlow 2.0** (`amflow-numeric` skill) or `STNIntegrate`!
6. **Cross-Check & Persist to Cache**: Always pair Stage 5a with `amflow-numeric` + `loop-verify-report` (`compare_numeric`), then persist verified results via `mi_cache_lookup(action="store", ...)`!

## Wolfram Official MCP Cooperation
- **Tier A (`feynall`)**: Strictly required for all `SubTropica`, `HyperFLINT`, `HyperIntica`, and `polymake` execution.
- **Tier B (Wolfram Cloud MCP, if connected)**: Ideal for simplifying extracted GPL/PolyLog/MZV/Gamma analytic formulas (`FullSimplify`, `FunctionExpand`), checking numerical values of analytic constants (`N[11/8 + 5 Pi^2/12, 35]`), or verifying `Series` expansions while local jobs run. NEVER call Tier B with `<< SubTropica\``.
