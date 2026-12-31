# FeynALL

**End-to-End Multi-Loop Feynman Diagram Automation for AI Coding Agents**

**English** | **[中文说明](#中文说明)**

**FeynALL** is an open-source (`MIT`), cross-platform AI agent plugin and local MCP server (`feynall-mcp`) that automates multi-loop perturbative quantum field theory (QFT) calculations — from Lagrangian and process specification through diagram generation, symbolic algebra, integration-by-parts (IBP) reduction, and independent dual-backend analytic/numerical master-integral verification.

Every pipeline stage emits standalone, human-readable Wolfram Language (`.wl`) scripts and structured JSON contracts so physicists can inspect, audit, and reproduce every step directly in Mathematica or Wolfram Engine without depending on an AI host.

---

## Core Design Principles

- **Deterministic Convention & Normalization Engine**: Automated translation of metric signatures, `SFAD` mass signs, SubTropica's universal $(-1)^{\sum_i \nu_i}$ Form-2 sign contract (version-aware: external `(-1)^Total[a]` on `v1.2.x`, built-in `stPropagatorSignPhase` on `v2.0.0+`), 50k-leaf `Simplify` guard, AMFlow's $\overline{\text{MS}}$ $e^{L\gamma_E\epsilon}$ measure factor, safe `epsorder = K + 2L + 2` truncation headroom, and `"RecursionMode" -> "AMF"` guards for physical-region and linear/HQET propagators.
- **Independent Dual-Backend Verification**: Cross-checks analytic master integrals (**SubTropica**) against high-precision numerical evaluations (**AMFlow 2.0**) order-by-order in $\epsilon$ using sandboxed arbitrary-precision `mpmath` arithmetic, with strict pre-reduction dependency gates that eliminate silent false zeros.
- **Reproducible Scientific Artifacts**: Every calculation produces standalone `.wl` scripts, process-isolated job logs, checksummed JSON contracts, and LaTeX / Mathematica `.nb` verification summaries.
- **Built-in Acceleration + Optional Native Channel**: Ships an $O(1)$ Alexey Pak canonicalizer, Lee scaleless-zero pruner, SQLite MI cache, and persistent warm `polymake` daemon out of the box, with an optional `feynall-fast` fork channel for native C++ `HyperFLINT` and `desolver` speedups.

---

## End-to-End Architecture

```text
Lagrangian / Process Spec (.fr / JSON)
        │
        ▼
  Stage 1: FeynRules          Derive vertices, CheckHermiticity, export FeynArts model
        │
        ▼
  Stage 2: FeynArts           CreateTopologies, InsertFields, topology filters & diagrams
        │
        ▼
  Stage 3: FeynCalc 10.x      Dirac/color traces, SFAD/GLI family extraction, Pak deduplication
        │
        ▼
  Stage 4: IBP Reduction      Blade · Kira 2/3 · FIRE 6/7 · LiteRed  (local / WSL2 / SSH / Slurm)
        │
        ├───────────────────────────────────────────┐
        ▼                                           ▼
  Stage 5a: SubTropica (Analytic)             Stage 5b: AMFlow 2.0 (Numeric)
  Tropical subtraction & hyperlogarithms      Auxiliary mass flow (20–100+ digits)
        │                                           │
        └─────────────────────┬─────────────────────┘
                              ▼
  Stage 6: Verification       Sandboxed mpmath order-by-order cross-check, pole/gauge audits,
                              LaTeX & standalone reproducible Mathematica (.wl / .nb) report
```

### Three-Tier Wolfram MCP Cooperation

| Tier | Server / Runtime | Primary Role |
|---|---|---|
| **Tier A (Required)** | **`feynall-mcp`** (bundled local `stdio` MCP, 18 tools / 5 resources) | Executes local, WSL2, SSH, and Slurm Mathematica/Wolfram, IBP, SubTropica, and AMFlow jobs; enforces conventions, caches, and verification contracts. |
| **Tier B (Recommended)** | **Wolfram Official Cloud MCP** (user-connected remote HTTP) | Stateless Wolfram Language documentation lookup (`WolframContext`), PolyLog/MZV numerical checks, and rapid symbolic sanity checks while local kernels are busy. |
| **Tier C (Optional)** | **Wolfram Official Local MCP** (`Wolfram/AgentTools`, Mathematica 15+) | Interactive `.nb` notebook authoring and inspection (`ReadNotebook`/`WriteNotebook`), `CodeInspector`, and `TestReport`. |

### Hardened Local Execution (`feynall-mcp` Supervisor)

Local jobs run under a detached, hardened supervisor (`procs.py`, `runners/local.py`) with `VmRSS+VmSwap` (Linux) / `ri_phys_footprint` (macOS) memory-limit tracking, disk pre-flight and runtime free-space checks (`min_free_disk_gb`, default `0.5` GB), Wolfram `no_license_seat` exhaustion classification, `python3 -I` isolated supervisor execution with SHA-256 config verification, and safe `PATH` filtering (`filter_safe_path_env`, stripping workspace, active virtualenv, temp, and relative directories unless `FEYNALL_ALLOW_UNSAFE_LOCATIONS=1`). Local library lookups use pure-Python read-only `CNickelIndex` (`accel/cnickel.py`) with strict untrusted-data boundaries (symlink refusal, 4 MB/64 MB file caps, ANSI/control/bidi stripping, and `UNTRUSTED_DATA_NOTICE`).

---

## Platform & Client Support

### Operating Systems

| OS | Support Tier | Execution & Platform Capabilities |
|---|---|---|
| **Linux** (x86_64 / arm64) | **First-Class** | Native local execution and remote **SSH / Slurm** HPC cluster orchestration across Wolfram Engine / Mathematica, `polymake`, `Blade`, `Kira`, `FIRE`, `SubTropica`, and `AMFlow`; primary target for optional `feynall-fast` native builds. |
| **macOS** (Apple Silicon & Intel) | **Supported** | Native local execution with automated source builders for `polymake 4.15` ([`scripts/build_polymake_macos.sh`](scripts/build_polymake_macos.sh), supporting macOS 26/27 Apple Clang 21 via Homebrew `gcc`/`llvm@19`) and Apple Silicon `Blade` ([`scripts/build_amflow_blade_macos.sh`](scripts/build_amflow_blade_macos.sh)), automated `arm64` Kira arithmetic checks, and safe Apple Silicon `HyperFLINT` in-process LR isolation to `HyperIntica`. |
| **Windows 10/11** | **Supported** | Native `wolframscript` execution with automatic 7-bit ASCII `\:xxxx` escaping for non-ASCII file paths, plus transparent **WSL2** bridging for `polymake`, `Kira`, and `FIRE 7`. |

### AI Agent & MCP Clients

| Client | Packaging & Native Integration |
|---|---|
| **Google Antigravity** (IDE / Desktop / CLI) | Native `.agents/plugins.json`, `mcp_config.json`, `rules/AGENTS.md`, and `scripts/export_plugin.py --print-global-antigravity-mcp`. |
| **OpenAI Codex** (CLI / IDE / Desktop App) | `.agents/plugins/marketplace.json`, `.codex-plugin/plugin.json`, and Agent Plugins v1.0.0 `plugin.json` + `mcp.json`. |
| **Claude Code & Claude Desktop (Cowork)** | `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.mcp.json`, `agents/convention-auditor.md`, and uploadable Cowork ZIP. |
| **Agent Plugins v1.0.0 Hosts** (VS Code, Cursor, GitHub Copilot, Kiro) | Schema-validated `plugins/feynall/plugin.json` and `plugins/feynall/mcp.json`. |

---

## 5-Minute Quickstart

### 1. Install the Plugin

- **Claude Code**:
  ```bash
  claude plugin marketplace add Guns160/FeynALL
  claude plugin install feynall@feynall-plugins

  # Lightweight sparse checkout (manifest + plugin only)
  claude plugin marketplace add Guns160/FeynALL --sparse .claude-plugin plugins/feynall
  claude plugin install feynall@feynall-plugins
  ```
- **Claude Desktop (Cowork)**: Open **Customize → Plugins → Add → Add marketplace**, enter `https://github.com/Guns160/FeynALL`, and install **FeynALL** (or upload `feynall-claude-v<version>.zip` from [GitHub Releases](https://github.com/Guns160/FeynALL/releases)).
- **OpenAI Codex (CLI & Desktop App)**:
  ```bash
  codex plugin marketplace add Guns160/FeynALL
  codex plugin add feynall@feynall-plugins
  ```
- **Google Antigravity**: Clone and open this repository for automatic discovery via `.agents/plugins.json`, or register `feynall-mcp` globally:
  ```bash
  git clone https://github.com/Guns160/FeynALL.git
  cd FeynALL
  python3 scripts/export_plugin.py --print-global-antigravity-mcp
  ```
- **Export Platform-Isolated Bundles** (Antigravity / Codex / Claude ZIPs):
  ```bash
  python3 scripts/export_plugin.py --target all --out dist --verify --zip
  ```

### 2. Install External Dependencies (Zero Docker, Smart Incremental)

The installers detect already-installed tools on your machine and install only missing components:

```bash
# Linux / macOS / WSL2: preview first, then install missing tools & WL packages
bash scripts/setup_deps.sh --profile full --dry-run
bash scripts/setup_deps.sh --profile full --with-wl

# Mathematica / Wolfram packages only (FeynRules, FeynArts, FeynCalc, FeynHelpers, SubTropica, AMFlow)
wolframscript -file scripts/install_wl_packages.wl
```

On Windows 10/11 (PowerShell):
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_deps.ps1 -Profile full -DryRun
powershell -ExecutionPolicy Bypass -File scripts\setup_deps.ps1 -Profile full
```

Available profiles: `minimal` (`uv` + `feynall-mcp`), `analytic` (+ `polymake` + optional `HyperFLINT`), `numeric` (+ `mpsolve` + optional AMFlow C++ `desolver`), and `full` (all stages). On macOS 26/27 (Apple Clang 21), use `bash scripts/build_polymake_macos.sh --yes` for `polymake 4.15` and `bash scripts/build_amflow_blade_macos.sh` for Apple Silicon `Blade`.

### 3. Verify Environment & Run Offline Tests

In your AI host, invoke the onboarding skill (`feynall-setup`, `/feynall:feynall-setup`, or `$feynall-setup`) to run `env_doctor` and configure `~/.feynall/profiles.yaml`. You can also verify the test and benchmark suites directly from the terminal without Mathematica:

```bash
# Manifest, protocol, convention, accelerator, and regression tests
uv run --project plugins/feynall/mcp_server pytest -v tests/

# Offline 50-digit verification of all 5 published-paper benchmark contracts
uv run --project plugins/feynall/mcp_server python benchmarks/run_benchmarks.py --mode offline
```

### 4. Optional: Connect Wolfram Official Cloud MCP

```bash
claude mcp add --transport http wolfram https://agenttools.wolfram.com/mcp
```

See [docs/wolfram-setup/wolfram-cloud-mcp.md](docs/wolfram-setup/wolfram-cloud-mcp.md) and [docs/wolfram-setup/wolfram-local-mcp.md](docs/wolfram-setup/wolfram-local-mcp.md) for Codex, Antigravity, Cowork, and Mathematica 15+ setup details.

---

## Included Skills & Engine Channels

### Eight Portable Skills (`plugins/feynall/skills/`)

| Skill | Responsibility |
|---|---|
| `feynall-setup` | OS/WSL2/macOS/SSH/Slurm `env_doctor`, profile configuration, and companion Wolfram MCP setup |
| `feynall-run` | Master 6-stage orchestrator, backend routing, and convention auditing |
| `feynrules-model` | `.fr` model authoring, auxiliary-field operator insertion, and `CheckHermiticity` |
| `feynarts-feyncalc` | Diagram generation, topology filtering, Dirac/color traces, and `SFAD`/`GLI` family extraction |
| `ibp-reduction` | Kira 2/3 YAML, FIRE 6/7, Blade, and LiteRed reduction job generation and verification |
| `subtropica-analytic` | Tropical subtraction (`"Subtraction" -> Automatic \| "Damped" \| "Undamped"`), `$STLastRoute`, `STAssembleNumeric`, linear/eikonal propagators, version-aware Form-2 sign guard (`v1.2.x` external `(-1)^Total[a]` vs `v2.0.0+` built-in `stPropagatorSignPhase`), and 50k-leaf `Simplify` guard |
| `amflow-numeric` | High-precision numerical evaluation via AMFlow 1.x/2.0 (`epsorder` headroom, `"AMF"` vs. `"FT"` guard) |
| `loop-verify-report` | Order-by-order `mpmath` verification, pole/weight/gauge audits, and LaTeX / `.wl` / `.nb` reporting |

### Default Bundled Engines (`1.0×`) vs. Optional `feynall-fast` Channel (`10×–170×`)

| Channel | Engine Configuration | Measured Performance & Scope |
|---|---|---|
| **Default Bundled (`1.0×` baseline)** | Source-only MIT **SubTropica 2.0.0** (`patch_version: 4`, 9 MIT source/metadata files; `arXiv:2604.20954` + `arXiv:2612.17265`) + **AMFlow 2.0** (`"DESolver" -> "MMA"`) in `plugins/feynall/engines/`, plus FeynALL's built-in MCP acceleration layer (`pak_canon`, read-only `CNickelIndex` SQLite cache, warm `polymake` daemon) and hardened `feynall-mcp` supervisor. | Portable across Linux, macOS, and Windows with zero prebuilt binaries. Built-in MCP cache (`308×` library lookup) and warm `polymake` daemon (`28.5×` uncached / `113.5×` cached) work out of the box. Includes `"Subtraction" -> Automatic \| "Damped" \| "Undamped"`, `$STLastRoute`, `STAssembleNumeric`, built-in `stPropagatorSignPhase` Form-2 sign fix with auto `v1.2.x`/`v2.0.0+` detection, and 50k-leaf `Simplify` guard. Retains the `MacOSX-ARM64` `1.2.16` `stIsolateHFLRQ` helper for backward safety while `subtropica_eval.wl.j2` guards Apple Silicon LR search to `HyperIntica` when `use_hyperflint` is unset. |
| **Optional `feynall-fast` (`10×–170×`)** | Separate MIT forks [`Guns160/SubTropica@feat/feynall-10x-accel`](https://github.com/Guns160/SubTropica/tree/feat/feynall-10x-accel) + locally compiled native `HyperFLINT`, and [`Guns160/AMFlow@feat/feynall-10x-accel`](https://github.com/Guns160/AMFlow/tree/feat/feynall-10x-accel) + locally compiled native C++ `desolver`. | Measured on 4-core Linux x86_64: **10.8×–17.8×** `HyperFLINT` LR search & `serve-ndjson`, **172×** 6-gauge projective polytopes (15/15 CTests), and **9.6×–21.9×** C++ `desolver` (**9.92×** 8-$\epsilon$ 12×12 2-loop transport at **177+ exact digits**). See [docs/roadmap-3x-speedup.md](docs/roadmap-3x-speedup.md). |

---

## Published-Paper & Live Verification Matrix

### Published-Paper Benchmark Suite (`benchmarks/papers/`)

| # | Benchmark | Published Reference | Loop / Kinematic Regime | Verified Precision & Scope |
|---|---|---|---|---|
| 1 | [`01_shape_qcd_n11`](benchmarks/papers/01_shape_qcd_n11/benchmark.json) | Davydychev & Kalmykov (`hep-th/0012189`); Fleischer & Kalmykov (`hep-ph/9910223`) | 2-loop on-shell ($p^2 = m_b^2$), 7-prop family with linear ISPs | **35 digits** ($\epsilon^{-2}\dots\epsilon^{1}$), full 6-stage & sign/IBP assembly |
| 2 | [`02_subtropica_paper`](benchmarks/papers/02_subtropica_paper/benchmark.json) | Giroux, Mizera, Salvatori (`arXiv:2604.20954`); Usyukina & Davydychev (`PLB 298`) | 2-loop Euclidean 3-point ladder $\Phi^{(2)}(z,\bar{z})$ & 1-loop tensor tadpole | **35 digits** ($\epsilon^{0}$ and $\epsilon^{-1}\dots\epsilon^{2}$) |
| 3 | [`03_amflow_doublebox`](benchmarks/papers/03_amflow_doublebox/benchmark.json) | Liu & Ma (`arXiv:2201.11669`, CPC 283 (2023) 108565, Eqs. 7–8, 48–52) | 1-loop timelike ($p^2=1$) & 2-loop physical $t\bar{t}$ double-box | **30 digits** (Eq. 8) & **19–20 digits** verbatim (Eq. 52) |
| 4 | [`04_linear_propagator_hqet`](benchmarks/papers/04_linear_propagator_hqet/benchmark.json) | Liu & Ma (`arXiv:2201.11636`, PRD 105); Gardi & Zhu (`arXiv:2509.18017`, App. D) | 1-loop spacelike gauge link ($n^2=-1$) & 2-loop eikonal HQET `J9` | **14–16 digits** verbatim / 50-digit closed form (1-loop); dedicated 2-loop `J9` fixed-point check via `verify_j9.py` |
| 5 | [`05_classic_2loop_qcd`](benchmarks/papers/05_classic_2loop_qcd/benchmark.json) | Gehrmann, Huber, Maître (`hep-ph/0507061`, PLB 622 (2005) 295) | 2-loop Euclidean ($q^2=-1$) form factors ($A_4$ & non-planar $A_6$) | **35 digits** ($\epsilon^{-4}\dots\epsilon^{1}$) |

### Live Multi-Loop Validation Cases (`benchmarks/live_cases/`)

Four end-to-end two-loop physics validation cases exercise FeynRules → FeynArts → FeynCalc → reduction/assembly with paired SubTropica + AMFlow/Blade master scripts (`benchmarks/live_cases/verify.py`):
- **`mass`**: Single-heavy-flavor QCD pole-to-$\overline{\text{MS}}$ mass relation (1- and 2-loop).
- **`higgs`**: Heavy-top-induced $H \to \gamma\gamma$ amplitude through two loops ($F_0, F_1$ low-energy expansion).
- **`magnetic`**: Two-flavor QED on-shell anomalous magnetic moment through two loops.
- **`vector`**: Heavy-quark vector-current first moment $\Pi(q^2)-\Pi(0)$ through two loops.

### Independent Blind Published-Paper Reproductions

Summary of **50** published multi-loop calculations independently reproduced end-to-end in isolated, zero-leak fresh-context runs using **`gemini-flash-worker-agy` (Gemini on Google Antigravity)** with FeynALL's bundled MIT engines and Wolfram Engine 14.3 (no literature citations, equations, or ground-truth values were provided to the agent).

| # | Calculation | Loops | Published Paper | Model | Status |
|---:|---|:---:|---|---|:---:|
| 1 | Rho-Meson Vector Current OPE: Perturbative QCD (1-, 2-, 3-Loop) and Dimension-4 Condensates | 1,2,3 | K. G. Chetyrkin et al. (1979), Phys. Lett. B 85 (1979) 277-279 (10.1016/0370-2693(79)90596-3) | `gemini-flash-worker-agy` | PASS |
| 2 | QED Electron Anomalous Magnetic Moment a_e = (g_e - 2)/2 at 1-Loop and 2-Loop | 1,2 | J. Schwinger (1948), Phys. Rev. 73 (1948) 416-417 (10.1103/PhysRev.73.416) | `gemini-flash-worker-agy` | PASS |
| 3 | QCD Heavy-Quark On-Shell to MSbar Mass Relation at 1-Loop and 2-Loop | 1,2 | R. Tarrach (1981), Nucl. Phys. B 183 (1981) 384-396 (10.1016/0550-3213(81)90140-1) | `gemini-flash-worker-agy` | PASS |
| 4 | Heavy-Quark Induced H -> gamma gamma Matching at 1-Loop and 2-Loop QCD | 1,2 | H. Zheng, D. Wu (1990), Phys. Rev. D 42 (1990) 3760-3763 (10.1103/PhysRevD.42.3760) | `gemini-flash-worker-agy` | PASS |
| 5 | Two-Loop HQET Linear-Propagator Soft-AD Master Integral J9 (eps^-4 .. eps^-1) | 2 | E. Gardi, Z. Zhu (2025), arXiv:2509.18017 [hep-ph] | `gemini-flash-worker-agy` | PASS |
| 6 | QCD Beta Function at 1-Loop and 2-Loop in MSbar | 1,2 | D. J. Gross, F. Wilczek (1973), Phys. Rev. Lett. 30 (1973) 1343-1346; H. D. Politzer (1973), Phys. Rev. Lett. 30 (1973) 1346-1349; W. E. Caswell (1974), Phys. Rev. Lett. 33 (1974) 244-246 | `gemini-flash-worker-agy` | PASS |
| 7 | QCD Quark Mass Anomalous Dimension at 1-Loop and 2-Loop in MSbar | 1,2 | R. Tarrach (1981), Nucl. Phys. B 183 (1981) 384-396 (10.1016/0550-3213(81)90140-1) | `gemini-flash-worker-agy` | PASS |
| 8 | Real Scalar phi^4 Beta Function (1-, 2-, 3-Loop) and Field Anomalous Dimension (2-, 3-Loop) in MSbar | 1,2,3 | E. Brezin et al. (1973), Phys. Rev. D 8 (1973) 434-440 (10.1103/PhysRevD.8.434) | `gemini-flash-worker-agy` | PASS |
| 9 | Heavy-Top EFT Higgs-Gluon-Gluon Matching Coefficient C1 at 1-Loop and 2-Loop QCD | 1,2 | T. Inami et al. (1983), Z. Phys. C 18 (1983) 69-80; K. G. Chetyrkin et al. (1998), Nucl. Phys. B 510 (1998) 61-87 (arXiv:hep-ph/9708255) | `gemini-flash-worker-agy` | PASS |
| 10 | Massive Heavy-Quark Vector Current Vacuum Polarization Low-q^2 Moments at 1-Loop and 2-Loop QCD | 1,2 | K. G. Chetyrkin et al. (1996), Nucl. Phys. B 482 (1996) 213-240 (arXiv:hep-ph/9606230 / 10.1016/S0550-3213(96)00534-2) | `gemini-flash-worker-agy` | PASS |
| 11 | One-Loop Massive Tadpole Integral I1(1) at m = 1 (eps^-1 .. eps^2) | 1 | G. 't Hooft, M. Veltman (1979), Nucl. Phys. B 153 (1979) 365-401 (10.1016/0550-3213(79)90605-9) | `gemini-flash-worker-agy` | PASS |
| 12 | One-Loop Massless Bubble Integral I2(1,1) at p^2 = -1 (eps^-1 .. eps^2) | 1 | G. 't Hooft, M. Veltman (1979), Nucl. Phys. B 153 (1979) 365-401 (10.1016/0550-3213(79)90605-9) | `gemini-flash-worker-agy` | PASS |
| 13 | One-Loop Equal-Mass Bubble Integral I2(1,1) at m = 1, p^2 = -1 (eps^-1 .. eps^1) | 1 | G. 't Hooft, M. Veltman (1979), Nucl. Phys. B 153 (1979) 365-401 (10.1016/0550-3213(79)90605-9) | `gemini-flash-worker-agy` | PASS |
| 14 | One-Loop Equal-Mass Bubble Integral I2(1,1) at Threshold p^2 = 4 m^2 (eps^-1 .. eps^2) | 1 | G. 't Hooft, M. Veltman (1979), Nucl. Phys. B 153 (1979) 365-401 (10.1016/0550-3213(79)90605-9) | `gemini-flash-worker-agy` | PASS |
| 15 | One-Loop Unequal-Mass Bubble Integral I2(1,1) at m1 = 1, m2 = 2, p^2 = -1 (eps^-1 .. eps^0) | 1 | G. 't Hooft, M. Veltman (1979), Nucl. Phys. B 153 (1979) 365-401 (10.1016/0550-3213(79)90605-9) | `gemini-flash-worker-agy` | PASS |
| 16 | One-Loop Massless One-Off-Shell Triangle I3(1,1,1) at p3^2 = -1 (eps^-2 .. eps^1) | 1 | G. 't Hooft, M. Veltman (1979), Nucl. Phys. B 153 (1979) 365-401 (10.1016/0550-3213(79)90605-9) | `gemini-flash-worker-agy` | PASS |
| 17 | One-Loop Equal-Mass Triangle Integral I3(1,1,1) at m = 1, p1^2 = p2^2 = 0, p3^2 = -1 (eps^0 .. eps^1) | 1 | G. 't Hooft, M. Veltman (1979), Nucl. Phys. B 153 (1979) 365-401 (10.1016/0550-3213(79)90605-9) | `gemini-flash-worker-agy` | PASS |
| 18 | One-Loop Massless On-Shell Box Integral I4(1,1,1,1) at s = -1, t = -2 (eps^-2 .. eps^0) | 1 | Z. Bern et al. (1994), Nucl. Phys. B 412 (1994) 751-816 (arXiv:hep-ph/9306240 / 10.1016/0550-3213(94)90398-0) | `gemini-flash-worker-agy` | PASS |
| 19 | Two-Loop Equal-Mass Vacuum Integral V(1,1,1) at m = 1 (eps^-2 .. eps^0) | 2 | A. I. Davydychev, J. B. Tausk (1993), Nucl. Phys. B 397 (1993) 123-142 (10.1016/0550-3213(93)90338-P) | `gemini-flash-worker-agy` | PASS |
| 20 | Two-Loop Vacuum Integral V(1,1,1; m,m,0) at m = 1 (eps^-2 .. eps^1) | 2 | A. I. Davydychev, J. B. Tausk (1993), Nucl. Phys. B 397 (1993) 123-142 (10.1016/0550-3213(93)90338-P) | `gemini-flash-worker-agy` | PASS |
| 21 | Two-Loop Vacuum Integral V(1,1,1; m,0,0) at m = 1 (eps^-2 .. eps^1) | 2 | A. I. Davydychev, J. B. Tausk (1993), Nucl. Phys. B 397 (1993) 123-142 (10.1016/0550-3213(93)90338-P) | `gemini-flash-worker-agy` | PASS |
| 22 | Two-Loop Unequal-Mass Vacuum Integral V(1,1,1; 1,1,2) (eps^-2 .. eps^0) | 2 | A. I. Davydychev, J. B. Tausk (1993), Nucl. Phys. B 397 (1993) 123-142 (10.1016/0550-3213(93)90338-P) | `gemini-flash-worker-agy` | PASS |
| 23 | Two-Loop On-Shell Sunset Integral S(1,1,1; m,0,0) at p^2 = m^2 = 1 (eps^-2 .. eps^0) | 2 | D. J. Broadhurst et al. (1993), Z. Phys. C 60 (1993) 287-302 (arXiv:hep-ph/9304303 / 10.1007/BF01474625) | `gemini-flash-worker-agy` | PASS |
| 24 | Two-Loop On-Shell Equal-Mass Sunset Integral S(1,1,1; m,m,m) at p^2 = m^2 = 1 (eps^-2 .. eps^0) | 2 | D. J. Broadhurst et al. (1993), Z. Phys. C 60 (1993) 287-302 (arXiv:hep-ph/9304303 / 10.1007/BF01474625) | `gemini-flash-worker-agy` | PASS |
| 25 | Two-Loop On-Shell Five-Propagator Integral F(1,1,1,1,1) at p^2 = m^2 = 1 (eps^-1 .. eps^1) | 2 | J. Fleischer et al. (1999), Phys. Lett. B 462 (1999) 169-177 (arXiv:hep-ph/9905249 / 10.1016/S0370-2693(99)00892-8) | `gemini-flash-worker-agy` | PASS |
| 26 | Two-Loop On-Shell Five-Propagator Master Integral M(0,m,m,0,m) at p^2 = m^2 = 1 (eps^-1 .. eps^0) | 2 | J. Fleischer et al. (1999), Phys. Lett. B 462 (1999) 169-177 (arXiv:hep-ph/9905249 / 10.1016/S0370-2693(99)00892-8) | `gemini-flash-worker-agy` | PASS |
| 27 | Two-Loop Equal-Mass Sunset Integral S(1,1,1; m,m,m) at Euclidean p^2 = -1 (eps^-2 .. eps^0) | 2 | D. J. Broadhurst et al. (1993), Z. Phys. C 60 (1993) 287-302 (arXiv:hep-ph/9304303 / 10.1007/BF01474625) | `gemini-flash-worker-agy` | PASS |
| 28 | Two-Loop Equal-Mass Zero-Momentum Sunset Integral I(2,1,1) at m = 1 (eps^-2 .. eps^0) | 2 | A. I. Davydychev, J. B. Tausk (1993), Nucl. Phys. B 397 (1993) 123-142 (10.1016/0550-3213(93)90338-P) | `gemini-flash-worker-agy` | PASS |
| 29 | Two-Loop Massless Sunrise Integral S(1,1,1; 0,0,0) at p^2 = -1 (eps^-1 .. eps^2) | 2 | K. G. Chetyrkin, F. V. Tkachov (1981), Nucl. Phys. B 192 (1981) 159-204 (10.1016/0550-3213(81)90199-1) | `gemini-flash-worker-agy` | PASS |
| 30 | Two-Loop Massless Kite Master Integral T1(1,1,1,1,1) at p^2 = -1 (eps^0 .. eps^2) | 2 | K. G. Chetyrkin, F. V. Tkachov (1981), Nucl. Phys. B 192 (1981) 159-204 (10.1016/0550-3213(81)90199-1) | `gemini-flash-worker-agy` | PASS |
| 31 | Two-Loop Massless Double-Bubble (Spectacle) Two-Point Integral (eps^-2 .. eps^2) | 2 | K. G. Chetyrkin, F. V. Tkachov (1981), Nucl. Phys. B 192 (1981) 159-204 (10.1016/0550-3213(81)90199-1) | `gemini-flash-worker-agy` | PASS |
| 32 | Two-Loop Planar Massless One-Off-Shell Triangle Integral (eps^-4 .. eps^0) | 2 | R. J. Gonsalves (1983), Phys. Rev. D 28 (1983) 1542-1549 (10.1103/PhysRevD.28.1542) | `gemini-flash-worker-agy` | PASS |
| 33 | Two-Loop Nonplanar Crossed Massless One-Off-Shell Triangle Integral (eps^-4 .. eps^0) | 2 | R. J. Gonsalves (1983), Phys. Rev. D 28 (1983) 1542-1549 (10.1103/PhysRevD.28.1542) | `gemini-flash-worker-agy` | PASS |
| 34 | Two-Loop One-Mass Sunrise Two-Point Integral at Euclidean Point (eps^-2 .. eps^0) | 2 | D. J. Broadhurst et al. (1993), Z. Phys. C 60 (1993) 287-302 (arXiv:hep-ph/9304303 / 10.1007/BF01474625) | `gemini-flash-worker-agy` | PASS |
| 35 | Two-Loop Two-Mass Kite Two-Point Integral at Euclidean Point (eps^0) | 2 | D. J. Broadhurst (1992), Z. Phys. C 54 (1992) 599-606 (10.1007/BF01559486) | `gemini-flash-worker-agy` | PASS |
| 36 | Two-Loop Planar Massless On-Shell Double-Box Four-Point Integral (eps^-4 .. eps^0) | 2 | V. A. Smirnov (1999), Phys. Lett. B 460 (1999) 397-404 (arXiv:hep-ph/9905323 / 10.1016/S0370-2693(99)00777-7) | `gemini-flash-worker-agy` | PASS |
| 37 | Two-Loop Massless Five-Propagator Four-Point Integral at s = t = -1 (eps^-2 .. eps^0) | 2 | J. M. Henn (2013), Phys. Rev. Lett. 110 (2013) 251601 (arXiv:1304.1806 / 10.1103/PhysRevLett.110.251601) | `gemini-flash-worker-agy` | PASS |
| 38 | Two-Loop Massless-External Triangle with Massive Internal Bubble (eps^-3 .. eps^0) | 2 | U. Aglietti, R. Bonciani (2003), Nucl. Phys. B 668 (2003) 3-76 (arXiv:hep-ph/0304028 / 10.1016/j.nuclphysb.2003.07.004) | `gemini-flash-worker-agy` | PASS |
| 39 | Three-Loop Massless Four-Propagator Banana Two-Point Integral (eps^-2 .. eps^2) | 3 | K. G. Chetyrkin, F. V. Tkachov (1981), Nucl. Phys. B 192 (1981) 159-204 (10.1016/0550-3213(81)90199-1) | `gemini-flash-worker-agy` | PASS |
| 40 | Three-Loop Massless K4 Wheel Two-Point Integral (eps^-2 .. eps^-1) | 3 | K. G. Chetyrkin, F. V. Tkachov (1981), Nucl. Phys. B 192 (1981) 159-204 (10.1016/0550-3213(81)90199-1) | `gemini-flash-worker-agy` | PASS |
| 41 | Three-Loop Massless Planar Ladder Two-Point Integral (eps^0) | 3 | K. G. Chetyrkin, F. V. Tkachov (1981), Nucl. Phys. B 192 (1981) 159-204 (10.1016/0550-3213(81)90199-1) | `gemini-flash-worker-agy` | PASS |
| 42 | Three-Loop Massless Nonplanar Two-Point Integral (eps^0) | 3 | K. G. Chetyrkin, F. V. Tkachov (1981), Nucl. Phys. B 192 (1981) 159-204 (10.1016/0550-3213(81)90199-1) | `gemini-flash-worker-agy` | PASS |
| 43 | Three-Loop Vacuum Basketball Integral with One Massive and Three Massless Lines (eps^-2 .. eps^1) | 3 | D. J. Broadhurst (1992), Z. Phys. C 54 (1992) 599-606 (10.1007/BF01559486) | `gemini-flash-worker-agy` | PASS |
| 44 | Three-Loop Vacuum Basketball Integral with Two Massive and Two Massless Lines (eps^-3 .. eps^0) | 3 | D. J. Broadhurst (1992), Z. Phys. C 54 (1992) 599-606 (10.1007/BF01559486) | `gemini-flash-worker-agy` | PASS |
| 45 | Three-Loop Vacuum Basketball Integral with Three Massive and One Massless Line (eps^-3 .. eps^0) | 3 | D. J. Broadhurst (1992), Z. Phys. C 54 (1992) 599-606 (10.1007/BF01559486) | `gemini-flash-worker-agy` | PASS |
| 46 | One-Loop HQET Heavy-Light Propagator Integral (eps^-1 .. eps^2) | 1 | D. J. Broadhurst, A. G. Grozin (1991), Phys. Lett. B 267 (1991) 105-110 (arXiv:hep-ph/9908362 / 10.1016/0370-2693(91)90532-U) | `gemini-flash-worker-agy` | PASS |
| 47 | One-Loop HQET Massive-Quark Static Propagator Integral (eps^-1 .. eps^2) | 1 | D. J. Broadhurst, A. G. Grozin (1991), Phys. Lett. B 267 (1991) 105-110 (arXiv:hep-ph/9908362 / 10.1016/0370-2693(91)90532-U) | `gemini-flash-worker-agy` | PASS |
| 48 | Two-Loop HQET Massless-Bubble-Inserted Propagator Integral (eps^-2 .. eps^1) | 2 | D. J. Broadhurst, A. G. Grozin (1991), Phys. Lett. B 267 (1991) 105-110 (arXiv:hep-ph/9908362 / 10.1016/0370-2693(91)90532-U) | `gemini-flash-worker-agy` | PASS |
| 49 | Two-Loop HQET Five-Propagator Integral (eps^-2 .. eps^1) | 2 | D. J. Broadhurst, A. G. Grozin (1991), Phys. Lett. B 267 (1991) 105-110 (arXiv:hep-ph/9908362 / 10.1016/0370-2693(91)90532-U) | `gemini-flash-worker-agy` | PASS |
| 50 | One-Loop Timelike Cusp-Angle Integral at cosh(theta) = 5/4 (eps^-1 .. eps^1) | 1 | G. P. Korchemsky, A. V. Radyushkin (1987), Nucl. Phys. B 283 (1987) 342-364 (10.1016/0550-3213(87)90277-X) | `gemini-flash-worker-agy` | PASS |

### Controlled 4-Arm Ablation Study & Pure Compute-Kernel Microbenchmark

Pre-registered 10-task stratified ablation (`5 strata × 2 tasks` spanning 1/2/3-loop QFT amplitudes, 1/2/3-loop integrals, and 2-loop HQET; model `gemini-flash-worker-agy`). Arms `A0`, `A1`, and `A3` were evaluated under strict **1-shot Pass@1** (zero retries, zero post-hoc fixes); `A2` is imported from the Phase 2 bundled `1.0×` (SubTropica `1.2.16`) baseline, while `A3` runs upgraded SubTropica `2.0.0` + `feynall-fast` (`HyperFLINT v2.0.0` LibraryLink + AMFlow 2.0 C++ `desolver`/`link` + Blade).

| Arm | Configuration | Physics Accuracy | Full 3-Pillar | Silent Error Rate | Avg Digits | Min Digits | Mean Compute (s) | Mean E2E (s) | E2E vs `A2` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `A0` | Bare LLM + Wolfram Engine (No FeynALL) | 9/10 (90.0%) | 2/10 (20.0%) | 1/10 (10.0%) | 48.85 | 0.00 | 298.11 | 1357.94 | — |
| `A1` | FeynALL Single-Backend (No Verifier / Cross-Check) | 9/10 (90.0%) | 3/10 (30.0%) | 1/10 (10.0%) | 44.86 | 0.00 | 392.82 | 1694.25 | — |
| `A2` | Full FeynALL Default Bundled (`1.0×`, Dual-Backend + Verifier) | **10/10 (100.0%)** | **10/10 (100.0%)** | **0/10 (0.0%)** | 41.77 | 34.48 | — | 10180.00 | `1.00×` |
| `A3` | Full FeynALL Accelerated (`feynall-fast`, Dual-Backend + Verifier) | **10/10 (100.0%)** | 7/10 (70.0%)\* | **0/10 (0.0%)** | 45.81 | 28.03 | 439.22 | 4442.71 | **`2.29×`** |

\*In `A3`, all 10/10 tasks passed physics accuracy (28–51+ matched digits, 0 silent errors); the 3 strict 3-pillar flags were `schema_or_evidence` checks on small auxiliary `.wl` scripts under the zero-retry protocol. Without the dual-backend verifier, both `A0` (3-loop $\rho$-meson OPE) and `A1` (unsimplified `Hlog` on 1-loop massive triangle) suffered silent errors (`10%`), whereas full FeynALL (`A2`, `A3`) eliminated silent errors completely (`0%`).

**Solo Pure Compute-Kernel Microbenchmark** (isolated single-process runs, `NThread=1`, zero concurrency, **55.0 exact digits** across all 9 pairs):

| Benchmark | Engine Comparison (`1.0×` Bundled vs `feynall-fast`) | Baseline (s) | Fast (s) | Speedup | Matched Digits |
|---|---|---:|---:|---:|---:|
| 1L massless box $I_4(1,1,1,1)$ | SubTropica 2.0.0 (`HyperIntica` Damped vs `HyperFLINT v2` LL Auto) | 9.30 | 12.52 | 0.74× | 55.0 |
| 2L equal-mass vacuum $V(1,1,1)$ | SubTropica 2.0.0 (`HyperIntica` Damped vs `HyperFLINT v2` LL Auto) | 8.20 | 8.49 | 0.97× | 55.0 |
| 2L on-shell sunset $S(1,1,1)$ | SubTropica 2.0.0 (`HyperIntica` Damped vs `HyperFLINT v2` LL Auto) | 8.21 | 7.77 | 1.06× | 55.0 |
| 2L planar triangle $T_P(1^6)$ | SubTropica 2.0.0 (`HyperIntica` Damped vs `HyperFLINT v2` LL Auto) | 158.00 | 59.82 | **2.64×** (gauge 30×, LR 37.8×) | 55.0 |
| 3L massless ladder $LA_0(1^8)$ | SubTropica 2.0.0 (`HyperIntica` Damped vs `HyperFLINT v2` LL Auto) | 224.86 | 27.65 | **8.13×** (gauge 17.2×, LR 19.0×) | 55.0 |
| 1L massive triangle DE (`3×3`, 15 $\epsilon$, WP=240) | AMFlow 2.0 DE (`DESolver.m MMA` vs C++ `desolver`) | 13.23 | 0.52 | **25.58×** | 55.0 |
| 2L equal-mass vacuum DE (19 $\epsilon$, WP=342) | AMFlow 2.0 DE (`DESolver.m MMA` vs C++ `link`) | 80.44 | 13.06 | **6.16×** | 55.0 |
| 2L on-shell sunset DE (`5×5`, 19 $\epsilon$, WP=220) | AMFlow 2.0 DE (`DESolver.m MMA` vs C++ `link`) | 108.92 | 5.51 | **19.76×** | 55.0 |
| 2L HQET $J_9$ linear-prop DE (`28×28`, 4 $\epsilon$, WP=288) | AMFlow 2.0 DE (`DESolver.m MMA` vs C++ `link`) | 238.00 | 23.65 | **10.07×** | 55.0 |

*(Aggregate pure-kernel speedups across all benchmarks: **10.31×** across the 4 AMFlow 2.0 DE systems [`440.59s → 42.73s`] and **4.38×** across the non-trivial 2L/3L SubTropica multiscale topologies [`382.86s → 87.47s`]; small 1L/2L SubTropica integrals are bounded by fixed `polymake` startup overhead.)*

---

## Documentation Index

| Document | Contents |
|---|---|
| [docs/installation.md](docs/installation.md) | Detailed setup for Claude Code, Cowork, Codex, Antigravity, Agent Plugins hosts, and OS-specific dependency notes |
| [docs/roadmap-3x-speedup.md](docs/roadmap-3x-speedup.md) | Optional `feynall-fast` acceleration architecture, Linux x86_64 A/B benchmarks, `1.0×` baseline scope, and Apple Silicon HyperFLINT isolation |
| [docs/wolfram-setup/wolfram-cloud-mcp.md](docs/wolfram-setup/wolfram-cloud-mcp.md) | Connecting Wolfram Official Cloud MCP (Tier B) across supported hosts |
| [docs/wolfram-setup/wolfram-local-mcp.md](docs/wolfram-setup/wolfram-local-mcp.md) | Connecting Wolfram Official Local MCP (`Wolfram/AgentTools`, Mathematica 15+, Tier C) |
| [docs/wolfram-setup/private-team-mcp.md](docs/wolfram-setup/private-team-mcp.md) | Team/cluster Wolfram MCP and SSH/Slurm deployment guidance |
| [benchmarks/README.md](benchmarks/README.md) | Running offline and live published-paper benchmarks and HQET `J9` verification |
| [evals/README.md](evals/README.md) | Zero-history blind agent evaluation harness (12 objective checks) |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | Verbatim MIT copyright/license texts for bundled engines and full external dependency license table |
| [CHANGELOG.md](CHANGELOG.md) | Release history from `v0.1.0` through `v0.5.0` and `[Unreleased]` |
| [CITATION.cff](CITATION.cff) & [CITATIONS.bib](CITATIONS.bib) | GitHub software citation metadata (CFF v1.2.0) and complete BibTeX entries for upstream packages |

---

## Upstream Forks, Acknowledgments, License Boundary & Academic Citations

FeynALL stands on the shoulders of the theoretical high-energy physics and computational mathematics software community. We maintain strict license boundaries, preserve full upstream Git history and copyright headers on every fork, and credit all upstream authors and papers.

### (a) Maintained Upstream Forks & Source-Only Bundled MIT Runtimes

FeynALL maintains two dedicated **MIT-licensed** upstream forks — preserving complete upstream commit history and copyright attribution — for portability hardening, bug fixes, and optional native acceleration, with upstream pull requests planned for broadly applicable fixes and optimizations:

| Upstream Project | FeynALL Fork | Bundled in `plugins/feynall/engines/` (Source-Only, MIT) | Upstream License |
|---|---|---|---|
| [**SubTropica**](https://github.com/SubTropica/SubTropica) (`arXiv:2604.20954`, `arXiv:2612.17265`) | [`Guns160/SubTropica`](https://github.com/Guns160/SubTropica) (`feat/feynall-10x-accel`) | **SubTropica 2.0.0** (`patch_version: 4`, 9 MIT source/metadata files): `SubTropica.wl`, `HyperIntica.wl`, `mzv.wl`, `PolynomialQuotientFF.wl`, `Kernel/init.m` (+ `LICENSE`, `LICENSE-DATA`, `README.md`, `PATCH_VERSION.json`). Runs as the `1.0×` baseline with `"Subtraction" -> Automatic \| "Damped" \| "Undamped"`, `$STLastRoute`, `STAssembleNumeric`, built-in `stPropagatorSignPhase` Form-2 sign fix (auto `v1.2.x`/`v2.0.0+` detection), 50k-leaf `Simplify` guard, and `MacOSX-ARM64` `1.2.16` helper retained alongside template LR isolation. | **MIT** (software code); `library-bundled/` data is **CC BY-NC-SA 4.0 No-ML** and **excluded** |
| [**AMFlow**](https://gitlab.com/multiloop-pku/amflow) (`arXiv:2201.11669`, `arXiv:2201.11636`, `arXiv:2607.08477`) | [`Guns160/AMFlow`](https://github.com/Guns160/AMFlow) (`feat/feynall-10x-accel`) | **AMFlow 2.0**: `AMFlow.m` (defaulting to pure Wolfram Language `"DESolver" -> "MMA"`), `diffeq_solver/DESolver.m`, and path-neutral `ibp_interface/{Blade,FIRE+LiteRed,FiniteFlow+LiteRed,Kira}/*` adapters (+ `LICENSE.md`, `PATCH_VERSION.json`, `README.md`, `README-upstream.md`). | **MIT** (across AMFlow 1.0, Linear, and 2.0) |

**Strictly NOT distributed by FeynALL** (installed or built separately by the user, and enforced by `scripts/export_plugin.py --verify`):
- **Compiled native binaries**: AMFlow `diffeq_solver/desolver`, `diffeq_solver/link`, and `HyperFLINT` executables / LibraryLink shared libraries (`.so`, `.dylib`, `.dll`, `.exe`).
- **External IBP reducers & CAS engines**: **Blade**, **FiniteFlow** / `LiteIBP`, **LiteRed**, **Kira**, **FIRE**, **Fermat**, and **Ratracer** (`ibp_interface/*` contains path-neutral Wolfram adapter glue only; `scripts/build_amflow_blade_macos.sh` is an optional local build helper script only).
- **SubTropica integral library data (`library-bundled/`, `ui/library.json`)**: licensed upstream under **CC BY-NC-SA 4.0 (with No Machine Learning restriction)**; never distributed in FeynALL or any exported bundle (when separately installed by the user, FeynALL's optional SQLite cache and pure-Python `CNickelIndex` reader in `accel/cnickel.py` index it locally in read-only mode with untrusted-data boundaries: symlink refusal, 4 MB/64 MB file caps, ANSI/control/bidi stripping, and `UNTRUSTED_DATA_NOTICE`).
- **External runtimes & libraries**: **Wolfram Mathematica / Wolfram Engine**, **FeynCalc**, **FeynHelpers**, **FeynArts**, **FeynRules**, **polymake**, **MPSolve**, **FLINT**, and **GiNaC**.

### (b) External Non-Bundled Packages, Papers & Licenses

When publishing results computed with FeynALL, **always cite the upstream physics and mathematics packages** invoked in your calculation:

| Package | Role in Pipeline | Primary Paper / Reference | Upstream License |
|---|---|---|---|
| [**FeynRules 2.0**](https://feynrules.irmp.ucl.ac.be) | Lagrangian → Feynman rules | Alloul et al., *CPC* 185 (2014) 2250 [`arXiv:1310.1921`] | Public academic software |
| [**FeynArts 3**](https://feynarts.de) | Topology & diagram generation | Hahn, *CPC* 140 (2001) 418 [`hep-ph/0012260`] | **GNU LGPL** (LGPL-3.0) |
| [**FeynCalc 10**](https://github.com/FeynCalc/feyncalc) & [**FeynHelpers**](https://github.com/FeynCalc/feynhelpers) | Dirac/color algebra & loop topologies | Shtabovenko, Mertig, Orellana, *CPC* 306 (2025) 109357 [`arXiv:2312.14089`]; Shtabovenko, *CPC* 218 (2017) 48 [`arXiv:1611.06793`] | **GPL-3.0** |
| [**Blade**](https://gitee.com/multiloop-pku/blade) | Block-triangular IBP reduction | Guan, Liu, Ma, Wu, *CPC* 310 (2025) 109538 [`arXiv:2405.14621`] | **MIT** |
| [**FiniteFlow**](https://github.com/peraro/finiteflow) | Finite-field rational reconstruction | Peraro, *JHEP* 07 (2019) 031 [`arXiv:1905.08019`] | **MIT** |
| [**Kira 2 / 3**](https://gitlab.com/kira-pyred/kira) | IBP reduction (Laporta + FireFly) | Klappert et al., *CPC* 266 (2021) 108024 [`arXiv:2008.06494`]; Lange, Usovitsch, Wu, *CPC* 322 (2026) 109999 [`arXiv:2505.20197`] | **GPL-3.0** |
| [**Fermat**](http://home.bway.net/lewis/) | Optional CAS for Kira / FIRE | R. H. Lewis, *Computer Algebra System Fermat* | Freeware with organizational restrictions |
| [**FIRE 6.5 / 7**](https://gitlab.srcc.msu.ru/feynmanintegrals/fire) & [**LiteRed**](https://www.inp.nsk.su/~lee/programs/LiteRed/) | Modular/analytic IBP & symmetries | Smirnov, Zeng, *CPC* 302 (2024) 109261 [`arXiv:2311.02370`], [`arXiv:2510.07150`]; Lee, *JPCS* 523 (2014) 012059 [`arXiv:1310.1145`] | **GPL-2.0** |
| [**polymake**](https://polymake.org) | Newton polytopes & tropical fans | Gawrilow & Joswig (2000); Assarf et al., *MPC* 9 (2017) 1 [`doi:10.1007/s12532-016-0104-z`] | **GPL-2.0-or-later** |
| [**MPSolve**](https://github.com/robol/MPSolve) | Multiprecision polynomial rootfinder (optional C++ `desolver`) | Bini & Robol, *J. Comput. Appl. Math.* 272 (2014) 276 [`doi:10.1016/j.cam.2013.04.037`] | **GPL-3.0** |
| [**FLINT**](https://flintlib.org) | Number theory & polynomial arithmetic (`HyperFLINT`, Blade, FIRE 7) | The FLINT team, *FLINT: Fast Library for Number Theory* | **LGPL-3.0-or-later** |
| [**GiNaC**](https://www.ginac.de) | Multiple polylogarithm evaluation (`ginsh`) & Kira dependency | Bauer, Frink, Kreckel, *J. Symb. Comput.* 33 (2002) 1 [`cs/0004015`] | **GPL-2.0-or-later** |

### (c) How to Cite

Use GitHub's **"Cite this repository"** button (powered by [`CITATION.cff`](CITATION.cff)) to cite FeynALL, and import [`CITATIONS.bib`](CITATIONS.bib) for complete BibTeX entries covering all upstream physics and mathematics packages.

---

## License, Notices & Changelog

- **FeynALL Original Work**: Licensed under the standard OSI **MIT License** (`SPDX-License-Identifier: MIT`) — see [LICENSE](LICENSE). Compatible with Google Antigravity, OpenAI Codex, and Claude plugins, and aligned with the bundled MIT-licensed SubTropica and AMFlow runtimes.
- **Bundled Upstream Engines**: The source-only Wolfram Language runtimes bundled under `plugins/feynall/engines/subtropica/` (SubTropica 2.0.0, `patch_version: 4`) and `plugins/feynall/engines/amflow/` (AMFlow 2.0) remain strictly under their original verbatim **MIT** licenses (`engines/subtropica/LICENSE` and `engines/amflow/LICENSE.md`).
- **Third-Party Notices**: Full verbatim MIT notices for bundled engines and complete external dependency license details — see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Release History**: See [CHANGELOG.md](CHANGELOG.md).

---

## 中文说明

**FeynALL** 是一个开源（`MIT`）的跨平台多圈费曼图计算自动化 AI 插件与本地 MCP 服务（`feynall-mcp`），支持 **Linux（一等支持，含 SSH / Slurm 集群）**、**macOS（Apple Silicon / Intel）** 与 **Windows 10/11（原生 + WSL2 桥接）**，并原生兼容 **Google Antigravity**、**OpenAI Codex**、**Claude Code**、**Claude Desktop (Cowork)** 及 **Agent Plugins v1.0.0** 客户端。

### 端到端六阶段计算闭环

`拉氏量 / 过程规范 (.fr / JSON)` → **FeynRules**（费曼规则与厄米性检查）→ **FeynArts**（拓扑与图生成）→ **FeynCalc 10.x**（Dirac/色代数、`SFAD`/`GLI` 积分族与 Pak 去重）→ **IBP 约化**（Blade / Kira / FIRE / LiteRed）→ **SubTropica 解析计算 ∥ AMFlow 2.0 高精度数值交叉核验** → **独立可复现 `.wl` / `.nb` 与 LaTeX 验证报告**。

### 五分钟快速开始

1. **安装插件**：
   - **Claude Code**：
     ```bash
     claude plugin marketplace add Guns160/FeynALL
     claude plugin install feynall@feynall-plugins

     # 轻量级稀疏检出（仅拉取清单与插件目录）
     claude plugin marketplace add Guns160/FeynALL --sparse .claude-plugin plugins/feynall
     claude plugin install feynall@feynall-plugins
     ```
   - **OpenAI Codex**：
     ```bash
     codex plugin marketplace add Guns160/FeynALL
     codex plugin add feynall@feynall-plugins
     ```
   - **Claude Desktop (Cowork)**：在 **Customize → Plugins → Add → Add marketplace** 中填写 `https://github.com/Guns160/FeynALL`，或下载 Release 中的 `feynall-claude-v*.zip` 通过 **Upload plugin** 导入。
   - **Google Antigravity**：克隆仓库后通过 `.agents/plugins.json` 自动识别，或运行 `python3 scripts/export_plugin.py --print-global-antigravity-mcp` 生成全局 MCP 配置；运行 `python3 scripts/export_plugin.py --target all --out dist --verify --zip` 导出各平台独立压缩包。
2. **零 Docker 智能增量安装外部依赖**（自动跳过已安装组件）：
   ```bash
   # Linux / macOS / WSL2
   bash scripts/setup_deps.sh --profile full --dry-run
   bash scripts/setup_deps.sh --profile full --with-wl
   ```
   Windows PowerShell 运行 `scripts\setup_deps.ps1 -Profile full`；macOS 26/27（Apple Clang 21）可分别通过 `scripts/build_polymake_macos.sh` 与 `scripts/build_amflow_blade_macos.sh` 构建 `polymake 4.15` 和 Apple Silicon `Blade`。
3. **验证环境与离线基准测试**：
   在对话中调用 `feynall-setup` 完成环境体检，或在终端运行：
   ```bash
   uv run --project plugins/feynall/mcp_server pytest -v tests/
   uv run --project plugins/feynall/mcp_server python benchmarks/run_benchmarks.py --mode offline
   ```
4. **（可选）连接 Wolfram 官方 Cloud MCP**：
   ```bash
   claude mcp add --transport http wolfram https://agenttools.wolfram.com/mcp
   ```

### 许可证边界、加速通道与学术致谢

- **FeynALL 原创部分许可证（`MIT`）**：FeynALL 的原创代码、技能、模板、基准与文档采用标准 OSI **MIT 许可证**（`SPDX-License-Identifier: MIT`，兼容 Google Antigravity、OpenAI Codex 与 Claude 插件，并与打包的 MIT 许可 SubTropica 及 AMFlow 运行时一致；详见 [LICENSE](LICENSE)）。
- **默认打包的上游引擎（原始 MIT 协议，`1.0×` 基线）**：`plugins/feynall/engines/` 中打包的 **SubTropica 2.0.0**（`patch_version: 4`，9 个 MIT 源码/元数据文件，`arXiv:2604.20954` + `arXiv:2612.17265`；支持 `"Subtraction" -> Automatic | "Damped" | "Undamped"`、`$STLastRoute`、`STAssembleNumeric`、内置 `stPropagatorSignPhase` Form-2 符号修正与 `v1.2.x`/`v2.0.0+` 自动检测及 50k 叶子节点 `Simplify` 保护；保留 `MacOSX-ARM64` `1.2.16` `stIsolateHFLRQ` 兼容辅助，且模板在 `use_hyperflint` 未设置时仍将 Apple Silicon LR 搜索隔离回 `HyperIntica`）与 **AMFlow 2.0**（默认纯 Wolfram `"DESolver" -> "MMA"` 与路径中立 `ibp_interface/*` 接口）源码严格保持其各自原始 **MIT** 许可证不变；严禁分发任何编译二进制（`desolver`/`link`/`HyperFLINT`）、外部 IBP 约化器本体或 **CC BY-NC-SA 4.0（禁止机器学习）** 的 `SubTropica/library-bundled/` 数据集。本地作业由加固的 `feynall-mcp` 监管器运行（`VmRSS+VmSwap`/`ri_phys_footprint` 内存上限、磁盘预检、`no_license_seat` 分类、`python3 -I` 隔离、安全 `PATH` 过滤，以及带非受信数据边界的只读 `CNickelIndex` 本地库检索）。
- **可选加速通道（`feynall-fast`）**：`10×–170×` 原生引擎实测加速仅适用于另行安装编译的 MIT 加速分支（`Guns160/SubTropica@feat/feynall-10x-accel` 与 `Guns160/AMFlow@feat/feynall-10x-accel`，并计划向上游提交 PR）。
- **独立盲测论文复现与消融基准汇总（`v0.5.0`）**：详见上方 [Independent Blind Published-Paper Reproductions](#independent-blind-published-paper-reproductions) 与 [Controlled 4-Arm Ablation Study & Pure Compute-Kernel Microbenchmark](#controlled-4-arm-ablation-study--pure-compute-kernel-microbenchmark) 汇总表，记录了模型 `gemini-flash-worker-agy`（Gemini）在零泄露隔离上下文下独立复现的全部 **50/50** 项已发表多圈计算结果、严格 1-shot 四组对照消融实验（`A0`–`A3`：完整双后端校验实现 `100%` 物理准确率与 `0%` 静默错误，对比无校验基线消除 `10%` 静默错误，`A3` 端到端提速 **`2.29×`**），以及独立单进程纯计算内核微基准（AMFlow 2.0 C++ 微分方程求解器综合 **`10.31×`**、最高 **`25.58×`**；SubTropica 2.0.0 + `HyperFLINT v2` 在多尺度 2L/3L 拓扑达 **`2.64×–8.13×`**，全项均精确匹配 **55.0 位**有效数字）。
- **详细文档**：[安装指南](docs/installation.md) · [加速通道说明](docs/roadmap-3x-speedup.md) · [基准测试](benchmarks/README.md) · [第三方许可证声明](THIRD_PARTY_NOTICES.md) · [更新日志](CHANGELOG.md) · [引用信息 (`CITATION.cff`)](CITATION.cff) · [BibTeX (`CITATIONS.bib`)](CITATIONS.bib)。
