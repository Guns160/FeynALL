# FeynALL — Multi-Loop Feynman Diagram Automation Plugin for Antigravity, Codex & Claude

**English** | **[中文说明](#中文快速开始)**

FeynALL is an open-source, cross-platform AI agent plugin (**Google Antigravity**, **OpenAI Codex CLI & App**, **Claude Code**, **Claude Desktop Cowork**, and **Agent Plugins v1.0.0** hosts) that automates end-to-end multi-loop Feynman diagram calculations:

```text
FeynRules (.fr) -> FeynArts (diagrams) -> FeynCalc 10.x (algebra & GLI families)
  -> IBP Reduction (Kira / FIRE6-7 / Blade / LiteRed)
  -> SubTropica (analytic) + AMFlow 1.x/2.0 (30+ digit numeric cross-check)
  -> Verified LaTeX + Reproducible Mathematica (.wl / optional .nb)
```

Built for real theoretical physics workflows on **Windows 10/11** (including non-ASCII paths & transparent **WSL2** bridging for `polymake`/Kira/FIRE7), **macOS** (Apple Silicon `HyperFLINT` + automated Kira `arm64` arithmetic guard), and **Linux / remote SSH & Slurm HPC clusters**.

---

## Highlights

- **Single-Repo Dual-Platform Packaging**: Installs cleanly via marketplace in Claude Code, Claude Desktop Cowork, OpenAI Codex CLI/Desktop, and Agent Plugins v1.0.0 hosts (VS Code, Cursor, Copilot, Kiro, Antigravity) with zero manifest conflict and zero duplicate MCP servers.
- **Deterministic Convention Engine**: Automatically translates metrics, propagator signs, FeynCalc `SFAD` mass signs, SubTropica's universal $(-1)^{\sum_i \nu_i}$ sign theorem, AMFlow's $\overline{\text{MS}}$ $e^{L\gamma_E\epsilon}$ measure ratio, `epsorder = K + 2L + 2` headroom, and `"RecursionMode" -> "AMF"` physical-region guards.
- **3-Tier Wolfram MCP Cooperation**:
  - **Tier A (`feynall-mcp`, bundled local stdio)**: Works with **Mathematica 12.1 – 15+** via `wolframscript`, WSL2, and async SSH/Slurm jobs; generates standalone reproducible `.wl` scripts.
  - **Tier B (Wolfram Official Cloud MCP, user-connected)**: Fast stateless Wolfram Language doc lookup (`WolframContext`), PolyLog/MZV numerical evaluation, and algebra sanity checks while local kernels/clusters are busy.
  - **Tier C (Wolfram Official Local MCP `Wolfram/AgentTools`, optional Mathematica 15+)**: Interactive `.nb` notebook import/export (`ReadNotebook`/`WriteNotebook`), `CodeInspector`, and `TestReport`.
- **Published-Paper Benchmark Suite**: 5 curated published multi-loop benchmarks (including Diagram N11 / on-shell 2-loop sunrise, SubTropica `arXiv:2604.20954`, AMFlow `arXiv:2201.11669`, linear/eikonal HQET propagators `arXiv:2201.11636` & `arXiv:2509.18017`, and classic 2-loop heavy-quark QCD master integrals) verified to 30+ digits.
- **Phase 2 ≥ 10× Acceleration Engine (`18 MCP tools / 5 resources`)**: Built-in Alexey Pak canonicalizer + Lee scaleless-zero pruner, O(1) MI & read-only SubTropica library cache (**308×** faster lookup), persistent warm `polymake` daemon (**28.5×** uncached / **113.5×** cached, byte-identical), plus optional MIT forks [`Guns160/SubTropica`](https://github.com/Guns160/SubTropica/tree/feat/feynall-10x-accel) (**10.8×–17.8×** LR search & `serve-ndjson`, **172×** 6-gauge projective polytopes, 15/15 CTests) and [`Guns160/AMFlow`](https://github.com/Guns160/AMFlow/tree/feat/feynall-10x-accel) (**9.6×–21.9×** C++ `diffeq_solver`, **9.92×** 8-$\epsilon$ 12×12 2-loop transport at **177+ exact digits**). See [docs/roadmap-3x-speedup.md](docs/roadmap-3x-speedup.md).

---

## Quick Start

### Prerequisites (Zero Docker — Smart Incremental Auto-Install)
FeynALL requires **no Docker**. Run our smart incremental installer to auto-detect what is already installed on your machine and **install only what is missing**:
```bash
# macOS / Linux / WSL2 (preview first, then install missing pieces only)
./scripts/setup_deps.sh --dry-run
./scripts/setup_deps.sh --profile full --with-wl
```
```powershell
# Windows 10/11 PowerShell (auto-detects Mathematica & WSL2, installs missing pieces + polymake shim)
.\scripts\setup_deps.ps1 -DryRun
.\scripts\setup_deps.ps1 -Profile full -WithWL
```
*(Profiles: `minimal` = `uv` + MCP venv only [~95 MB]; `analytic` = + `polymake` + `Guns160/SubTropica`/`HyperFLINT`; `full` = + `Guns160/AMFlow` C++ `desolver` [~0.8–1.3 GB total on macOS/Linux/existing WSL2]. On **macOS 26/27 (Apple Clang 21 / libc++ 21)**, `setup_deps.sh` builds `mpsolve`, `HyperFLINT`, and `AMFlow desolver` cleanly without aborting on missing Homebrew `polymake`; run `./scripts/build_polymake_macos.sh --yes` to compile patched `polymake 4.15` via Homebrew GCC or `llvm@19`. Requires local Mathematica/Wolfram Engine 12.1–15+ or a remote Linux SSH/Slurm server.)*

### 1. Install in Claude Code (CLI / IDE / Desktop Code Tab)
```bash
claude plugin marketplace add Guns160/FeynALL
claude plugin install feynall@feynall-plugins
```
Or test directly from a local git clone:
```bash
git clone https://github.com/Guns160/FeynALL.git
claude --plugin-dir ./FeynALL/plugins/feynall
```

### 2. Install in Claude Desktop (Cowork)
- **Marketplace (recommended)**: Open **Customize → Plugins → Add → Add marketplace**, enter `https://github.com/Guns160/FeynALL`, and install **FeynALL**.
- **ZIP upload**: Download `feynall-claude-v*.zip` from [GitHub Releases](https://github.com/Guns160/FeynALL/releases), then select **Customize → Plugins → Add → Upload plugin**.
- *Note*: Local `stdio` MCP runs in Claude Code and local Cowork Desktop sessions (`claude.ai` web chat loads skills only).

### 3. Install in OpenAI Codex (CLI & ChatGPT Desktop App)
```bash
codex plugin marketplace add Guns160/FeynALL
codex plugin add feynall@feynall-plugins
```
Or enable per trusted project in `.codex/config.toml`:
```toml
[plugins."feynall@feynall-plugins"]
enabled = true
```
*(In ChatGPT Desktop App, restart after adding the marketplace and install **FeynALL** from **Plugins Directory**, or download `feynall-codex-v*.zip` from Releases.)*

### 4. Develop & Run Directly in Google Antigravity (plus One-Command Export)
FeynALL includes first-class **Antigravity** auto-discovery (`.agents/plugins.json`, `plugins/feynall/mcp_config.json`, `plugins/feynall/rules/AGENTS.md`, and shared `skills/`).
- **Clone & open in Antigravity**: Opening the repository auto-discovers `plugins/feynall/` via `.agents/plugins.json` (or download `feynall-antigravity-v*.zip` from Releases).
- **Global Antigravity MCP snippet** (for `~/.gemini/config/mcp_config.json`):
  ```bash
  python3 scripts/export_plugin.py --print-global-antigravity-mcp
  ```
- **Convert/export pristine per-platform bundles** (`Antigravity` → `Codex` / `Claude` + Cowork ZIP):
  ```bash
  python3 scripts/export_plugin.py --target all --out dist --verify --zip
  ```
  Outputs clean isolated bundles and ZIPs under `dist/antigravity/feynall-antigravity-v<version>.zip`, `dist/codex/feynall-codex-v<version>.zip`, and `dist/claude/feynall-claude-v<version>.zip`.

### 5. Connect Wolfram Official MCP (Recommended Companion)
FeynALL cooperates cleanly with Wolfram's official MCP servers without duplicating server registrations:
- **Wolfram Cloud MCP (free, no Mathematica 15 required)**: See [docs/wolfram-setup/wolfram-cloud-mcp.md](docs/wolfram-setup/wolfram-cloud-mcp.md)
  - Claude Code: `claude mcp add --transport http wolfram https://agenttools.wolfram.com/mcp`
  - Claude Desktop / ChatGPT App: Enable the official **Wolfram** connector/app.
- **Wolfram Local MCP (optional, Mathematica 15.0+)**: See [docs/wolfram-setup/wolfram-local-mcp.md](docs/wolfram-setup/wolfram-local-mcp.md)
- **Private lab zero-touch bundle (optional)**: See [docs/wolfram-setup/private-team-mcp.md](docs/wolfram-setup/private-team-mcp.md)

### 6. Run Doctor & Paper Benchmarks
In Antigravity, Claude, or Codex, run the `feynall-setup` skill (or ask *"Check my FeynALL environment"*). To run the offline test & published-paper benchmark verification suite locally:
```bash
uv run --project plugins/feynall/mcp_server pytest -v tests/
uv run --project plugins/feynall/mcp_server python benchmarks/run_benchmarks.py --mode offline
```

---

## Included Skills & MCP Surface

| Skill (`plugins/feynall/skills/`) | Role |
|---|---|
| `feynall-setup` | Cross-OS environment doctor, Windows WSL2 `polymake`/Kira shims, macOS `arm64` checks, SSH/Slurm profiles, Wolfram MCP setup |
| `feynall-run` | Master 6-stage orchestrator, JSON contracts, async job coordination, Wolfram Tier A/B/C routing |
| `feynrules-model` | `.fr` Lagrangian authoring, auxiliary external operator field $J(x)$ trick, `CheckHermiticity`, FeynArts export |
| `feynarts-feyncalc` | Topology filtering (`$ExcludeTopologies`), headless `Paint`, FeynCalc 10.x `FCFAConvert`, Dirac/color traces, `SFAD`/`GLI` families |
| `ibp-reduction` | Kira 3 (FireFly), FIRE6/7 (+LiteRed), and Blade IBP reduction over local / WSL2 / SSH / Slurm |
| `subtropica-analytic` | Analytic Feynman integrals via SubTropica (`STIntegrate`, `CenterDot`, `HyperFLINT`/`HyperIntica`, linear propagators) |
| `amflow-numeric` | High-precision numeric cross-checks via AMFlow 1.x/2.0 (`AMFlowInfo`, `epsorder` headroom, `"AMF"` vs `"FT"` guard) |
| `loop-verify-report` | Order-by-order `mpmath` verification, pole/weight/gauge audits, LaTeX & standalone Mathematica `.wl`/`.nb` export |

See [docs/installation.md](docs/installation.md), [docs/roadmap-3x-speedup.md](docs/roadmap-3x-speedup.md) (Phase 2 ≥ 3× speedup plan), and [benchmarks/README.md](benchmarks/README.md) for detailed platform, performance, and benchmark documentation.

---

<a id="中文快速开始"></a>
## 中文快速开始

**FeynALL** 是一款同时支持 **Claude Code / Claude Desktop Cowork** 与 **OpenAI Codex（App & CLI）** 的开源高能物理多圈费曼图自动化计算插件，覆盖完整六阶段闭环：

> **FeynRules**（拉氏量与复合算符外场技巧） → **FeynArts**（拓扑过滤与费曼图生成） → **FeynCalc 10.x**（狄拉克/色代数与积分族映射） → **IBP 约化**（Kira / FIRE6-7 / Blade / LiteRed） → **SubTropica**（解析求解）+ **AMFlow 1.x/2.0**（30+ 位高精度数值交叉验证） → **LaTeX 报告与可复现 Mathematica `.wl` 脚本**。

### 核心特性
- **Windows / macOS / Linux 集群全平台适配**：
  - **Windows（主力支持）**：自动处理中文路径（例如 `E:/SFQCDtoHQET/程序/...`，生成 7-bit ASCII `\:xxxx` 转义 `.wl` 脚本 + 纯 ASCII 临时目录隔离），并通过透明 **WSL2 桥接**支持 `polymake`、Kira、FIRE7（自动暂存至 WSL2 原生 ext4 避免 `/mnt/*` 9P 锁与性能陷阱）。
  - **macOS（Apple Silicon / Intel）**：自动识别 `/Applications/Wolfram.app`、Homebrew `polymake`、`HyperFLINT` 加速包，并内置 **Apple Silicon Kira 精度自检**（防止未打补丁的 Kira 3.1 `arm64` `long double` 静默算错系数）。
  - **远程 Linux SSH / Slurm 集群**：非阻塞异步任务管理（`submit_job` / `job_status` / `job_logs` / `job_fetch_outputs` / `job_cancel`），多小时 IBP/AMFlow 计算绝不阻塞对话。
- **与 Wolfram 官方 MCP 三层协同**：
  - **Tier A（本插件本地 `feynall-mcp`）**：兼容 Mathematica 12.1–15+，负责全部 HEP 软件包执行与可复现批处理。
  - **Tier B（Wolfram 官方 Cloud MCP）**：用户直接连接 `https://agenttools.wolfram.com/mcp`，用于 WL 语法查询、PolyLog/MZV 快速数值验算（绝不发送本地包或未公开模型）。
  - **Tier C（Wolfram 官方 Local MCP `Wolfram/AgentTools`，可选 Mathematica 15+）**：用于 `.nb` 笔记本读写（`ReadNotebook`/`WriteNotebook`）、代码检查与交互调试。

### 快速安装
- **Google Antigravity（推荐先在本端测试调优）**：克隆后打开仓库即通过 `.agents/plugins.json` 自动加载 `plugins/feynall/`；执行 `python3 scripts/export_plugin.py --target all --out dist --verify --zip` 可一键转换导出纯净的 Codex 与 Claude（含 Cowork ZIP）插件包。
- **Claude Code**：
  ```bash
  claude plugin marketplace add Guns160/FeynALL
  claude plugin install feynall@feynall-plugins
  ```
- **OpenAI Codex CLI / Desktop**：
  ```bash
  codex plugin marketplace add Guns160/FeynALL
  codex plugin add feynall@feynall-plugins
  ```
- **Claude Desktop Cowork**：在 **Customize → Plugins → Add → Add marketplace** 中填写 `https://github.com/Guns160/FeynALL`，或下载 Release 中的 `feynall-v*.zip` 通过 **Upload plugin** 导入。
- **连接 Wolfram 官方 Cloud MCP**（推荐）：
  - Claude Code：`claude mcp add --transport http wolfram https://agenttools.wolfram.com/mcp`
  - 详细配置见 [docs/wolfram-setup/wolfram-cloud-mcp.md](docs/wolfram-setup/wolfram-cloud-mcp.md) 与 [docs/installation.md](docs/installation.md)。

---

## Upstream Credits, Citations & License Boundary

**FeynALL** is an independent, MIT-licensed orchestration plugin that connects user-installed high-energy physics packages; it does **not** vendor upstream source code or replace upstream licenses. When publishing results computed through FeynALL, **always cite the upstream physics packages** you invoked (full BibTeX entries in [CITATIONS.bib](CITATIONS.bib)):

- **FeynRules** (`arXiv:1310.1921`) · **FeynArts** (`hep-ph/0012260`) · **FeynCalc 10** (`arXiv:2312.14089`, GPL-3.0) & **FeynHelpers** (`arXiv:1611.06793`)
- **Kira** (`arXiv:2008.06494`, GPL-3.0) · **FIRE** (`arXiv:2311.02370`, GPL-3.0) · **LiteRed** (`arXiv:1310.1145`) · **Blade** (`arXiv:2405.14621`)
- **SubTropica** ([github.com/SubTropica/SubTropica](https://github.com/SubTropica/SubTropica), `arXiv:2604.20954`, MIT)
- **AMFlow 1.0 / Linear / 2.0** ([gitlab.com/multiloop-pku/amflow](https://gitlab.com/multiloop-pku/amflow), `arXiv:2201.11669`, `arXiv:2201.11636`, `arXiv:2607.08477`, GPL-3.0)

*Phase 2 note*: Any future upstream source-level speedup work (targeting ≥ 3× faster analytic evaluation) will live in dedicated, license-respecting upstream forks (e.g. a proper GitHub fork of `SubTropica/SubTropica` suitable for upstream PRs, and a separate GPL-3.0 fork for AMFlow) rather than mixing upstream code into this MIT repository.

## License

MIT — see [LICENSE](LICENSE).
