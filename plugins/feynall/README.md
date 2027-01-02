# FeynALL

FeynALL is a cross-platform AI agent plugin for Claude Code, Claude Desktop Cowork, OpenAI Codex, and Agent Plugins-compatible hosts that automates multi-loop Feynman diagram calculations from Lagrangian specification to verified analytic and high-precision numeric master integrals.

## What It Does

FeynALL coordinates a complete six-stage theoretical high-energy physics workflow across FeynRules, FeynArts, FeynCalc 10.x, integration-by-parts (IBP) reducers (Kira, FIRE6/7, Blade, LiteRed), SubTropica 2.0.0 for analytic evaluation (supporting `"Subtraction" -> Automatic | "Damped" | "Undamped"`, `$STLastRoute`, `STAssembleNumeric`, built-in `stPropagatorSignPhase` Form-2 sign fix with automatic `v1.2.x` vs `v2.0.0+` detection, and a 50k-leaf `Simplify` guard), and AMFlow 1.x/2.0 for independent high-precision numerical cross-checks. Every step generates standalone, human-readable Wolfram Language (`.wl`) scripts and structured JSON contracts so physicists can inspect and reproduce every calculation directly in Mathematica.

## How to Use It

1. Run the `feynall-setup` skill to inspect your local Mathematica/Wolfram, FeynCalc, SubTropica, AMFlow, WSL2, macOS Apple Silicon, or SSH/Slurm cluster environment.
2. Describe your process, model, topology filters, and kinematic regime, or invoke the `feynall-run` skill to orchestrate an end-to-end calculation.
3. Optionally connect Wolfram's official Cloud MCP or Local MCP alongside FeynALL for rapid Wolfram Language documentation lookups, standalone symbolic sanity checks, and Mathematica 15+ notebook authoring.

## Data and Execution Privacy

On Linux and macOS, the first local MCP launch after an update checks an existing managed `subtropica/feynall-fast` installation in the background. If HyperFLINT needs repair, FeynALL downloads pinned sources from GitHub, builds locally and tests the new library in a fresh Wolfram kernel. It keeps the previous checkout as a backup. Custom installations and system packages stay untouched. Set `FEYNALL_AUTO_HYPERFLINT=0` in the host environment to opt out. See `tools.subtropica.hyperflint_maintenance` in `env_doctor(mode="verify")` for the last result.

The plugin reserves `mcp_server/.venv` for its locked runtime packages. Keep additional Python packages in a separate environment.

FeynALL runs its bundled MCP server (`feynall-mcp`) locally over stdio on your computer and executes calculations using your local Mathematica installation, WSL2 environment, or explicitly configured SSH/Slurm compute hosts. Local jobs run under a hardened supervisor featuring:

- `VmRSS+VmSwap` (Linux) / `ri_phys_footprint` (macOS) memory-limit enforcement;
- Disk pre-flight and runtime free-space checks (`min_free_disk_gb`, default `0.5` GB);
- Wolfram license-seat exhaustion classification (`no_license_seat`);
- Isolated supervisor execution via `python3 -I` with SHA-256 config verification;
- Safe `PATH` filtering (stripping workspace, active virtualenv, temp, and relative directories unless `FEYNALL_ALLOW_UNSAFE_LOCATIONS=1`);
- Pure-Python read-only `CNickelIndex` local library lookup (`accel/cnickel.py`) with strict untrusted-data boundaries (symlink refusal, file/graph size caps, ANSI/control/bidi stripping, and `UNTRUSTED_DATA_NOTICE`).

FeynALL itself sends no telemetry or physics files to any external service. If you optionally enable Wolfram's official Cloud MCP in your host client, expressions explicitly routed to Wolfram Cloud MCP are sent to Wolfram Research under your direct connection.

## License

- **FeynALL Original Work** (MCP server, skills, templates, agents, rules, packaging, and documentation): Licensed under the standard OSI **MIT License** (`SPDX-License-Identifier: MIT`), compatible with Google Antigravity, OpenAI Codex, and Claude plugins and matching the bundled MIT SubTropica and AMFlow runtimes. See `LICENSE`.
- **Bundled Upstream Engines**: Source-only Wolfram Language runtimes under `engines/subtropica/` (**SubTropica 2.0.0**, `patch_version: 4`, 9 MIT source/metadata files: `SubTropica.wl`, `HyperIntica.wl`, `mzv.wl`, `PolynomialQuotientFF.wl`, `Kernel/init.m`, plus `LICENSE`, `LICENSE-DATA`, `README.md`, `PATCH_VERSION.json`) and `engines/amflow/` (AMFlow 2.0) remain under their original verbatim **MIT** licenses (`engines/subtropica/LICENSE` and `engines/amflow/LICENSE.md`). Native binaries and SubTropica's CC BY-NC-SA 4.0 `library-bundled/` dataset are not distributed.
