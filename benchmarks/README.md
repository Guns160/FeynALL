# FeynALL Published-Paper Reproduction Benchmark Suite

This suite provides **5 authentic, published multi-loop Feynman integral benchmarks** spanning QCD heavy-quark shape functions, SubTropica's official `PaperChecks.wl` suite, AMFlow's CPC 2023 physical-region double-box, linear/eikonal Wilson-line propagators (HQET/SCET), and classic two-loop massless QCD form factors.

Every benchmark is backed by **exact arXiv IDs, equation numbers, closed-form analytic formulas, and verified 15–35 digit numerical reference values**, plus ready-to-run `SubTropica` and `AMFlow` Wolfram scripts carrying `AbsoluteTiming[...]` instrumentation for Phase-2 (`>= 3x`) speedup baseline tracking.

---

## Benchmark Roster

| # | Slug | Published Paper (arXiv / Journal) | Loop / Region | Key Features Tested | Verification Precision |
|---|---|---|---|---|---|
| 1 | [`01_shape_qcd_n11`](papers/01_shape_qcd_n11/benchmark.json) | Davydychev & Kalmykov ([`hep-th/0012189`](https://arxiv.org/abs/hep-th/0012189), Nucl. Phys. B 605 (2001) 266); Fleischer & Kalmykov ([`hep-ph/9910223`](https://arxiv.org/abs/hep-ph/9910223)); `组会1228.pdf` Diagram N11 | 2-loop, physical on-shell ($p^2 = m_b^2$) | Full 6-stage `ShapeQCDLocal.fr` + 7-prop family with linear ISPs $k_i\cdot n$; SubTropica universal sign $(-1)^3 = -1$; AMFlow `"AMF"` + `epsorder = 7`; IBP assembly $B_{11} = C_{11}(\epsilon) M$ | **35 digits** ($\epsilon^{-2}\dots\epsilon^{1}$) |
| 2 | [`02_subtropica_paper`](papers/02_subtropica_paper/benchmark.json) | Giroux, Mizera, Salvatori, *SubTropica* ([`arXiv:2604.20954`](https://arxiv.org/abs/2604.20954), 2026; `PaperChecks.wl` Lstlistings 9 & 19); Usyukina & Davydychev (PLB 298 (1993) 363) | 2-loop Euclidean ($z=\tfrac{1}{3},\bar{z}=\tfrac{1}{7}$) & 1-loop tensor tadpole | 2-loop massless 3-point triangle-box ladder $\Phi^{(2)}(z,\bar{z})$ (`PolyLog[2..4]`, UV/IR finite); 1-loop squared massive tadpole with rank-2 tensor numerators `{2,-1,-1}` | **35 digits** ($\epsilon^0$ and $\epsilon^{-1}\dots\epsilon^2$) |
| 3 | [`03_amflow_doublebox`](papers/03_amflow_doublebox/benchmark.json) | Liu & Ma, *AMFlow* ([`arXiv:2201.11669`](https://arxiv.org/abs/2201.11669), Comput. Phys. Commun. 283 (2023) 108565, Eqs. (7)–(8) & (48)–(52)) | 1-loop timelike ($p^2=1$) & 2-loop $t\bar{t}$ physical ($s=30, t=-\tfrac{10}{3}, m^2=1$) | Bare AMFlow vs $\overline{\text{MS}}$ measure conversion; timelike imaginary part $+i\pi$; 9-prop double-box `j[tt, 1,1,1,1,1,1,1,-2,-1]` exact 20-digit Eq. (52) & rational $\epsilon^{-4} = -\tfrac{409}{14040}$ | **30 digits** (Eq. 8) & **19–20 digits** verbatim (Eq. 52) |
| 4 | [`04_linear_propagator_hqet`](papers/04_linear_propagator_hqet/benchmark.json) | Liu & Ma ([`arXiv:2201.11636`](https://arxiv.org/abs/2201.11636), Phys. Rev. D 105 (2022) 074003, Eqs. (11) & (26)); Gardi & Zhu ([`arXiv:2509.18017`](https://arxiv.org/abs/2509.18017) Eq. D.11 / `PaperChecks.wl` Lstlisting 22) | 1-loop gauge link ($n^2=-1$) & 2-loop eikonal soft AD | Linear/eikonal propagators in AMFlow (`x*l^2 -> 0+` auxiliary deformation) & SubTropica (`CenterDot`, negative numerator exponent, custom `Normalization`, `Gauge -> {x5 -> 1}`) | **14–16 digits** verbatim (Eq. 26) & 50-digit closed form |
| 5 | [`05_classic_2loop_qcd`](papers/05_classic_2loop_qcd/benchmark.json) | Gehrmann, Huber, Maître, *Two-Loop Quark and Gluon Form Factors* ([`hep-ph/0507061`](https://arxiv.org/abs/hep-ph/0507061), Phys. Lett. B 622 (2005) 295–302, Eqs. (1)–(6)) | 2-loop Euclidean ($q^2 = -1$) | Canonical $\overline{\text{MS}}$ conversion from $S_\Gamma^2$; 4-prop $A_4$ and iconic 6-prop non-planar crossed triangle $A_6$ ($\zeta_2, \zeta_3, \zeta_4, \zeta_5$) in a unified 7-prop family | **35 digits** ($\epsilon^{-4}\dots\epsilon^{1}$) |

---

## Running the Benchmarks

### Offline Verification Mode (Zero Mathematica Required)
Validates all 5 `benchmark.json` contracts, verifies convention translation (`(-1)^Total[a]`, `epsorder = K + 2L + 2`, `"AMF"` physical/linear guard), renders Jinja2 templates under `StrictUndefined`, and cross-checks every closed-form analytic expression against published high-precision numeric values using 50-digit exact rational `mpmath` arithmetic:

```bash
uv run --directory plugins/feynall/mcp_server python ../../../benchmarks/run_benchmarks.py --mode offline
```

Save a machine-readable JSON report (for CI or Phase-2 speedup comparison):

```bash
uv run --directory plugins/feynall/mcp_server python ../../../benchmarks/run_benchmarks.py \
  --mode offline --json-out benchmarks/offline_report.json
```

### Live Mathematica Mode (Captures Phase-2 `1.0x` Baseline Timings)
Executes the real `run_subtropica.wl` and/or `run_amflow.wl` scripts via `wolframscript` and records wall-clock `timing_sec` + per-phase timings:

```bash
export AMFLOW_PATH=/path/to/amflow
uv run --directory plugins/feynall/mcp_server python ../../../benchmarks/run_benchmarks.py \
  --mode live --paper 01_shape_qcd_n11 --json-out benchmarks/baseline_v0.1.0.json
```

### Pytest Integration

```bash
uv run --directory plugins/feynall/mcp_server pytest -v ../../../tests/test_paper_benchmarks.py
```
