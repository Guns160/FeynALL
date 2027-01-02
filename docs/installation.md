# FeynALL Installation Guide

FeynALL ships as a **single dual-platform repository** hosting the self-contained plugin at `plugins/feynall/` alongside both `.claude-plugin/marketplace.json` and `.agents/plugins/marketplace.json`.

## Prerequisites & Zero-Docker Smart Incremental Setup

No Docker is required. FeynALL includes native smart installers that **detect what is already installed on your machine and install only the missing pieces** (dry-run preview supported):

- **macOS / Linux**:
  ```bash
  bash scripts/setup_deps.sh --profile full --dry-run   # preview what is found vs missing
  bash scripts/setup_deps.sh --profile full --with-wl   # install only missing tools (fault-tolerant)
  bash scripts/setup_deps.sh --profile minimal --with-nowolfram  # optional native amflow_cli
  bash scripts/setup_deps.sh --with-pysecdec            # optional: pySecDec for the AMFlow-only auxiliary check
  bash scripts/setup_deps.sh --profile minimal --with-extras   # optional extras (default ON for --profile full)
  ```
  **Optional extras** are enabled by default for `--profile full`. Use `--with-extras` on other profiles or `--no-extras` to skip them. Required packages install separately. An optional package failure produces `[SKIP]`, and a required package failure still returns a nonzero exit code.

  | Tool | Installed as | Used by |
  |---|---|---|
  | FORM 5.0.2 (`form`, `tform`) | official static binary -> `~/.feynall/opt/form-5.0.2` | Pass `options={"integrator":"HyperFORM"}` to `generate_script(stage="subtropica", ...)` with HyperFORM installed separately. |
  | Fermat (`fer64`) | official binary (R. H. Lewis; Linux x86_64, macOS arm64/x86_64) -> `~/.feynall/opt/fermat` | Kira (`FERMATPATH` auto-exported by the local runner), FeynHelpers `FerSolve` |
  | GiNaC `ginsh` | `apt ginac-tools` / `brew ginac` / `dnf ginac-utils` / `pacman ginac` | SubTropica `STVerify` |
  | LoopTools 2.16 (`lt`, MathLink `LoopTools` if `mcc` exists) | built from source (needs `gfortran`) -> `~/.feynall/opt/looptools` | FeynHelpers `LToolsEvaluate`, numerical one-loop checks |
  | Package-X | `OneLoop.m` ships inside FeynHelpers; full X 2.1.1 (McMule mirror) via `--with-wl` | FeynHelpers `PaXEvaluate` |

  Use `FEYNALL_OPT_DIR`, `FEYNALL_FORM_VERSION` and `FEYNALL_LOOPTOOLS_VERSION` to override installation defaults. LoopTools builds in its own temporary directory. Use `--keep-build` to retain it. Re-run setup after installing `mcc` to add a missing MathLink executable.

  The quick doctor checks paths only. In verify mode it checks the FORM version, evaluates `1+1` in ginsh and requests the `bb0` coefficient from `lt 1 1 1`. Verification also checks for Package-X and the LoopTools MathLink file in the Wolfram installation. If an older installation has a standalone FeynHelpers directory, run setup with `--with-wl` to copy it into FeynCalc's AddOns directory while preserving the original.

  Both quick Wolfram evaluations and local jobs respect profile entries `tools.fermat`, `tools.looptools_mathlink` and `tools.form`. Otherwise set `FERMATPATH`, `FEYNALL_LOOPTOOLS_MLINK` and `FEYNALL_FORM_PATH` or let the tools resolve from the worker's PATH. FeynHelpers loads only when `load_feynhelpers` is enabled.

  > **macOS 26/27 (Apple Clang 21 / libc++ 21) note**: `polymake` and `mpsolve` are no longer in Homebrew core, and upstream `polymake 4.15` does not compile under Apple Clang 21 / libc++ 21. `setup_deps.sh` automatically builds `mpsolve` from source (`~/.local/bin/mpsolve`), builds HyperFLINT (`hyperflint-cli` + `hyperflint_librarylink` with Homebrew `libomp`/`mimalloc`/static `libflint.a`) and AMFlow `desolver` with Apple Clang + `libomp`, and never aborts if `polymake` is skipped. To build `polymake 4.15` natively on macOS 26/27 via Homebrew `gcc` or `llvm@19` (with automatic `support/configure.pl` `-iwithsysroot` & GCC 14 `lrs` patches):
  > ```bash
  > bash scripts/build_polymake_macos.sh --yes
  > ```
- **Windows 10/11 (PowerShell)**:
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\setup_deps.ps1 -Profile full -DryRun
  powershell -ExecutionPolicy Bypass -File scripts\setup_deps.ps1 -Profile full
  ```
  `-WithExtras` and `-NoExtras` apply to the CLI tools in WSL2 and, with `-WithWL`, to Package-X in native Wolfram. The caller's environment is restored after setup.
- **Mathematica / Wolfram Packages Only** (`FeynArts`, `FeynCalc`, `FeynHelpers`, `FeynRules`, `SubTropica`, `AMFlow` — checks `$UserBaseDirectory/Applications`, skips existing packages, and falls back to `git clone` if Mathematica's `Import` hits proxy/503 errors):
  ```bash
  FEYNALL_WL_DRY_RUN=1 wolframscript -file scripts/install_wl_packages.wl dry-run
  wolframscript -file scripts/install_wl_packages.wl
  ```

Summary of underlying prerequisites (auto-detected by `env_doctor` and the scripts above):
1. **`uv`** runs `feynall-mcp` in an isolated Python 3.10+ environment. Allow about 50 MB for `uv` and the runtime environment, excluding the Python interpreter and download cache.
2. **Mathematica / Wolfram Engine** (12.1 – 15.0+) locally and/or on a remote Linux SSH/Slurm server.
3. HEP tools as needed for your calculation stages (`FeynRules`, `FeynArts`, `FeynCalc 10.x`, `Kira`, `FIRE6/7`, `Blade`, `SubTropica` + `polymake` [+ optional `HyperFLINT`], `AMFlow 1.x/2.0`).

---

## 1. Claude Code (Terminal, IDE Extension, Desktop Code Tab)

### Via Marketplace (Recommended)
```bash
claude plugin marketplace add Guns160/FeynALL
claude plugin install feynall@feynall-plugins

# Lightweight sparse checkout (fetches only the marketplace manifest and plugin)
claude plugin marketplace add Guns160/FeynALL --sparse .claude-plugin plugins/feynall
claude plugin install feynall@feynall-plugins
```
Inside an interactive session, you can also run:
```text
/plugin marketplace add Guns160/FeynALL
/plugin install feynall@feynall-plugins
```
Verify the MCP server is connected with `/mcp` (appears as `plugin:feynall:feynall`).

### Local Development / Offline Checkout
```bash
git clone https://github.com/Guns160/FeynALL.git
claude --plugin-dir ./FeynALL/plugins/feynall
```
Validate manifests locally:
```bash
claude plugin validate --strict ./FeynALL/plugins/feynall
claude plugin validate --strict ./FeynALL
```

---

## 2. Claude Desktop (Cowork) & `claude.ai`

### Via GitHub Marketplace
1. Open Claude Desktop (or `claude.ai`) and navigate to **Customize → Plugins**.
2. Click **Add → Add marketplace** and enter `https://github.com/Guns160/FeynALL`.
3. Select **FeynALL** and click **Install**.

### Via Release ZIP Upload
1. Download `feynall-claude-v<version>.zip` from [GitHub Releases](https://github.com/Guns160/FeynALL/releases) (or package `plugins/feynall/` as a single top-level directory).
2. Open **Customize → Plugins → Add → Upload plugin** and select the ZIP archive.

### Surface Compatibility Notes
| Surface | Skills | Subagent (`convention-auditor`) | Local `feynall-mcp` (`stdio`) |
|---|---|---|---|
| **Claude Code** | Yes | Yes | Yes |
| **Claude Desktop Cowork (local session)** | Yes | Yes | Yes |
| **`claude.ai` Web Chat** | Yes | Unified chat only | Ignored (cloud cannot spawn local stdio) |

FeynALL deliberately omits top-level `bin/` and `${user_config.*}` MCP references so Cowork installs and starts `feynall-mcp` cleanly.

---

## 3. OpenAI Codex (CLI, IDE Extension, ChatGPT Desktop App)

### Via Codex Marketplace (Recommended)
```bash
codex plugin marketplace add Guns160/FeynALL
codex plugin add feynall@feynall-plugins
```
- In the **ChatGPT / Codex Desktop App**, restart the app after adding the marketplace, open **Plugins Directory**, pick **FeynALL Plugins**, and install **FeynALL**.
- Verify in Codex CLI or TUI with `codex mcp list` or `/mcp`.

### Project-Scoped Enablement (`.codex/config.toml`)
In a trusted physics project repository, add `.codex/config.toml`:
```toml
[plugins."feynall@feynall-plugins"]
enabled = true

# Optional: fine-tune tool approval policy
[plugins."feynall".mcp_servers.feynall]
enabled = true
default_tools_approval_mode = "prompt"
```

### Standalone MCP Fallback (Without Plugin Marketplace)
If you prefer registering only the local MCP server directly in `~/.codex/config.toml`:
```toml
[mcp_servers.feynall]
command = "uv"
args = ["run", "--directory", "/absolute/path/to/FeynALL/plugins/feynall/mcp_server", "--locked", "--exact", "feynall-mcp"]
env = { UV_PROJECT_ENVIRONMENT = ".venv" }
enabled = true
```

The host manages `mcp_server/.venv`. At launch `uv` removes packages outside
the locked runtime set, including old dependencies left by an upgrade. Keep
custom packages in another environment. For embedding from the source tree,
use `uv sync --extra sdk` in `mcp_server` with `UV_PROJECT_ENVIRONMENT` set
to a separate absolute path. Use `--extra dev` there for the test suite.

---

## 4. Google Antigravity (Native Auto-Discovery & Export Converter)

FeynALL supports **Google Antigravity** (IDE, desktop app, and CLI) natively out of the box so you can develop, test, and refine skills directly in Antigravity and export pristine bundles for Codex and Claude:

### Workspace Auto-Discovery
- `.agents/plugins.json` (`{"entries": [{"path": "plugins"}]}`) automatically registers `plugins/feynall/` when opening the repository in Antigravity (coexisting cleanly with Codex's `.agents/plugins/marketplace.json`).
- Native plugin files inside `plugins/feynall/`:
  - `plugin.json` (shared with Agent Plugins v1.0.0 / Codex)
  - `mcp_config.json` (Antigravity stdio MCP definition)
  - `rules/AGENTS.md` (< 4 KB consolidated HEP convention & Wolfram Tier A/B/C rules)
  - `skills/<name>/SKILL.md` (100% shared across Antigravity, Codex, and Claude)

### Global Antigravity MCP Configuration (`~/.gemini/config/mcp_config.json`)
To register `feynall-mcp` globally across all Antigravity workspaces, generate the exact absolute-path JSON snippet:
```bash
python3 scripts/export_plugin.py --print-global-antigravity-mcp
```
Merge the printed `mcpServers.feynall` entry into `~/.gemini/config/mcp_config.json` (or `.agents/mcp_config.json` for a single CLI project) and restart Antigravity.

### One-Command Cross-Platform Bundle Converter (`scripts/export_plugin.py`)
After editing skills, templates, or manifests in Antigravity, export strictly platform-specific distribution packages (stripping unrelated manifests such as `mcp_config.json` / `rules/` from Claude & Codex bundles):
```bash
# Export and verify all targets + build ZIPs
python3 scripts/export_plugin.py --target all --out dist --verify --zip

# Export only the Claude Cowork upload ZIP
python3 scripts/export_plugin.py --target claude --out dist --verify --zip
```
Generated outputs:
- `dist/antigravity/feynall/` (+ `.agents/plugins.json`)
- `dist/codex/feynall/` (+ `.agents/plugins/marketplace.json`)
- `dist/claude/feynall/` (+ `.claude-plugin/marketplace.json` + `dist/claude/feynall-claude-v<version>.zip`)

---

## 5. Other Agent Plugins v1.0.0 Hosts (VS Code, Cursor, GitHub Copilot, Kiro)

`plugins/feynall/plugin.json` and `plugins/feynall/mcp.json` conform strictly to **Agent Plugins v1.0.0** (`https://agent-plugins.org/schemas/1.0.0/...`), pinned to `1.0.0` so current Codex builds and all Agent Plugins clients load cleanly without schema rejection.

- **Cursor caveat**: Older Cursor builds do not expand `${PLUGIN_ROOT}` inside portable `mcp.json`. If Cursor fails to start `feynall-mcp` from the portable manifest, add a manual entry in `~/.cursor/mcp.json` using an absolute `--directory` path to `plugins/feynall/mcp_server`.

---

## 6. Post-Install First Step

Open a chat in your physics workspace and invoke the onboarding skill:
- Claude Code / Cowork: `/feynall:feynall-setup`
- Codex / ChatGPT Desktop: `$feynall-setup` (or click **Run Setup** after installing)
- Antigravity: invoke `feynall-setup`

This runs `env_doctor(mode="verify")`, configures `~/.feynall/profiles.yaml`, installs the Windows WSL2 `polymake` shim if needed, checks Apple Silicon Kira arithmetic, and helps connect Wolfram's official MCP servers.

### Blade and LiteRed discovery

Verify mode checks for both `Blade.wl` and the generated `install.m` in
`~/.feynall/engines/blade`, then in `apple-silicon/blade` and `apple-silicon` on
Apple Silicon or `linux/blade` and `linux` on Linux. The same paths are used by
generated jobs on the worker. Unset `FEYNALL_BLADE_DIR` to use these defaults.
An explicit path takes priority and an empty value disables discovery.
For a trusted build, run `env_doctor(mode="verify", verify_blade=True)`.
The optional test checks two one-loop bubble reductions and their unique
master in a temporary directory. Check `tools.blade.functional_probe.verified`
before reporting successful reduction. Default checks skip this calculation.

The doctor also recognizes LiteRed2 entries such as
`~/Library/Mathematica/Applications/LiteRed2/Source/LiteRed2026.m`.
`tools.blade.finiteflow` describes Blade's own dependency. An independent
`FiniteFlow+LiteRed` adapter also needs LiteIBP and compatible package paths.
Use Blade directly if Kira is missing Fermat, or set `FERMATPATH` to the full
path of the `fer64` executable.

### Optional C++ numerical driver

See the [worked example and prerequisites](nowolfram-backend.md) for the opt-in `amflow_cpp` stage. The doctor checks the native ODE solver in `tools.amflow_cli` and a FiniteFlow prime in `tools.blade_cli`. A separate Kira and Fermat installation is required for a full Kira 3.1 reduction. The default Wolfram AMFlow path continues to support the Blade reducer.

### Upgrading external engines

Check `accel_profile(action="status")` → `resolved_paths` for the active checkout.
Registered paths have priority. Discovery also checks the plugin data directory,
`FEYNALL_ENGINES_DIR`, `FEYNALL_ENGINES_ROOT` and `~/.feynall/engines`.
Upgrading a plugin ZIP leaves existing external checkouts intact.

**AMFlow** starts nested kernels with `-noinit` in the bundled runtime. If an
external checkout still starts a second MCP server or reports “Address already
in use”, set `options.amflow_dir` to the plugin's `engines/amflow` directory and
regenerate the job. To keep a clean accelerated checkout of `Guns160/AMFlow`
on an older integration revision, update it with a fast-forward.

```bash
amflow="$HOME/.feynall/engines/amflow/feynall-fast"
git -C "$amflow" fetch origin tag feynall-v2.0-r3
git -C "$amflow" merge --ff-only feynall-v2.0-r3
```

For older workers that must load `Kernel/init.m`, guard interactive server
startup with ``If[$FrontEnd =!= Null, MathematicaMCP`StartMCPServer[]]``.
To diagnose a failed job, inspect the reported `.err` log and rerun its script
with `WolframKernel -noinit -noprompt -script /absolute/path/to/solution.wl`.

### Repairing an external SubTropica installation

On Linux and macOS, the first MCP launch after a plugin update or a change
to the installed runtime schedules a background check. This applies to a
recognized, user-owned `~/.feynall/engines/subtropica/feynall-fast` or the
equivalent under `FEYNALL_ENGINES_DIR`. A fresh installation without that
checkout, an explicit engine registration and a modified Git checkout are
left alone. Set `FEYNALL_AUTO_HYPERFLINT=0` in the host environment before
launch to disable automatic maintenance.

The check tests the CLI and LibraryLink locally. A working installation
needs no downloads. For a known 1.2.16 runtime or a failed native check,
one low-priority worker downloads pinned sources from GitHub and builds in
a temporary directory. It uses the existing toolchain and Wolfram license.
It never installs system packages or changes Gatekeeper. Hosts sharing the
same checkout share a lock and a cached result. Normal tool calls do not
start maintenance.

The worker verifies the new engine before switching directories atomically,
then verifies the active path again. It restores the old installation on
failure. A successful repair keeps a sibling `feynall-fast.backup-*`, so
allow extra disk space for the previous installation. New kernels use the
repaired library. A kernel which already loaded the old library needs a
restart. The new checkout uses sparse Git paths to save space. Run
`git sparse-checkout disable` there if you also need the upstream docs or UI.

`env_doctor(mode="verify")` reports `tools.subtropica.hyperflint_maintenance`
when a result is available. During `checking` or `repairing` let the worker
finish. `verified` or `repaired` indicates success. `unmanaged` means the
worker skipped a custom or unknown runtime. For `failed`, inspect `step`
and the prerequisites below. With unchanged files, the next launch at least
an hour later retries automatically.

#### Diagnostics and manual recovery

Run `env_doctor(mode="verify")` to check the selected LibraryLink library.
The probe checks the ABI version and calls the native `hf_find_lr_orders`
entry point on a one-loop box. It includes the host's `HyperFLINT/dist/<platform>`
directory. A small text file beginning with `version https://git-lfs.github.com/spec/v1`
is a Git LFS pointer. It cannot be loaded as a dynamic library.
On macOS the verify probe also checks rejected binaries for the quarantine
attribute and reports confirmed paths under `tools.hyperflint.quarantined_paths`.
This check leaves Gatekeeper settings unchanged. Quick mode does no LibraryLink
or quarantine probing.

For an immediate manual retry, use the repair script from the FeynALL
source tree or the unpacked plugin. First save work and stop jobs using this
checkout. Set `FEYNALL_ENGINES_DIR` to the parent of `subtropica/` if needed.
Compare the dry-run target with `resolved_paths.subtropica.path` before proceeding.

```bash
python3 scripts/repair_hyperflint.py --dry-run
python3 scripts/repair_hyperflint.py
```

This requires Git, Python 3.9+, a C++17 compiler, CMake, pkg-config, FLINT,
GMP, MPFR and an activated Wolfram kernel with `WolframLibrary.h`. On Apple
Silicon install missing build dependencies with
`brew install cmake pkgconf gmp mpfr flint libomp`. Use `--kernel /path/to/WolframKernel`
and `WOLFRAM_LIBRARY_INCLUDE_DIR` for a custom SDK. The script fetches the
SubTropica tag in `PATCH_VERSION.json`, verifies the commit and builds the CLI
and LibraryLink from source. macOS also builds static FLINT and checks the
library's exported symbols. The script runs a fresh kernel before and after
switching directories, keeps the old checkout in a sibling
`feynall-fast.backup-*` directory, and restores it if the final check fails.
Restart any kernels which already loaded SubTropica.

**Partial fractions** use a separate backend. When loading SubTropica prints
`FF/SPQR auto-detect aborted`, add `--with-spqr` to both repair commands.
This installs SPQR 1.0.4 in the new checkout, uses Blade's paired FiniteFlow
library, disables SPQR's startup update check and verifies an exact quotient
and remainder. Set `FEYNALL_BLADE_DIR` for a custom Blade location.
The Wolfram user startup files stay unchanged. Verify mode reports this result
under `tools.subtropica.partial_fractions`, independently of `tools.hyperflint`.

For a manual check, start a fresh kernel and use the same loader as FeynALL.
It adds the checkout to `$Path` so Wolfram can find the local FiniteFlow and
SPQR packages. For the default location run

```wolfram
Get[FileNameJoin[{$HomeDirectory, ".feynall", "engines", "subtropica", "feynall-fast", "Kernel", "init.m"}]];
SubTropica`STVersionInfo[]
HyperIntica`$UseFFPolynomialQuotient
```

The last expression should be `True` when installed with `--with-spqr`.

To keep the current SubTropica sources and rebuild just their matching ABI,
use the existing installer. This also suits a custom checkout that must remain
on its current version. Check the dry-run path and channel first.

```bash
bash scripts/setup_deps.sh --profile analytic --rebuild-hyperflint --dry-run
bash scripts/setup_deps.sh --profile analytic --rebuild-hyperflint
```

In a fresh kernel load SubTropica and confirm that `STVersionInfo[]["LibraryVersionMatch"]`
and `STVersionInfo[]["UseLibraryLink"]` are both `True`. Then rerun verify mode
and check `tools.hyperflint.verified`.

---

## 7. Hardened Supervisor (`feynall-mcp`) & Bundled SubTropica 2.0.0

### Hardened Local Job Supervision
Local Wolfram Language, IBP, SubTropica, and AMFlow jobs run through a detached, hardened supervisor in `feynall-mcp` (`procs.py`, `runners/local.py`):

- **Memory limit tracking**: Measures process memory using `VmRSS+VmSwap` on Linux and `ri_phys_footprint` on macOS.
- **Disk pre-flight & runtime guard**: Checks free disk space before launch and during execution (`min_free_disk_gb`, default `0.5` GB via `FEYNALL_MIN_FREE_DISK_GB`), reporting shortfalls as `failure_reason="disk"`.
- **License-seat exhaustion classification**: Detects Wolfram license-seat exhaustion in stdout/stderr logs and classifies it cleanly as `failure_reason="no_license_seat"`.
- **Isolated supervisor launch**: Executes the supervisor script via `python3 -I` (`[sys.executable, "-I", ...]`) with SHA-256 verification of its configuration file.
- **Safe `PATH` filtering**: `filter_safe_path_env` strips workspace, active virtualenv (`bin`/`Scripts`), temp, and relative directories from `PATH` (bypassed only when `FEYNALL_ALLOW_UNSAFE_LOCATIONS=1`).
- **Read-only `CNickelIndex` local library lookup**: `accel/cnickel.py` queries a user's separately installed `SubTropica/library-bundled/` or `ui/library.json` in pure Python (zero Wolfram kernels, zero CC BY-NC-SA 4.0 data bundled in FeynALL) with strict untrusted-data boundaries: symlink/non-regular file refusal, 4 MB per v2 JSON / 64 MB per v1 file caps, control/ANSI/bidi character stripping, bounded lengths, and `UNTRUSTED_DATA_NOTICE` tagging external metadata as passive data.

### Bundled SubTropica 2.0.0 Runtime (`patch_version: 4`)
`plugins/feynall/engines/subtropica/` bundles **SubTropica 2.0.0** (MIT source-only, 9 files total: `SubTropica.wl`, `HyperIntica.wl`, `mzv.wl`, `PolynomialQuotientFF.wl`, `Kernel/init.m`, plus `LICENSE`, `LICENSE-DATA`, `README.md`, `PATCH_VERSION.json`; strictly excluding native `HyperFLINT` binaries and CC BY-NC-SA 4.0 `library-bundled/` data):

- **Subtraction routing**: Supports `"Subtraction" -> Automatic | "Damped" | "Undamped"` (`arXiv:2604.20954` + `arXiv:2612.17265`), records decisions in `$STLastRoute`, and exposes `STAssembleNumeric` for numeric assembly of large checkpointed runs.
- **Version-aware Form-2 sign fix**: SubTropica `2.0.0` builds `stPropagatorSignPhase` directly into `STSymanzik`. FeynALL's evaluation template automatically detects `v1.2.x` vs `v2.0.0+` so external `(-1)^Total[a]` is applied only on `v1.2.x`, avoiding double negation on `v2.0.0+`.
- **50k-leaf `Simplify` guard**: Expressions above `50,000` leaves in `subtropica_eval.wl.j2` switch to `Collect[..., {_Hlog, _Log, _mzv, _Zeta}, Together]` followed by a `120 s` `TimeConstrained[Simplify[...]]`.
