# FeynALL Phase 2 Roadmap: ≥ 3× Analytic & End-to-End Speedup

FeynALL v0.1.0 establishes the **1.0× verified baseline** by recording `AbsoluteTiming[...]` wall-clock profiling fields (`timing_sec` and per-phase breakdowns) across `subtropica_eval.wl.j2`, `amflow_solve.wl.j2`, and the 5 published-paper benchmarks in `benchmarks/run_benchmarks.py`.

Phase 2 targets **≥ 3× wall-clock speedup** across both analytic evaluation and full 6-stage pipelines while enforcing **strict 30-digit numerical invariance** against every published-paper benchmark.

---

## Track 1: Pipeline-Level Acceleration (Zero Upstream Patch Required)

1. **Canonical Master-Integral Cache & SubTropica Library Hit**:
   - Canonicalize each master integral by its graph/Symanzik polynomial signature (`U`, `F` invariants) and check SubTropica's bundled library + `~/.feynall/mi_cache.sqlite` before triggering fresh polytope decomposition or integration.
2. **Cross-Diagram Global Topology Mapping**:
   - Pool all diagrams of an amplitude before Stage 4 using FeynCalc 10.x `FCLoopFindTopologyMappings` + sector symmetry deduplication so shared master integrals are reduced and evaluated exactly once across dozens of diagrams.
3. **Parallel Master-Integral Fan-Out**:
   - Fan out independent master integrals across local subkernels, WSL2 workers, or Slurm job arrays via `submit_job`, overlapping Stage 5a (SubTropica) and Stage 5b (AMFlow).
4. **Native C++ Fast Paths**:
   - Automatically prefer `HyperFLINT` over `HyperIntica` on macOS/Linux/WSL2-Wolfram, `FIRE7` (FLINT) or `Blade` (FiniteFlow/SPQR) for dense IBP systems, and `AMFlow 2.0`'s compiled C++ `diffeq_solver` over `"MMA"`.

---

## Track 2: Deep Upstream Source-Level Patch Track (`patches/`)

All upstream patches will be maintained as clean, version-pinned, opt-in patch series under `patches/` so users can reproduce both stock upstream and accelerated builds transparently.

### `patches/subtropica/`
- **Persistent `polymake` Daemon / Server**: Eliminate repeated cold `polymake` Perl/C++ process spawns per polytope/face call — especially impactful on **Windows + WSL2**, where each cold `wsl.exe -- polymake` invocation incurs hundreds of milliseconds to seconds of startup overhead.
- **Faster Linear-Reducibility (LR) Order Pruning**: Prune incompatible variable elimination orders earlier via compatibility-graph heuristics and cached polynomial factorization tables.
- **Eliminating `FullSimplify` Bottlenecks in `HyperIntica`**: Replace hot-path `FullSimplify` calls with targeted `Together` / `Cancel` / `Factor` rational normalizations and memoized GPL/MZV shuffle reductions.

### `patches/amflow/`
- **Adaptive `WorkingPre` & `XOrder` Scheduling**: Dynamically scale series truncation and working precision per differential-equation segment instead of over-allocating worst-case precision globally across every step.
- **Differential-Equation Analytic Continuation Transport Across Kinematic Points**: Reuse the already-reduced DE system to transport boundary conditions across multiple kinematic phase-space points (avoiding full redundant auxiliary-mass-flow solves from $\eta \to \infty$ for each point).
- **Faster IBP & Differential-Equation Serialization**: Streamline WL↔C++ WSTP/YAML serialization for large sparse reduction tables and multi-master DE matrices.

---

## Mandatory Phase 2 Acceptance Gate

No optimization or upstream patch is merged unless:
1. **30-Digit Numerical Invariance**: All 5 published-paper benchmarks (`benchmarks/run_benchmarks.py --mode live`) match their published analytic and numerical targets to ≥ 30 significant digits across every $\epsilon$ order (including physical Minkowskian branch cuts and linear/eikonal propagators).
2. **Measured Wall-Clock Improvement**: Reproducible `AbsoluteTiming` benchmark table comparing v0.1.0 (`1.0×`) vs Phase 2 demonstrates **≥ 3× speedup** on end-to-end and analytic evaluation workloads.
3. **Full Reproducibility Preserved**: Generated `.wl` scripts record the exact patch version hash and remain runnable cleanly in desktop Mathematica.
