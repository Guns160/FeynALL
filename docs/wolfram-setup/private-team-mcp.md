# Optional: Private Lab Fork with Bundled Wolfram Cloud MCP

The public FeynALL plugin keeps Wolfram Cloud MCP (`https://agenttools.wolfram.com/mcp`) user-connected to avoid duplicate server collisions, comply with Wolfram's personal-use Terms of Use, and pass OpenAI/Anthropic public directory domain-ownership checks.

If an **internal research group** maintains a private fork of FeynALL and wants zero-touch provisioning of both `feynall` (local stdio) and `wolfram-cloud` (Streamable HTTP) in a single plugin install, both Agent Plugins v1.0.0 (`mcp.json`) and Claude Code (`.mcp.json`) support mixed `stdio` + `streamable-http` manifests.

## Private Fork `plugins/feynall/mcp.json` (Agent Plugins v1.0.0 / Codex)
> **Important (Dec 2026 Codex compatibility)**: Omit `extensions` inside `wolfram-cloud` — Codex's Agent Plugins v1.0.0 parser drops HTTP server entries containing per-server `extensions` (`openai/codex#53658`).

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
  "mcpServers": {
    "feynall": {
      "type": "stdio",
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "${PLUGIN_ROOT}/mcp_server",
        "feynall-mcp"
      ],
      "cwd": "${PLUGIN_ROOT}",
      "env": {
        "FEYNALL_PLUGIN_ROOT": "${PLUGIN_ROOT}",
        "FEYNALL_DATA_DIR": "${PLUGIN_DATA}"
      }
    },
    "wolfram-cloud": {
      "type": "streamable-http",
      "url": "https://agenttools.wolfram.com/mcp"
    }
  }
}
```

## Private Fork `plugins/feynall/.mcp.json` (Claude Code / Cowork)
```json
{
  "mcpServers": {
    "feynall": {
      "type": "stdio",
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "${CLAUDE_PLUGIN_ROOT}/mcp_server",
        "feynall-mcp"
      ],
      "env": {
        "FEYNALL_PLUGIN_ROOT": "${CLAUDE_PLUGIN_ROOT}",
        "FEYNALL_DATA_DIR": "${CLAUDE_PLUGIN_DATA}",
        "FEYNALL_PROJECT_DIR": "${CLAUDE_PROJECT_DIR:-.}"
      }
    },
    "wolfram-cloud": {
      "type": "streamable-http",
      "url": "https://agenttools.wolfram.com/mcp"
    }
  }
}
```

> **Caution**: Do not enable this override if lab members also install the official Wolfram Claude Connector, ChatGPT Wolfram App, or Wolfram Local MCP (`Wolfram/AgentTools`), as doing so registers duplicate `WolframLanguageEvaluator` tools.
