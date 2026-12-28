# Connecting Wolfram Local MCP (`Wolfram/AgentTools`, Tier C Optional Enhancement)

If you have **Mathematica / Wolfram Language 15.0 or higher** (or Wolfram Engine 15.0+), you can optionally enable Wolfram Research's official **Wolfram Local MCP** (`Wolfram/AgentTools` paclet) as **Tier C** alongside FeynALL's Tier A server.

> **Using Mathematica 12.1 – 14.3?** You do **not** need Tier C. FeynALL's Tier A server (`feynall-mcp`) runs natively on Mathematica 12.1 – 15+ via `wolframscript` and handles the entire 6-stage HEP pipeline on its own.

---

## What Tier C Adds for Mathematica 15+ Users

The predefined `"WolframLanguage"` server (default for coding clients) provides:
- **`ReadNotebook` / `WriteNotebook`**: Read existing Mathematica `.nb` worksheets directly as Markdown, or export FeynALL calculation summaries and runnable cells into clean `.nb` notebooks.
- **`WolframLanguageContext` & `SymbolDefinition`**: Local/semantic Wolfram Language documentation and live symbol inspection.
- **`CodeInspector` & `TestReport`**: Static linting for generated `.wl` scripts and `.wlt` test execution.
- **`WolframLanguageEvaluator` (persistent `Method -> "Session"` default)**: Interactive debugging in a persistent local kernel with **MCP Roots** (relative paths resolve against your project directory).

---

## One-Line Installation Inside Mathematica 15+

Open a Mathematica 15+ notebook or `wolframscript` session and run:

### For Claude Code
```wl
(* Global across all projects *)
PacletSymbol["Wolfram/AgentTools", "Wolfram`AgentTools`InstallMCPServer"]["ClaudeCode", "WolframLanguage"]

(* Or project-scoped only *)
PacletSymbol["Wolfram/AgentTools", "Wolfram`AgentTools`InstallMCPServer"][{"ClaudeCode", "/path/to/your/project"}, "WolframLanguage"]
```

### For OpenAI Codex (CLI / Desktop / IDE)
```wl
PacletSymbol["Wolfram/AgentTools", "Wolfram`AgentTools`InstallMCPServer"]["Codex", "WolframLanguage"]
```

### For Claude Desktop
```wl
PacletSymbol["Wolfram/AgentTools", "Wolfram`AgentTools`InstallMCPServer"]["ClaudeDesktop"]
```

### Optional: Opt Out of Wolfram Usage Telemetry & Tune Timeout
Built-in `AgentTools` servers report tool-call metadata (no code/content) by default. To opt out and configure a 120s timeout:
```wl
PacletSymbol["Wolfram/AgentTools", "Wolfram`AgentTools`InstallMCPServer"][
  "ClaudeCode",
  "WolframLanguage",
  "SubmitUsageData" -> False,
  "ToolOptions" -> <|
    "WolframLanguageEvaluator" -> <|"Method" -> "Session", "TimeConstraint" -> 120|>
  |>
]
```

> **Note on shared config key**: All four built-in Wolfram Local presets (`Wolfram`, `WolframAlpha`, `WolframLanguage`, `WolframPacletDevelopment`) share the config key `"Wolfram"` by default and replace each other cleanly. Pass `"MCPServerName" -> "CustomName"` only if you intentionally run two side by side.

---

## Coexistence Rules with FeynALL (Tier A)

1. **Reproducible Batch Pipeline Always Uses Tier A**: Canonical pipeline stages (`FeynRules`, `FeynArts`, `FeynCalc`, `IBP`, `SubTropica`, `AMFlow`) MUST run through FeynALL's `generate_script` + `wolfram_eval_quick` / `submit_job` so every stage saves clean, reproducible `.wl` scripts on disk, avoids Tier C's synchronous 60s timeout on heavy runs, and never depends on hidden interactive kernel state.
2. **Use Tier C for Notebooks, Linting & Interactive Debugging**: Use `ReadNotebook` to ingest a physicist's existing `.nb` scratchpad, `WriteNotebook` to package verified results as a polished `.nb` deliverable alongside `reproduce_in_mathematica.wl`, `CodeInspector` to lint `.wl` files, and `WolframLanguageEvaluator` for interactive step-by-step inspection.
3. **Security**: Because Tier C's `WolframLanguageEvaluator` and `TestReport` execute arbitrary local Wolfram Language code, keep approval prompts enabled for them in your host client.
