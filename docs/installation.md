# FeynALL Installation Guide

FeynALL ships as a **single dual-platform repository** hosting the self-contained plugin at `plugins/feynall/` alongside both `.claude-plugin/marketplace.json` and `.agents/plugins/marketplace.json`.

## Prerequisites & Zero-Docker Smart Incremental Setup

No Docker is required. FeynALL includes native smart installers that **detect what is already installed on your machine and install only the missing pieces** (dry-run preview supported):

- **macOS / Linux**:
  ```bash
  bash scripts/setup_deps.sh --profile full --dry-run   # preview what is found vs missing
  bash scripts/setup_deps.sh --profile full --with-wl   # install only missing tools (fault-tolerant)
  ```
  > **macOS 26/27 (Apple Clang 21 / libc++ 21) note**: `polymake` and `mpsolve` are no longer in Homebrew core, and upstream `polymake 4.15` does not compile under Apple Clang 21 / libc++ 21. `setup_deps.sh` automatically builds `mpsolve` from source (`~/.local/bin/mpsolve`), builds HyperFLINT (`hyperflint-cli` + `hyperflint_librarylink` with Homebrew `libomp`/`mimalloc`/static `libflint.a`) and AMFlow `desolver` with Apple Clang + `libomp`, and never aborts if `polymake` is skipped. To build `polymake 4.15` natively on macOS 26/27 via Homebrew `gcc` or `llvm@19` (with automatic `support/configure.pl` `-iwithsysroot` & GCC 14 `lrs` patches):
  > ```bash
  > bash scripts/build_polymake_macos.sh --yes
  > ```
- **Windows 10/11 (PowerShell)**:
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\setup_deps.ps1 -Profile full -DryRun
  powershell -ExecutionPolicy Bypass -File scripts\setup_deps.ps1 -Profile full
  ```
- **Mathematica / Wolfram Packages Only** (`FeynArts`, `FeynCalc`, `FeynHelpers`, `FeynRules`, `SubTropica`, `AMFlow` — checks `$UserBaseDirectory/Applications`, skips existing packages, and falls back to `git clone` if Mathematica's `Import` hits proxy/503 errors):
  ```bash
  FEYNALL_WL_DRY_RUN=1 wolframscript -file scripts/install_wl_packages.wl dry-run
  wolframscript -file scripts/install_wl_packages.wl
  ```

Summary of underlying prerequisites (auto-detected by `env_doctor` and the scripts above):
1. **`uv`** (Python 3.10+ environment manager used to launch `feynall-mcp` cleanly with isolated dependencies; ~95 MB total with `.venv`).
2. **Mathematica / Wolfram Engine** (12.1 – 15.0+) locally and/or on a remote Linux SSH/Slurm server.
3. HEP tools as needed for your calculation stages (`FeynRules`, `FeynArts`, `FeynCalc 10.x`, `Kira`, `FIRE6/7`, `Blade`, `SubTropica` + `polymake` [+ optional `HyperFLINT`], `AMFlow 1.x/2.0`).

---

## 1. Claude Code (Terminal, IDE Extension, Desktop Code Tab)

### Via Marketplace (Recommended)
```bash
claude plugin marketplace add Guns160/FeynALL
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
args = ["run", "--directory", "/absolute/path/to/FeynALL/plugins/feynall/mcp_server", "feynall-mcp"]
enabled = true
```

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
