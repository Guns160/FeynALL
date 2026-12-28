---
name: feynall-run
description: Orchestrate an end-to-end multi-loop Feynman diagram calculation across all six FeynALL stages (FeynRules, FeynArts, FeynCalc, IBP reduction, SubTropica analytic evaluation, AMFlow numeric verification, and LaTeX/Mathematica report export). Use when the user asks to compute a multi-loop diagram or amplitude from start to finish or coordinate multiple calculation stages.
---

# FeynALL Six-Stage Pipeline Orchestrator

Coordinate the complete, reproducible multi-loop workflow while enforcing deterministic convention translation and non-blocking async execution.

## Stage Map & Data Contracts
Consult `references/pipeline-contracts.md` for full JSON schemas and `references/backend-routing.md` for routing rules:
- **Stage 0 — Project Init**: `project_manage(action="init", workspace_dir, name, conventions)` writes `project.json` (canonical metric, dimension, propagator sign, and $\overline{\text{MS}}$ loop measure) and prepares `01_model/`..`06_report/`.
- **Stage 1 — Model (`feynrules-model`)**: Produce/validate `01_model/model_spec.json` and FeynArts `.gen`/`.mod`/`.pars` files. Skip re-export if `.gen`/`.mod` already exist and `.fr` is unchanged.
- **Stage 2 — Diagrams (`feynarts-feyncalc`)**: Generate `02_diagrams/diagrams_manifest.json`, diagram images (PNG/PDF), and selected amplitudes (`amp_*.m`).
- **Stage 3 — Algebra & Family (`feynarts-feyncalc`)**: Run FeynCalc 10.x traces, forward/on-shell kinematics, `ApartFF` + `FCLoopFindTopologies`, and emit `03_amplitude/amplitude_family.json`. Validate via `spec_validate(schema_type="amplitude_family", ...)`.
- **Stage 4 — IBP Reduction (`ibp-reduction`)**: Translate propagators via `convert_conventions`, run Kira/FIRE7/Blade asynchronously (`submit_job` → `job_status` → `job_fetch_outputs`), and produce `04_ibp/ibp_reduction.json`.
- **Stage 4.5 — Fast-Path Canonicalization, Pruning & O(1) Cache (Automatic)**:
  - Run `pak_canonicalize(family_spec_path="03_amplitude/amplitude_family.json", integrals=..., deduplicate_across_families=true)` to prune exact Lee-criterion scaleless zeros (`0`) and deduplicate symmetric master integrals across diagrams.
  - Run `mi_cache_lookup(action="lookup", pak_hashes=..., cni_keys=...)` to return verified cached/library hits in <1 ms and immediately route known `elliptic` / `Genus >= 1` topologies straight to AMFlow (skipping hopeless SubTropica LR search).
  - Ensure the warm `polymake` worker pool is running via `daemon_manage(action="status"|"start")` before launching SubTropica.
- **Stage 5 — Parallel Analytic + Numeric Evaluation (`subtropica-analytic` + `amflow-numeric`)**:
  - Launch **SubTropica** (analytic, backed by warm `polymake` daemon + `feynall-fast` fork when enabled) and **AMFlow 1.x/2.0** (30+ digit independent numeric cross-check) **concurrently** using `submit_job`!
  - Always translate via `convert_conventions` so SubTropica's universal `(-1)^Total[a]` sign, AMFlow's `e^{L γ_E ε}` factor, AMFlow's `epsorder = K + 2L + 2` headroom, and `"RecursionMode" -> "AMF"` physical-region guard are enforced automatically.
- **Stage 6 — Verify, Cache & Export (`loop-verify-report`)**:
  - Call `compare_numeric` to verify order-by-order agreement (target ≥ 15–30 digits across ≥ 2 kinematic points when multi-scale).
  - Store newly verified master integrals into `~/.feynall/mi_cache.sqlite` via `mi_cache_lookup(action="store", ...)` and inspect measured speedup telemetry via `accel_profile(action="telemetry")`.
  - Call `export_report(formats=["latex", "markdown", "mathematica_bundle"])` to emit `.tex`, `.md`, `verification_report.json`, and standalone `reproduce_in_mathematica.wl`.

## Execution & Routing Rules
1. **Check Environment First**: If `feynall://env/capabilities` is empty or stale, run `env_doctor(mode="quick")` (or `"verify"` on macOS `arm64` before Kira).
2. **Validate Every Contract**: Call `spec_validate` after Stages 1, 3, 4, and 5 before launching expensive downstream jobs.
3. **Never Block on Heavy Jobs**: Use `wolfram_eval_quick` ONLY for bounded checks (<60s: `CheckHermiticity`, diagram count, small FeynCalc algebra). Use `submit_job` + `job_status(wait_seconds=15..25)` for IBP, SubTropica, and AMFlow. If a Slurm job stays queued, report the `job_id` cleanly to the user instead of busy-looping.
4. **Wolfram Official MCP Cooperation**:
   - **Tier A (`feynall`)**: Always owns all 6 HEP stages and disk artifacts.
   - **Tier B (Wolfram Cloud MCP, if connected)**: Use for WL syntax lookup (`WolframContext`) or fast (<60s) PolyLog/MZV/rational-prefactor checks while local/cluster jobs run. NEVER send local HEP package calls or unpublished user models to Tier B without approval.
   - **Tier C (Wolfram Local MCP, optional Mathematica 15+)**: Use `ReadNotebook` to read user `.nb` inputs or `WriteNotebook` in Stage 6 to export a companion `.nb` notebook.
5. **Reproducibility Guarantee**: Never mutate results only in memory; every stage must persist its `.wl`/YAML script and JSON output inside the workspace.
