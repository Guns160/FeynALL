---
name: ibp-reduction
description: Perform integration-by-parts (IBP) reduction of multi-loop Feynman integrals to master integrals using Kira 2.x/3.x (FireFly), FIRE6/7 (+LiteRed), or Blade across local, WSL2 ext4, Docker, and remote Linux SSH/Slurm compute profiles. Use when reducing loop integrals to master integrals, configuring Kira YAML or FIRE/Blade jobs, or troubleshooting IBP seeding and Apple Silicon Kira safety.
---

# Stage 4: Integration-by-Parts (IBP) Reduction

Reduce `03_amplitude/amplitude_family.json` to a minimal set of master integrals and rational $d$-dependent coefficients (`04_ibp/ibp_reduction.json`) using non-blocking async execution.

## Workflow
1. **Validate Input Family**: Run `spec_validate(schema_type="amplitude_family", path="03_amplitude/amplitude_family.json")` to confirm basis completeness $N = L(L+1)/2 + LE$, full rank, and `mass_dimensions`.
2. **Choose Backend & Compute Profile**:
   - Inspect `feynall://env/capabilities` and `feynall://profiles`.
   - **Apple Silicon (`arm64`) Mandatory Guard**: Never auto-select local Kira unless `env_doctor(mode="verify")` passed the 8-identity rational probe (unpatched Kira 3.1 suffers 53-bit `long double` silent corruption in `mod_mul`). Route to patched Kira, FIRE7 (Docker), Blade, or remote Linux SSH/Slurm instead.
   - **Linear/eikonal propagators in numerators**: Kira disables symmetry on general propagators in numerators — prefer **FIRE7** or **Blade**, or disable symmetry explicitly in Kira.
   - **Windows WSL2 Rule**: Always stage Kira (`kira.db`) and FIRE7 into WSL2 native **ext4** (`~/.feynall/runs/<job_id>/`), never `/mnt/*` (9P DrvFS breaks locking and slows random DB I/O 5–20×).
3. **Translate & Generate Job Files**:
   - Call `convert_conventions(family_spec_path="03_amplitude/amplitude_family.json", source_tool="feyncalc", target_tool="kira"|"fire"|"blade", integrals=...)`.
   - Call `generate_script(stage="ibp_kira"|"ibp_fire"|"ibp_blade", workspace_dir=..., spec_path="03_amplitude/amplitude_family.json", options=...)`.
   - Consult `references/kira3-yaml.md` or `references/fire7-blade.md` for seeding parameters (`r_max`, `s_max`), `symbol_to_replace_by_one`, and FireFly / FLINT options.
4. **Submit & Monitor Asynchronously**:
   - On Slurm or large 2–3 loop systems, preview first with `submit_job(..., dry_run=true)` so the user can review threads, RAM, and walltime.
   - Launch with `submit_job(workspace_dir=..., stage="ibp_kira"|"ibp_fire"|"ibp_blade", ...)`.
   - Poll cleanly with `job_status(workspace_dir, job_id, wait_seconds=15..25)` and inspect tails with `job_logs` if slow.
   - Pull verified outputs via `job_fetch_outputs(workspace_dir, job_id)` (skipping multi-GB `kira.db` / `tmp/` unless requested).
5. **Verify Completeness**:
   - Confirm `reduction_complete: true` and `unreduced_integrals: []` in `04_ibp/ibp_reduction.json`. If integrals remain unreduced, bump `(r_max, s_max)` by `+1` or switch to Blade/FIRE7.
   - Validate via `spec_validate(schema_type="ibp_reduction", path="04_ibp/ibp_reduction.json")`.
   - For high-stakes reductions, schedule a Layer-3 spot-check in Stage 5/6 comparing 1–2 unreduced LHS integrals directly against the RHS master combination in AMFlow.

## Wolfram Official MCP Cooperation
- **Tier A (`feynall`)**: Strictly owns all IBP execution (Kira/FIRE7/Blade require local/WSL2/cluster C++ engines and filesystem state — never call Wolfram Cloud MCP for IBP).
- **Tier B (Wolfram Cloud MCP, if connected)**: Optional ONLY for simplifying/expanding a small resulting rational master-integral coefficient $C_i(d)$ around $d = 4 - 2\epsilon$ after reduction finishes.
