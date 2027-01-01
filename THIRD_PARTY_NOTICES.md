# Third-Party Notices and License Boundaries

**FeynALL's original work** (MCP server, skills, templates, benchmarks, documentation, and packaging) is licensed under the standard OSI **MIT License** (`SPDX-License-Identifier: MIT`) (see [LICENSE](LICENSE)), compatible with Google Antigravity, OpenAI Codex, and Claude plugins and matching the bundled MIT SubTropica and AMFlow runtimes.

To provide a portable, out-of-the-box Wolfram Language workflow without distributing platform-specific binaries or non-MIT data, FeynALL draws a strict, CI-verified distribution boundary enforced by [`scripts/export_plugin.py`](scripts/export_plugin.py) (`--verify`) and [`tests/test_manifests.py`](tests/test_manifests.py):

- **Bundled upstream engines (source-only, original verbatim MIT)**: Wolfram Language runtime sources from **SubTropica 2.0.0** and **AMFlow 2.0** under `plugins/feynall/engines/` remain strictly under their original upstream **MIT** licenses, with upstream copyrights and license files (`engines/subtropica/LICENSE`, `engines/amflow/LICENSE.md`) preserved verbatim.
- **Strictly excluded (user-installed only)**: Compiled C++/WSTP/LibraryLink binaries (`desolver`, `link`, `HyperFLINT`, `.so`/`.dylib`/`.dll`/`.exe`), external IBP reducers and CAS tools (`Blade`, `FiniteFlow`, `LiteRed`, `Kira`, `FIRE`, `Fermat`, `Ratracer`), the **CC BY-NC-SA 4.0 (No Machine Learning)** SubTropica integral library (`library-bundled/`, `ui/library.json`), and external HEP/math runtimes (`Wolfram Mathematica`/`Wolfram Engine`, `FeynCalc`, `FeynHelpers`, `FeynArts`, `FeynRules`, `polymake`, `MPSolve`, `FLINT`, `GiNaC`).

---

## 1. Bundled Third-Party Software (MIT License)

### 1.1 SubTropica (Source-Only Wolfram Language Runtime)

- **Bundled path**: `plugins/feynall/engines/subtropica/`
- **Upstream repository**: <https://github.com/SubTropica/SubTropica>
- **Upstream version / FeynALL patch**: `2.0.0` (`patch_version: 4`, tracked in `plugins/feynall/engines/subtropica/PATCH_VERSION.json`; papers `arXiv:2604.20954` and `arXiv:2612.17265`)
- **Included source files (9 files total, MIT source/metadata)**: 5 Wolfram Language runtime files (`SubTropica.wl`, `HyperIntica.wl`, `mzv.wl`, `PolynomialQuotientFF.wl`, `Kernel/init.m`) plus 4 metadata/license files (`LICENSE`, `LICENSE-DATA`, `README.md`, `PATCH_VERSION.json`).
- **Key v2.0.0 runtime updates**: Supports `"Subtraction" -> Automatic | "Damped" | "Undamped"`, `$STLastRoute`, `STAssembleNumeric`, compatibility-graph routing, and upstream's built-in `stPropagatorSignPhase` Form-2 propagator sign fix in `STSymanzik` (FeynALL auto-detects `v1.2.x` vs `v2.0.0+` so no double negation occurs).
- **Excluded upstream components**:
  - `library-bundled/` and `ui/library.json` (CC BY-NC-SA 4.0 + No Machine Learning restriction; `LICENSE-DATA` is retained solely as an upstream attribution and exclusion notice).
  - `HyperFLINT` native C++ binaries and LibraryLink add-on (see Section 2).
- **License**: MIT License (verbatim from `plugins/feynall/engines/subtropica/LICENSE`):

```text
MIT License

Copyright (c) 2025-2026 Sebastian Mizera, Mathieu Giroux, Giulio Salvatori

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### 1.2 AMFlow 2.0 (Source-Only Wolfram Language Runtime & IBP Adapters)

- **Bundled path**: `plugins/feynall/engines/amflow/`
- **Upstream repository**: <https://gitlab.com/multiloop-pku/amflow>
- **Upstream version**: `2.0` (`10-July-2026`, tracked in `plugins/feynall/engines/amflow/PATCH_VERSION.json`)
- **Included source files**:
  - `AMFlow.m` (configured to default to the pure Wolfram Language differential-equation solver `"DESolver" -> "MMA"`)
  - `diffeq_solver/DESolver.m`
  - Path-neutral IBP adapter glue: `ibp_interface/Blade/{install.m, interface.m}`, `ibp_interface/FIRE+LiteRed/{install.m, interface.m}`, `ibp_interface/FiniteFlow+LiteRed/{install.m, interface.m, sup.m}`, `ibp_interface/Kira/{install.m, interface.m}`
  - Metadata & notices: `LICENSE.md`, `PATCH_VERSION.json`, `README.md`, `README-upstream.md`
- **Excluded upstream components**:
  - Compiled C++ ODE solver and WSTP link executables (`diffeq_solver/desolver`, `diffeq_solver/link`).
  - External IBP reducer implementations (`Blade`, `FiniteFlow`, `LiteIBP`, `LiteRed`, `FIRE`, `Kira`, `Fermat`, `Ratracer`).
- **License**: **MIT License** across AMFlow 1.0 (`arXiv:2201.11669`), Linear (`arXiv:2201.11636`), and 2.0 (`arXiv:2607.08477`). Verbatim from `plugins/feynall/engines/amflow/LICENSE.md`:

```text
The MIT License (MIT)

Copyright (C) 2022 Xiao Liu and Yan-Qing Ma
Copyright (C) 2026 Rui-Jun Huang, Xiao Liu and Yan-Qing Ma

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

---

## 2. External Non-Bundled Dependencies (User-Installed Only)

FeynALL does **not** bundle or redistribute any of the packages, binaries, or datasets listed below. They are installed independently by the user and invoked via separate processes, Wolfram Language sessions, or user-configured paths under their own respective licenses.

| Component | Upstream Repository / Homepage | License | Distribution Status in FeynALL |
|---|---|---|---|
| **FeynCalc 10.x** (`arXiv:2312.14089`) & **FeynHelpers** (`arXiv:1611.06793`) | <https://github.com/FeynCalc/feyncalc>, <https://github.com/FeynCalc/feynhelpers> | **GPL-3.0** | Not bundled; user-installed Wolfram paclet/add-on |
| **FeynArts** (`hep-ph/0012260`) | <https://feynarts.de> | **GNU LGPL** (LGPL-3.0) | Not bundled; user-installed Wolfram package |
| **FeynRules** (`arXiv:1310.1921`) | <https://feynrules.irmp.ucl.ac.be> | **Public academic software** (CPC `arXiv:1310.1921` lists no standard SPDX license; check upstream terms) | Not bundled; user-installed Wolfram package |
| **polymake** | <https://polymake.org> | **GPL-2.0-or-later** (bundled external libs under GPL-compatible licenses) | Not bundled; user-installed binary (optional macOS source build helper in `scripts/build_polymake_macos.sh`) |
| **pySecDec** (`arXiv:1703.09692`, `arXiv:2108.10807`, `arXiv:2305.19768`) | <https://github.com/gudrunhe/secdec> | **GPL-3.0** | Not bundled; optional user-installed Python package (`setup_deps.sh --with-pysecdec`), run as a separate process only for the auxiliary check of AMFlow-only masters |
| **FORM** (`math-ph/0010025`, `arXiv:1707.06453`) | <https://github.com/form-dev/form> | **GPL-3.0** | Not bundled; optional official binary downloaded at install time (`setup_deps.sh --with-extras`) into `~/.feynall/opt`, invoked as a separate process (SubTropica HyperFORM) |
| **GiNaC** (`ginsh`, `cs/0004015`) | <https://www.ginac.de> | **GPL-2.0-or-later** | Not bundled; optional system package (`setup_deps.sh --with-extras`), invoked as a separate process (SubTropica `STVerify`) |
| **LoopTools** (`hep-ph/9807565`) | <https://feynarts.de/looptools> | **LGPL-3.0** | Not bundled; optional source build at install time (`setup_deps.sh --with-extras`) into `~/.feynall/opt/looptools`, used via FeynHelpers |
| **Package-X** (`arXiv:1503.01469`, `arXiv:1612.00009`) | <https://packagex.hepforge.org>, mirror <https://mule-tools.gitlab.io/package-x> | **Upstream Package-X terms** (check before redistribution) | Not bundled; `OneLoop.m` is part of the user's FeynHelpers install; full X optionally downloaded by `install_wl_packages.wl` when `FEYNALL_WL_EXTRAS=1` |
| **MPSolve** | <https://github.com/robol/MPSolve> | **GPL-3.0** | Not bundled; user-installed binary required only by optional AMFlow C++ `desolver` |
| **Blade** (`arXiv:2405.14621`) | <https://gitee.com/multiloop-pku/blade> | **MIT** | Not bundled; FeynALL ships only path-neutral `ibp_interface/Blade/` glue and `scripts/build_amflow_blade_macos.sh` build script |
| **AMFlow.cpp (`amflow_cli`)** | <https://github.com/chang18/amflow-cpp> | **MIT** | Not bundled; optional external C++ binary built at install time only with `setup_deps.sh --with-nowolfram` into `~/.feynall/engines/amflow-cpp` for Wolfram-free Stage 5 numerical evaluation |
| **Blade CLI (`fflowcli`, Wolfram-free fork)** | <https://github.com/BootLoops-ai/blade> | **MIT** | Not bundled; optional external FiniteFlow command-line interface probed by `env_doctor` in Blade’s platform directory or via `FEYNALL_BLADE_CLI` |
| **FiniteFlow** (`arXiv:1905.08019`) & **LiteIBP** (`finiteflow-mathtools`) | <https://github.com/peraro/finiteflow>, <https://github.com/peraro/finiteflow-mathtools> | **MIT** | Not bundled; user-installed library/package (used by Blade and `FiniteFlow+LiteRed`) |
| **LiteRed** (`arXiv:1310.1145`) | <https://www.inp.nsk.su/~lee/programs/LiteRed/> | **GPL-2.0** | Not bundled; user-installed (or included in user's FIRE distribution) |
| **Kira** (`arXiv:2008.06494`, `arXiv:2505.20197`) & **FireFly** | <https://kira.hepforge.org>, <https://gitlab.com/kira-pyred/kira> | **GPL-3.0** | Not bundled; user-installed binary |
| **Fermat** | <http://home.bway.net/lewis/> | **Proprietary / freeware with organizational restrictions** (Robert H. Lewis; older v6.21 source snapshot released under GNU GPL) | Not bundled; optional external CAS invoked by user's Kira/FIRE install (`setup_deps.sh --with-extras` downloads the official binary from the author's site at install time) — users are responsible for license compliance |
| **FIRE (FIRE 6 / 6.5 / 7)** (`arXiv:1901.07808`, `arXiv:2311.02370`, `arXiv:2510.07150`) | <https://gitlab.srcc.msu.ru/feynmanintegrals/fire> | **GPL-2.0** | Not bundled; user-installed binary/package |
| **FLINT** | <https://flintlib.org>, <https://github.com/flintlib/flint> | **LGPL-3.0-or-later** | Not bundled; user-installed C library (used by HyperFLINT, Blade/FiniteFlow, and FIRE 7) |
| **GiNaC** (`cs/0004015`) | <https://www.ginac.de> | **GPL-2.0-or-later** | Not bundled; optional external C++ library / `ginsh` CLI used for numerical multiple-polylogarithm evaluation and Kira builds |
| **HyperFLINT** (C++17 backend for SubTropica) | <https://github.com/SubTropica/SubTropica/tree/main/HyperFLINT> | **MIT** (HyperFLINT source); native/static builds link **LGPL** libraries (**FLINT**, **GMP**, **MPFR** — see upstream `HyperFLINT/THIRD-PARTY-LICENSES`), plus optional `libomp` (Apache-2.0 WITH LLVM-exception) and `mimalloc` (MIT) | Not bundled; optional user-built or upstream add-on binary |
| **SubTropica Integral Library Data** (`library-bundled/`, `ui/library.json`) | <https://github.com/SubTropica/SubTropica> (`LICENSE-DATA`) | **CC BY-NC-SA 4.0 + No Machine Learning restriction** | **Strictly excluded** from FeynALL and all exported bundles; if installed separately by the user, FeynALL's optional SQLite cache and pure-Python `CNickelIndex` reader (`accel/cnickel.py`) index it locally in read-only mode with untrusted-data boundaries (symlink refusal, 4 MB/64 MB size caps, ANSI/control/bidi stripping, `UNTRUSTED_DATA_NOTICE`) without copying data into FeynALL |
| **Wolfram Mathematica / Wolfram Engine** | <https://www.wolfram.com> | **Proprietary / Commercial** (Wolfram Research, Inc.) | Not bundled; user-installed runtime |

### Additional Build-Time Libraries for Optional Native `AMFlow` `desolver` / `link`

If a user optionally compiles AMFlow's C++ differential-equation solver (`diffeq_solver/desolver`) or WSTP link (`diffeq_solver/link`) locally from upstream or `feynall-fast`, those local builds (never distributed by FeynALL) additionally link against external system libraries: **GMP** (LGPL-3.0 / GPL-2.0-or-later), **MPFR** (LGPL-3.0-or-later), **MPC** (LGPL-3.0-or-later), **Boost** (BSL-1.0), **yaml-cpp** (MIT), and **MPSolve** (GPL-3.0), plus the proprietary Wolfram WSTP Developer Kit for `link`.

---

## 3. Maintained Upstream Forks

FeynALL maintains two dedicated MIT-licensed upstream forks — preserving full upstream Git history and copyrights — for portability and bug fixes:

- **[`SubTropica/SubTropica`](https://github.com/SubTropica/SubTropica) → [`Guns160/SubTropica`](https://github.com/Guns160/SubTropica/tree/feynall)** (branch `feynall`): MIT-licensed code preserving upstream copyright and Git history; upstream `library-bundled/` data remains untouched under CC BY-NC-SA 4.0 (No Machine Learning) and is never copied into `FeynALL`.
- **[`multiloop-pku/amflow`](https://gitlab.com/multiloop-pku/amflow) → [`Guns160/AMFlow`](https://github.com/Guns160/AMFlow/tree/feynall)** (branch `feynall`): MIT-licensed fork preserving full upstream Git history and copyright.

---

## 4. Scientific Attribution

When publishing physics results obtained with FeynALL, please cite FeynALL ([CITATION.cff](CITATION.cff)) alongside every upstream physics and mathematics package invoked in your calculation. Ready-to-use BibTeX entries are provided in [CITATIONS.bib](CITATIONS.bib).
