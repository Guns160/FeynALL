# FeynALL

FeynALL is a cross-platform AI agent plugin for Claude Code, Claude Desktop Cowork, OpenAI Codex, and Agent Plugins-compatible hosts that automates multi-loop Feynman diagram calculations from Lagrangian specification to verified analytic and high-precision numeric master integrals.

## What It Does

FeynALL coordinates a complete six-stage theoretical high-energy physics workflow across FeynRules, FeynArts, FeynCalc 10.x, integration-by-parts (IBP) reducers (Kira, FIRE6/7, Blade, LiteRed), SubTropica for analytic evaluation, and AMFlow 1.x/2.0 for independent high-precision numerical cross-checks. Every step generates standalone, human-readable Wolfram Language (`.wl`) scripts and structured JSON contracts so physicists can inspect and reproduce every calculation directly in Mathematica.

## How to Use It

1. Run the `feynall-setup` skill to inspect your local Mathematica/Wolfram, FeynCalc, SubTropica, AMFlow, WSL2, macOS Apple Silicon, or SSH/Slurm cluster environment.
2. Describe your process, model, topology filters, and kinematic regime, or invoke the `feynall-run` skill to orchestrate an end-to-end calculation.
3. Optionally connect Wolfram's official Cloud MCP or Local MCP alongside FeynALL for rapid Wolfram Language documentation lookups, standalone symbolic sanity checks, and Mathematica 15+ notebook authoring.

## Data and Execution Privacy

FeynALL runs its bundled MCP server (`feynall-mcp`) locally over stdio on your computer and executes calculations using your local Mathematica installation, WSL2 environment, or explicitly configured SSH/Slurm compute hosts. FeynALL itself sends no telemetry or physics files to any external service. If you optionally enable Wolfram's official Cloud MCP in your host client, expressions explicitly routed to Wolfram Cloud MCP are sent to Wolfram Research under your direct connection.

## License

- **FeynALL Original Work** (MCP server, skills, templates, agents, rules, packaging, and documentation): Licensed under the standard OSI **MIT License** (`SPDX-License-Identifier: MIT`), compatible with Google Antigravity, OpenAI Codex, and Claude plugins and matching the bundled MIT SubTropica and AMFlow runtimes. See `LICENSE`.
- **Bundled Upstream Engines**: Source-only Wolfram Language runtimes under `engines/subtropica/` (SubTropica 1.2.16) and `engines/amflow/` (AMFlow 2.0) remain under their original verbatim **MIT** licenses (`engines/subtropica/LICENSE` and `engines/amflow/LICENSE.md`). Native binaries and SubTropica's CC BY-NC-SA 4.0 `library-bundled/` dataset are not distributed.
