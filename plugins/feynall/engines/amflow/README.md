# FeynALL bundled AMFlow runtime

This directory packages the MIT-licensed AMFlow 2.0 Wolfram runtime from the
upstream AMFlow project, together with its IBP adapters and the Wolfram
Language differential-equation solver. `AMFlow.m` resolves `DESolver.m` and
the optional C++ executable relative to this directory's `diffeq_solver/`
subdirectory; `DESolver.m` therefore lives beside that executable, not at the
package root.

The source-only bundle defaults to the pure Wolfram Language solver (`"DESolver" -> "MMA"`), so a
fresh installation does not require a private or platform-specific binary.
The optional C++ solver and WSTP binaries are not distributed. For a local
installation with `diffeq_solver/desolver` or `diffeq_solver/link`, the generator
auto-selects CPP. An explicit `de_solver` overrides detection. Remote scripts
default to MMA without probing the generator machine for worker binaries.

IBP reduction is an external dependency. The bundled `ibp_interface/` files
are adapters only; Blade, FIRE 7+, FiniteFlow with LiteIBP/LiteRed, or Kira
3.0+ with Fermat (Ratracer optional) must be installed and configured locally.
Each `install.m` is path-neutral. There is no need to edit the installed
package or to copy reducer sources into this directory.

## Using Blade with the numerical stage

Pass `options={"blade_dir": "/absolute/path/to/blade", "threads": 1,
"de_solver": "MMA"}` to `generate_script(stage="amflow", ...)`. The path is a
**directory on the worker** containing `Blade.wl` and the build-generated
`install.m`, not the path to either file. Alternatively set `FEYNALL_BLADE_DIR`
in the worker environment before launching the job. The explicit path wins.
Either path selects Blade unless an explicit `ibp_reducer` is supplied;
`blade_dir` combined with a different reducer is an error. Without either,
the script checks `~/.feynall/engines/blade` on the worker, then the matching
`apple-silicon/blade` or `linux/blade` subdirectory and its platform parent.
An explicitly empty `FEYNALL_BLADE_DIR` disables discovery. Run
`env_doctor(mode="verify", verify_blade=True)` on the worker to test two
exact bubble identities with a trusted build. If no installation or explicit reducer is selected, AMFlow
retains its `FiniteFlow+LiteRed` default. The default adapter prints
its own dependency checks at package initialization, even if switching to
Blade immediately afterwards. Check the subsequent `[FeynALL][AMFlow]
IBPReducer=` line and `ibp_reducer` in `master_integrals_numeric.json`.

For a standalone Wolfram script, evaluate these as separate expressions:

```wl
Get[FileNameJoin[{amflowDir, "AMFlow.m"}]];
Blade`$BladePath = bladeDir;
SetReductionOptions["IBPReducer" -> "Blade"];
```

Do not `Get` Blade into AMFlow's kernel: the adapter shares the `Blade` context
and starts its own processes. Even `threads=1` limits concurrency, not total
kernel launches. Use a fresh workspace for acceptance. Missing dependencies
must not be worked around by enabling `SkipReduction`.

## Nested Wolfram kernels

The bundled `feynall-v2.0-r3` runtime starts solution and reduction workers with
`-noinit`. Services in `Kernel/init.m` therefore stay in the interactive session.
The parent prints the last 4096 characters of a failed worker's stderr and
the path to its full `.err` log. An external installation selected by
`accel_profile(action="status")` can override the bundle. Update that checkout
or set `options.amflow_dir` to this directory and regenerate the job.

## Reproducible build and optional live checks (Apple Silicon)

The old GitLab `multiloop-pku/blade` README redirects to
[the maintained Gitee repository](https://gitee.com/multiloop-pku/blade).
From a source checkout or an exported plugin, `bash scripts/build_amflow_blade_macos.sh` fetches
pinned Blade and [FiniteFlow](https://github.com/peraro/finiteflow) sources,
then builds with one compiler process under `~/.feynall/engines/blade/apple-silicon`.
The script refuses to overwrite an existing directory. For a separate installation,
set `FEYNALL_BLADE_BUILD_ROOT` to a new absolute path and use its `blade/` child as `blade_dir`.
It needs Git, CMake, Apple Command Line Tools, an ARM64 Mathematica app with
MathLink headers and `libMLi4.a`, and existing Homebrew GMP, MPFR, FLINT and
libomp. Set `WOLFRAM_APP` to the app bundle if not `/Applications/Mathematica.app`.
The build neither starts a kernel nor installs into Wolfram or Homebrew. Keep
the whole printed directory together: dynamic libraries use absolute paths.
Temporary builds may disappear after reboot. Only build trusted dependencies.

For a **separate** live acceptance run with the repository's Python test
environment, set `FEYNALL_BLADE_DIR` to the printed Blade directory, then run
`FEYNALL_LIVE_AMFLOW=1 python -m pytest -q tests/test_amflow_adapter.py -k live_local_blade`.
The two local jobs run serially, with a 240-second deadline each. They check
an actual doubled-propagator reduction and a gauge-link differential equation,
not just the presence of packages. The requested precision is 20 digits,
with agreement checked to absolute tolerance `1e-18` through order 2 (padded
order 6). The unit-mass pair uses `Exp[EulerGamma eps] {-Gamma[eps-1], Gamma[eps]}`;
the spacelike gauge link `l^2, l*n+1` at `n^2=-1` uses the **bare** measure and
`4^(1-eps) Exp[I Pi eps] Gamma[1-eps] Gamma[2 eps-1]`. These are independent
references only, never substitutes for AMFlow output.

## Other adapters

Use the exact `ibp_reducer` directory names. The following process variables
are read only if the corresponding package symbol has not already been set:

- `FiniteFlow+LiteRed`: `FEYNALL_FFLOW_DIR`, `FEYNALL_FFLOW_LIBRARY_DIR`,
  `FEYNALL_LITEIBP_DIR`, `FEYNALL_LITERED_DIR` contain `FiniteFlow.m`,
  `fflowmlink` (platform shared library), `LiteIBP.m`, `LiteRed.m` respectively.
  Building Blade alone does not supply LiteIBP or LiteRed.
- `FIRE+LiteRed`: `FIRE_PATH` is the installation root (default FIRE 7).
- `Kira`: `FEYNALL_KIRA_EXECUTABLE`, `FERMATPATH`, and optionally
  `FEYNALL_RATRACER_EXECUTABLE` are executable paths. Do not use unverified
  Kira builds on Apple Silicon. These alternatives are not covered by the
  Blade live checks.

The upstream source and MIT license are recorded in `README-upstream.md` and
`LICENSE.md`. This bundle is a runtime distribution, not proof that every
numeric benchmark has been run through AMFlow. FeynALL result metadata must
state backend usage explicitly.
