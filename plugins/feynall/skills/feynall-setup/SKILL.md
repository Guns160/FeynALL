---
name: feynall-setup
description: Diagnose and configure the local, WSL2, macOS Apple Silicon, or remote SSH/Slurm HEP compute environment for FeynALL, including Mathematica/wolframscript, FeynRules, FeynArts, FeynCalc, Kira, FIRE6/7, Blade, SubTropica (polymake/HyperFLINT), AMFlow 1.x/2.0, and companion Wolfram Cloud/Local MCP servers. Use when setting up FeynALL, troubleshooting missing tools or non-ASCII Windows paths, configuring compute profiles, or checking Apple Silicon Kira safety.
---

# FeynALL Environment Setup & Diagnostics

Use this skill to verify the user's HEP toolchain, configure `~/.feynall/profiles.yaml` and `.feynall.json`, set up Windows WSL2 or macOS fixes, and connect Wolfram's official MCP servers cleanly.

## Step 1: Run Environment Diagnostics & Smart Incremental Setup (Zero Docker)
1. Call `env_doctor(mode="verify")` (or `mode="quick"` if the user asks for a fast check without live kernel probes).
2. Read the structured `host`, `tools`, `unsafe_alerts`, `recommended_routing`, and `fix_commands` fields.
3. Also check MCP resource `feynall://profiles` or call `profile_manage(action="list")` to inspect existing compute profiles (`local`, `wsl2`, `ssh`, `slurm`).
4. If the user is missing dependencies and wants automated incremental installation (detecting what is already installed and installing ONLY missing pieces, **zero Docker required**), point them to:
   - On macOS, Linux or WSL2 run `./scripts/setup_deps.sh --dry-run` then `./scripts/setup_deps.sh --profile full --with-wl`. Allow ~50 MB for `minimal` or ~0.8–1.3 GB for `full`. Pass `--build-polymake` on macOS 26+/27 or run `./scripts/build_polymake_macos.sh --yes`.
   - Windows 10/11 PowerShell: `.\scripts\setup_deps.ps1 -DryRun` then `.\scripts\setup_deps.ps1 -Profile full -WithWL`
   - Mathematica packages only: `FEYNALL_WL_DRY_RUN=1 wolframscript -file scripts/install_wl_packages.wl dry-run`

### Optional native numerical stage

- For a prepared real, uncut quadratic family, `amflow_cpp` runs the external `amflow_cli` driver. Check `tools.amflow_cli` and the Kira and Fermat executables separately. The `--with-nowolfram` flag on `scripts/setup_deps.sh` builds the C++ driver. Kira 3.1 needs `fer64` even in a FireFly build.
- `tools.blade_cli` checks a FiniteFlow command in `fflowcli`. This probe and the constant ODE test for `amflow_cli` each cover one tool. Report full reduction success only after a reduction completes.

### Blade, external checkouts and nested kernels

- Check `tools.blade.path` and `tools.litered.path` in verify mode. For a trusted build, `env_doctor(mode="verify", verify_blade=True)` checks two exact bubble identities and the master integral in a temporary directory. Allow up to 120 seconds. Report a successful reduction only if `tools.blade.functional_probe.verified` is true.
- An empty `FEYNALL_BLADE_DIR` disables discovery. Unset it for automatic selection, or point it at the worker directory containing `Blade.wl` and `install.m`. Blade's private FiniteFlow installation does not provide LiteIBP. If Kira needs Fermat, set `FERMATPATH` to `fer64` or select a working Blade installation.
- Check `accel_profile(action="status")` for an external engine overriding the bundle. If a child reads `Kernel/init.m` and starts a second MCP service, use the bundled `engines/amflow` via `options.amflow_dir` or update the external fork to `feynall-v2.0-r3` or later. Regenerate the job. For older engines, guard interactive server startup with `If[$FrontEnd =!= Null, …]` and inspect the worker's `.err` file.
- For a degraded `tools.hyperflint`, check `tools.subtropica.hyperflint_maintenance` in verify mode first. On macOS and Linux the server checks recognized managed installations in the background after updates unless `FEYNALL_AUTO_HYPERFLINT=0`. If `status` is `checking` or `repairing`, let it finish and verify again. Never start a second repair. For `failed` inspect `step`, `path`, `lfs_pointer`, `version` and `required_version`.
- If a manual retry is needed for a managed `subtropica/feynall-fast`, preview `python3 scripts/repair_hyperflint.py --dry-run` from the plugin export or FeynALL repository. Add `--with-spqr` to use Blade's FiniteFlow for partial fractions. Match the target to the selected checkout and stop jobs using it before running without `--dry-run`. The repair keeps a backup.
- To retain custom sources, use `bash scripts/setup_deps.sh --profile analytic --rebuild-hyperflint --dry-run` from the repository and check the target before rebuilding. Restart existing kernels and run `env_doctor(mode="verify")`. Check `tools.hyperflint.verified` for the native LR call and `tools.subtropica.partial_fractions` separately for SPQR.

## Step 2: Apply OS-Specific Guardrails
- **Windows 10/11 (primary target)**: See `references/windows-wsl2.md`.
  - Never use `MathKernel.exe` or `WolframKernel.exe` for stdio streams; `feynall-mcp` selects `wolframscript.exe` (or `math.exe -noprompt`).
  - If the workspace contains non-ASCII folders (e.g., Chinese paths like `E:/SFQCDtoHQET/程序/...`), reassure the user that FeynALL automatically encodes `.wl` string literals with `\:xxxx` ASCII escapes and stages C++/Perl tools (`polymake`, Kira, FIRE7) inside ASCII scratch directories.
  - If SubTropica needs `polymake` on Windows, offer to run `env_doctor(mode="verify", install_wsl_shims=true)` to generate the ASCII `polymake-wsl.cmd` shim and print the `ConfigureSubTropica[PolymakePath -> ...]` command.
  - Ensure Kira and FIRE7 always run in WSL2 native **ext4** (`~/.feynall/runs/`), never on `/mnt/*` (9P DrvFS causes severe slowdowns and SQLite locking issues).
- **macOS Apple Silicon (`arm64`) & Intel (`x86_64`)**: See `references/macos-arm64.md`.
  - Check `/Applications/Wolfram.app` (14.1–15+) vs `/Applications/Mathematica.app` (≤14.0) and flag any `~/Library/Mathematica` vs `~/Library/Wolfram` package split.
  - On macOS 26/27 (Apple Clang 21 / libc++ 21), `polymake` & `mpsolve` are absent from Homebrew core and `polymake 4.15` fails under Apple Clang 21; direct users to `./scripts/build_polymake_macos.sh --yes` (patched Homebrew GCC / `llvm@19` build) or a Linux SSH/Slurm profile.
  - Inspect `unsafe_alerts`: if unpatched Kira 3.1 on `arm64` fails the 8-identity arithmetic probe (`status == "UNSAFE_ARITHMETIC"`), warn the user clearly and route IBP to patched Kira, FIRE7, Blade, or a remote Linux profile.
  - In verify mode, check `tools.hyperflint.quarantined_paths` and paclet warnings. For flagged files, verify their source and use a trusted local build. Keep Gatekeeper enabled.
- **Remote Linux SSH / Slurm HPC Clusters**: See `references/ssh-slurm-profiles.md`.
  - Configure non-interactive OpenSSH keys (`~/.ssh/config` + `BatchMode=yes`), never asking for passwords or private keys in chat.
  - Test connectivity via `profile_manage(action="test", profile_name="<name>")` and set stage routing with `profile_manage(action="set_routing", stage_routing={...})`.

## Step 3: Companion Wolfram Official MCP Setup (3-Tier Cooperation)
Check the active tool list to see which Wolfram MCP tiers are already connected, and consult `references/wolfram-tiers.md`:
- **Tier A (`feynall` local MCP)**: Already active — works with Mathematica 12.1–15+ and runs all HEP stages.
- **Tier B (Wolfram Cloud MCP, `https://agenttools.wolfram.com/mcp`)**: If absent, offer concise setup steps for the user's host (Claude Connector / `claude mcp add --transport http wolfram https://agenttools.wolfram.com/mcp` / ChatGPT App / `~/.codex/config.toml`) for fast stateless WL docs and PolyLog/MZV sanity checks.
- **Tier C (Wolfram Local MCP `Wolfram/AgentTools`, Mathematica 15.0+ only)**: If the doctor detects Mathematica 15.0+, optionally suggest `PacletSymbol["Wolfram/AgentTools", "Wolfram`AgentTools`InstallMCPServer"][...]` for `.nb` notebook I/O and `CodeInspector`.

## Step 4: Enable FeynALL 10x Acceleration Layer (Phase 2 Fast Path)
1. Inspect active acceleration status via `accel_profile(action="status")` (or MCP resource `feynall://accel/status`).
2. Start the persistent warm `polymake` worker pool via `daemon_manage(action="start", daemon="polymake", workers=2)` (uses Unix socket on Linux/macOS/WSL2 or loopback TCP + bearer token on Windows↔WSL2) and install the drop-in shim via `daemon_manage(action="install_shim")` to eliminate 1.5–4s cold `polymake` spawns.
3. If SubTropica is installed locally, index its `library-bundled/` read-only once via `mi_cache_lookup(action="index_library", subtropica_dir=...)` for O(1) lookup and instant `elliptic` early-routing.
4. Optionally install or switch between `upstream` (`1.0x` baseline) and `feynall-fast` (`Guns160/SubTropica` + `Guns160/AMFlow` forks) via `accel_profile(action="install_fork"|"switch_fork", ...)`.
5. Optional (not in any profile): `bash scripts/setup_deps.sh --with-pysecdec` installs pySecDec into `~/.feynall/venvs/pysecdec` for the auxiliary cross-check of AMFlow-only masters; `env_doctor` lists it as optional `tools.pysecdec` (missing is not an error).
6. Optional extras (default on for `--profile full`, otherwise `bash scripts/setup_deps.sh --with-extras`; PowerShell `-WithExtras`): FORM 5.0.2, Fermat `fer64`, GiNaC `ginsh`, LoopTools 2.16 (+ Package-X / LoopTools MathLink via `--with-wl`). Installed under `~/.feynall/opt` with symlinks in `~/.feynall/bin`; nothing is preloaded. `env_doctor` lists them as optional `tools.form`, `tools.ginsh`, `tools.looptools` (verify mode adds `tools.packagex`, `tools.looptools_mathlink`; FORM < 5 is `degraded` because HyperFORM needs 5.x). Missing extras are not errors.

## Output Format
Present a concise status table (Tool | Status | Backend | Version | Action Needed), the active stage-to-profile routing map, warm daemon & cache readiness, and exact next commands to resolve any missing or unsafe components.
