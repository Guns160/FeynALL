---
name: feynall-run
description: Orchestrate an end-to-end multi-loop Feynman diagram calculation across all six FeynALL stages (FeynRules, FeynArts, FeynCalc, IBP reduction, SubTropica analytic evaluation, AMFlow numeric verification, and LaTeX/Mathematica report export). Use when the user asks to compute a multi-loop diagram or amplitude from start to finish or coordinate multiple calculation stages.
---

# FeynALL Six-Stage Pipeline Orchestrator

Coordinate the complete, reproducible multi-loop workflow while enforcing deterministic convention translation and non-blocking async execution.

## 四道固定两圈基准

当有两个可用的 Wolfram 内核席位时，可在 `run.py` 或 `pipeline.py` 命令末尾加 `--parallel-masters`，让同一积分族的 SubTropica 和 AMFlow 作业并行运行。默认逐个运行。两种模式都会检查输出校验和并逐阶对比解析与数值结果。

在 Linux 或 macOS 上，可将 `FEYNALL_WOLFRAMSCRIPT` 设为已激活的 `WolframKernel` 可执行文件的完整路径，直接启动内核以减少短任务的启动耗时。此模式使用 `-noinit -noprompt -script`，会跳过内核初始化文件。依赖其中配置的工作流请保留默认启动方式。

从插件根目录使用 `uv run --locked --project mcp_server python -IB skills/feynall-run/scripts/run.py all`，可将 `all` 换为 `mass`、`higgs`、`magnetic` 或 `vector`。`--output` 必须是新目录。需要 Wolfram、FeynRules、FeynArts、FeynCalc、polymake 和编译好的 Blade/FiniteFlow。`--engine-root` 指向含前三个 HEP 包的 Applications 目录；`--blade-dir` 指向含 `Blade.wl` 和 `install.m` 的目录，优先于 `FEYNALL_BLADE_DIR`。两者均未指定时，四题入口查找 `~/.feynall/engines/blade/apple-silicon/blade`。插件包含 MIT 许可的 SubTropica、HyperIntica、AMFlow 及 `diffeq_solver/DESolver.m` 源码，不含 Blade 本体、预编译的 `desolver`/`link` 或 CC BY-NC-SA 4.0 的 `library-bundled/` 数据。

同一次运行中，每个积分族只提交一对 Stage 5a/5b 作业。四题都使用 `faMass`；质量和磁矩还使用 `faOS` 的两种在壳 sunrise，矢量流和 Higgs 使用 `faVac` 的连通两圈真空积分。SubTropica 提供解析组合输入，AMFlow 调用 Blade 做独立数值核验。逐阶比较不通过、回收文件不完整或组合内核的哈希不匹配时停止，不得用参考值补齐。查看 `masters/<族名>/evidence.json` 和每题 `summary.json` 中的 `master_inputs`。Blade 的参与范围是主积分求解，不代表全图振幅改由 Blade 约化。

这些固定模型使用 Stage 1–2 真实模板。矢量流还将四张振幅经 Stage 3 转成 GLI，再做专用真空约化。其余三题按图的有向边调用专用 WL 投影、约化和求积程序。不能用它们替代新模型的振幅或宣称 Stage 3–6 通用后端已通过。详见输出目录的 `summary.json`、每题的 `jobs.json`、`input/insertions.json` 和 `result.json`。

## Stage Map & Data Contracts
Consult `references/pipeline-contracts.md` for full JSON schemas and `references/backend-routing.md` for routing rules:
- **Stage 0 — Project Init**: `project_manage(action="init", workspace_dir, name, conventions)` writes `project.json` (canonical metric, dimension, propagator sign, and $\overline{\text{MS}}$ loop measure) and prepares `01_model/`..`06_report/`.
- **Stage 1 — Model (`feynrules-model`)**: Produce/validate `01_model/model_spec.json` and FeynArts `.gen`/`.mod`/`.pars` files. Skip re-export if `.gen`/`.mod` already exist and `.fr` is unchanged.
- **Stage 2 — Diagrams (`feynarts-feyncalc`)**: Generate `02_diagrams/diagrams_manifest.json`, diagram images (PNG/PDF), and selected amplitudes (`amp_*.m`).
- **Stage 3 — Algebra & Family (`feynarts-feyncalc`)**: Run FeynCalc 10.x traces, forward/on-shell kinematics, `ApartFF` + `FCLoopFindTopologies`, and emit `03_amplitude/amplitude_family.json`. Validate via `spec_validate(schema_type="amplitude_family", ...)`.
- **Stage 4 — IBP Reduction (`ibp-reduction`)**: Translate propagators via `convert_conventions`, run Kira/FIRE7/Blade asynchronously (`submit_job` → `job_status` → `job_fetch_outputs`), and produce `04_ibp/ibp_reduction.json`.
- **Stage 4.5 — Fast-Path Canonicalization, Pruning & O(1) Cache (Automatic)**:
  - Run `pak_canonicalize(family_spec_path="03_amplitude/amplitude_family.json", integrals=..., deduplicate_across_families=true)` to prune exact Lee-criterion scaleless zeros (`0`) and deduplicate symmetric master integrals across diagrams.
  - Run `mi_cache_lookup(action="lookup", pak_hashes=..., cni_keys=...)` to return verified cached/library hits in <1 ms and immediately route known `elliptic` / `Genus >= 1` topologies straight to AMFlow (skipping hopeless SubTropica LR search).
  - Ensure the warm `polymake` worker pool is running via `daemon_manage(action="status"|"start")` before launching SubTropica.
- **Stage 5 — Parallel Analytic + Numeric Evaluation (`subtropica-analytic` + `amflow-numeric`)**:
  - Use separate `submit_job` jobs for **SubTropica** and **AMFlow**. Run them concurrently when two kernel seats are available. The local scripts enable this with `--parallel-masters`.
  - Always translate via `convert_conventions` so SubTropica's universal `(-1)^Total[a]` sign, AMFlow's `e^{L γ_E ε}` factor, AMFlow's `epsorder = K + 2L + 2` headroom, and `"RecursionMode" -> "AMF"` physical-region guard are enforced automatically.
- **Stage 6 — Verify, Cache & Export (`loop-verify-report`)**:
  - Call `compare_numeric` to verify order-by-order agreement (target ≥ 15–30 digits across ≥ 2 kinematic points when multi-scale).
  - Only for AMFlow-only masters (no analytic result) and only if pySecDec is installed: optional `pysecdec_aux` stage + `compare_pysecdec_aux` low-precision cross-check (never enabled for other masters).
  - Store newly verified master integrals into `~/.feynall/mi_cache.sqlite` via `mi_cache_lookup(action="store", ...)` and inspect measured speedup telemetry via `accel_profile(action="telemetry")`.
  - Call `export_report(formats=["latex", "markdown", "mathematica_bundle"])` to emit `.tex`, `.md`, `verification_report.json`, and standalone `reproduce_in_mathematica.wl`.

## Execution & Routing Rules
1. **Check Environment First**: If `feynall://env/capabilities` is empty or stale, run `env_doctor(mode="quick")` (or `"verify"` on macOS `arm64` before Kira).
2. **Validate Every Contract**: Call `spec_validate` after Stages 1, 3, 4, and 5 before launching expensive downstream jobs.
3. **Never Block on Heavy Jobs**: Use `wolfram_eval_quick` ONLY for bounded checks (<60s: `CheckHermiticity`, diagram count, small FeynCalc algebra). Use `submit_job` + `job_status(wait_seconds=15..25)` for IBP, SubTropica, and AMFlow. If a Slurm job stays queued, report the `job_id` cleanly to the user instead of busy-looping.
4. **Wolfram Official MCP Cooperation**:
   - **Tier A (`feynall`)**: Always owns all 6 HEP stages and disk artifacts.
   - **Tier B (Wolfram Cloud MCP, if connected)**: Use for WL syntax lookup (`WolframContext`) or fast (<60s) PolyLog/MZV/rational-prefactor checks while local/cluster jobs run. NEVER send local HEP package calls or unpublished user models to Tier B without approval.
   - **Tier C (Wolfram Local MCP, optional Mathematica 15+)**: Use `ReadNotebook` to read user `.nb` inputs or `WriteNotebook` in Stage 6 to export a companion `.nb` notebook.
5. **Reproducibility Guarantee**: Never mutate results only in memory; every stage must persist its `.wl`/YAML script and JSON output inside the workspace.
