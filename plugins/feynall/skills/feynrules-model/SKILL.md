---
name: feynrules-model
description: Author, edit, validate, and export FeynRules (.fr) physics models to FeynArts (.gen/.mod/.pars), including composite operator insertions via auxiliary external scalar fields (such as J(x) = bbar (n_+/2) b) and CheckHermiticity verification. Use when creating or modifying a .fr Lagrangian model or exporting FeynArts model files.
---

# Stage 1: FeynRules Model Authoring & FeynArts Export

Manage `.fr` Lagrangian files, composite-operator external source insertions, Hermiticity verification, and clean FeynArts export.

## Workflow
1. **Inspect Existing Model**: Check `project.json` and `01_model/model_spec.json`. If `.gen`, `.mod`, and `.pars` already exist and the `.fr` file has not changed, skip re-running FeynRules unless the user explicitly asks to regenerate or edit the Lagrangian.
2. **Author or Edit `.fr` Model**:
   - Consult `references/feynrules-syntax.md` for `M$ClassesDescription`, `IndexRange`, `M$Parameters`, gauge conventions, and avoiding non-ASCII path issues.
   - For local/non-local EFT or QCD composite operators (e.g., $\bar{b}\frac{\not{n}_+}{2}b$), consult `references/operator-insertion-trick.md` to add an auxiliary unphysical neutral external scalar source field `Op` (`S[1]`) coupled directly to the operator current, setting its external momentum $q \to 0$ in the forward limit.
3. **Generate & Run Export Script (Tier A)**:
   - Call `generate_script(stage="feynrules", workspace_dir=..., spec_path="01_model/model_spec.json", options={"run_hermiticity_check": true})`.
   - Execute via `wolfram_eval_quick` (typically <20s) or `submit_job` if the Lagrangian has large BSM/EFT interaction lists.
4. **Verify & Record Contract**:
   - Confirm `CheckHermiticity[L]` returns `0` (or exact total derivative). If non-zero, **halt before Stage 2** and report the offending term verbatim!
   - Write/update `01_model/model_spec.json` with exact `fa_symbol` mappings (`F[1]`, `V[1]`, `S[1]`, etc.), masses, color reps, and `hermiticity_checked: true`.
   - Validate via `spec_validate(schema_type="model_spec", path="01_model/model_spec.json")`.

## Wolfram Official MCP Cooperation
- **Tier A (`feynall`)**: Required for all FeynRules loading, `CheckHermiticity`, and `WriteFeynArtsOutput`.
- **Tier B (Wolfram Cloud MCP, if connected)**: Optional for quick built-in WL syntax checks (`WolframContext`) or checking simple Dirac/matrix Hermiticity identities on textbook expressions (never upload unpublished proprietary BSM Lagrangians without user consent).
