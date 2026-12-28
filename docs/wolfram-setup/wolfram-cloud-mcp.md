# Connecting Wolfram Cloud MCP (Tier B Companion)

FeynALL is designed to cooperate seamlessly with Wolfram Research's official hosted **Wolfram Cloud MCP** server (`https://agenttools.wolfram.com/mcp`) as **Tier B** alongside FeynALL's local HEP MCP server (**Tier A**).

## Why Connect It Directly (Rather Than Bundling Inside `mcp.json`)

FeynALL intentionally does **not** hard-declare `https://agenttools.wolfram.com/mcp` in its default plugin manifests:
1. **No Duplicate Servers**: Users who already enabled the official Wolfram connector in Claude or Wolfram app in ChatGPT will not see duplicated `WolframLanguageEvaluator` tools.
2. **Terms Compliance**: Wolfram Cloud MCP is offered free for limited personal end-user use directly from Wolfram Research.
3. **Automatic Runtime Detection**: FeynALL skills inspect your active tool list at runtime and automatically route suitable quick checks to Tier B when connected.

---

## Endpoint & Capabilities Summary (2026)

- **Server URL**: `https://agenttools.wolfram.com/mcp`
- **Transport**: Streamable HTTP (`http` / `streamable-http`; legacy SSE is deprecated)
- **Authentication**: None required (anonymous handshake; free for limited personal/casual use)
- **Tools Exposed (3)**:
  - `WolframContext` — Semantic search of Wolfram Language documentation (note: without a Wolfram LLMKit subscription, returns WL docs without Wolfram|Alpha reranking)
  - `WolframLanguageEvaluator` — Evaluates stateless one-shot Wolfram Language expressions (default 60s `TimeConstraint`)
  - `WolframAlpha` — Natural language factual/scientific queries
- **Hard Limitations**:
  - **Stateless** (no persistent kernel variables between calls)
  - **No local file access** (cannot read `.fr`, `.m`, `.wl`, or Kira/AMFlow outputs)
  - **No third-party HEP packages** (`FeynRules`, `FeynArts`, `FeynCalc`, `SubTropica`, `AMFlow` are NOT available in Wolfram Cloud MCP)

---

## Client Setup Instructions

### Claude Desktop / Cowork / `claude.ai`
1. Open **Settings → Connectors** (or visit `claude.ai/customize/connectors`).
2. Search for the official **Wolfram** connector and click **Connect** (or click **Add custom connector** with Name `Wolfram` and URL `https://agenttools.wolfram.com/mcp`).
3. Recommended permissions: allow `WolframContext` and `WolframAlpha`; set `WolframLanguageEvaluator` to **Needs Approval**.

### Claude Code (CLI)
```bash
claude mcp add --transport http wolfram https://agenttools.wolfram.com/mcp
```
Verify inside Claude Code with `/mcp` (or from shell: `claude mcp list`).

### ChatGPT Desktop / Web
1. Open **Settings → Apps** (or the ChatGPT App Directory).
2. Find the official **Wolfram** app and click **Connect**.

### OpenAI Codex CLI / IDE Extension / Desktop App
Add the following table to `~/.codex/config.toml` (shared across Codex CLI, IDE extension, and ChatGPT Desktop App):
```toml
[mcp_servers.wolfram_cloud]
url = "https://agenttools.wolfram.com/mcp"
```
Verify with `codex mcp list` (or `/mcp` inside Codex TUI).

---

## When FeynALL Uses Tier B vs Tier A

| Task | Tier Used | Reason |
|---|---|---|
| FeynRules, FeynArts, FeynCalc, Kira/FIRE/Blade, SubTropica, AMFlow | **Tier A (`feynall`)** | Needs local/WSL2/SSH packages, files, and async compute |
| Checking built-in WL syntax (`Series`, `PolyLog`, `MeijerG`, `Export`) | **Tier B (`WolframContext`)** | Instant official Wolfram docs lookup |
| Quick PolyLog/MZV numerical checks (`N[PolyLog[3, 1/2], 30]`), `Gamma` expansions, rational algebra sanity checks while cluster is busy | **Tier B (`WolframLanguageEvaluator`)** | Stateless, fast (<60s), zero local kernel contention |
| Unpublished / proprietary Lagrangians or private research files | **Tier A ONLY** | Never send private/unpublished expressions to cloud endpoints without explicit user consent |
