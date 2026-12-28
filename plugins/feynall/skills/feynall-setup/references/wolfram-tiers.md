# 3-Tier Wolfram MCP Cooperation Model

FeynALL dynamically detects available Wolfram tools from the session tool list at runtime (no extra probe script required).

## Tier A — FeynALL Dedicated HEP MCP (`feynall`, Always Active)
- **Transport**: Local stdio (`uv run --directory <plugin>/mcp_server feynall-mcp`).
- **Wolfram support**: Mathematica / Wolfram Engine **12.1 – 15.0+** (local, WSL2, or remote Linux SSH/Slurm).
- **Mandatory owner of**:
  - All HEP packages: `FeynRules`, `FeynArts`, `FeynCalc`/`FeynHelpers`, `Kira`, `FIRE6/7`, `Blade`, `LiteRed`, `SubTropica` (+ `polymake`/`HyperFLINT`), `AMFlow 1.x/2.0`.
  - All workspace file I/O (including Windows non-ASCII paths), deterministic `.wl` / YAML generation, convention translation, and non-blocking async compute jobs.

## Tier B — Wolfram Official Cloud MCP (User-Connected Remote)
- **Endpoint**: `https://agenttools.wolfram.com/mcp` (Streamable HTTP, anonymous handshake, free for limited personal use).
- **Tools**: `WolframContext`, `WolframLanguageEvaluator` (stateless, 60s default `TimeConstraint`), `WolframAlpha`.
- **USE Tier B for**:
  1. Built-in Wolfram Language syntax/option lookup (`WolframContext`) before authoring custom expressions (`Series`, `PolyLog`, `HypergeometricPFQ`, `MeijerG`, `LinearSolve`).
  2. Fast (<60s) stateless symbolic/numeric sanity checks: high-precision evaluation of analytic PolyLog/MZV/Gamma constants (`N[11/8 + 5 Pi^2/12, 35]`), expanding rational prefactors in $\epsilon$, or checking elementary 1-loop closed forms while local kernels/clusters are busy.
  3. Standard physical constants / unit conversions (`WolframAlpha`).
- **MUST NOT call Tier B for**:
  - Any third-party HEP package (`FeynRules`, `FeynArts`, `FeynCalc`, `SubTropica`, `AMFlow`, `Kira`, `FIRE`, `Blade`).
  - Reading or writing local workspace files.
  - Multi-step stateful kernel workflows (every Cloud call starts from a blank kernel).
  - Unpublished/proprietary Lagrangians or private research amplitudes without explicit user approval.

## Tier C — Wolfram Official Local MCP (`Wolfram/AgentTools`, Optional Mathematica 15.0+)
- **Requirement**: Wolfram Language **15.0+** (`InstallMCPServer["ClaudeCode"|"Codex", "WolframLanguage"]`).
- **Detected by**: Presence of local tools `ReadNotebook`, `WriteNotebook`, `CodeInspector`, `TestReport`, `SymbolDefinition`, `WolframLanguageContext`.
- **USE Tier C for**:
  - Importing an existing physicist `.nb` worksheet (`ReadNotebook`) or exporting verified FeynALL results as an interactive `.nb` notebook (`WriteNotebook`) alongside `reproduce_in_mathematica.wl`.
  - Static `.wl` linting (`CodeInspector`), `.wlt` tests (`TestReport`), and interactive session debugging (`Method -> "Session"`).
- **Guardrail**: Never use Tier C as the canonical execution engine for batch pipeline stages — all pipeline stages remain reproducible from disk via Tier A `.wl` scripts and async jobs.
