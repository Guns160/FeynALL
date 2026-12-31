# FeynALL bundled SubTropica patch

This optional source bundle patches SubTropica 2.0.0 (MIT source-only). It does
not install polymake or ship HyperFLINT binaries, `library-bundled/`, or
`ui/library.json`.

## Runtime checks and portability patches

- Polymake discovery checks `FEYNALL_POLYMAKE_PATH`, `~/.feynall/bin`, and
  `~/.local/bin` before SubTropica 2.0.0's `stDefaultBinary[{"polymake"}]`.
  The dependency probe computes a unit square and checks the actual `VERTICES`,
  `FACETS` and `MAXIMAL_CONES` rows. A banner, empty sections or a nonzero exit
  do not pass.
- `STtropicalDataOLD` and batch precomputation (`STTropicalDataPrecompute`) use
  unique script/output paths and `RunProcess` exit-code checks. Outputs must
  contain exactly four quoted fields in this order: `FACETS`, `VERTICES`,
  `MAXIMAL_CONES`, `AFFINE_HULL` (only the last may be empty). Integer matrices
  and braced cone indices are parsed strictly as data via `STpolyToMath`, never
  evaluated as Wolfram code (`ToExpression`). Only successful, validated results
  enter the tropical cache; a failed batch member does not invalidate its
  successful peers.
- HyperFLINT discovery checks `HyperFLINT/build-release`, `HyperFLINT/bin`
  and `HyperFLINT/dist/<arch>` beside this source before the add-on paclet.
  For a separate FeynALL installation it also checks
  `${FEYNALL_ENGINES_DIR:-~/.feynall/engines}/subtropica/feynall-fast/HyperFLINT/bin`
  before `~/.feynall/bin`. The CLI and LibraryLink candidates must have a
  native binary header (ELF/Mach-O/MZ), not a Git LFS pointer. LibraryLink
  still requires matching version and entry points.
- `stIsolateHFLRQ` and `stDefaultLRBackend` remain registered in `stnsLedger`
  for backward safety (isolating Apple Silicon 1.2.16 only, while leaving
  SubTropica 2.0.0 routing unchanged).
- All FeynALL-added `st*` helpers are registered in `stnsLedger` so package
  loading emits zero `General::stnsleak` warnings.

## SubTropica 2.0.0 highlights

- Supports `"Subtraction" -> Automatic | "Damped" | "Undamped"` on `STIntegrate`,
  `$STLastRoute`, `STAssembleNumeric[id, point]`, `STCGTable`, and the
  compatibility-graph reduction pipeline.
- **Sign-convention change in upstream v2.0.0**: `STSymanzik` now applies
  `stPropagatorSignPhase[Total[combinedExponents]]` (`(-1)^Round[n]` for integer
  `n`, `Exp[-I Pi n]` otherwise) directly to Form-2 propagator inputs
  (`SubTropica.wl` line 4104; line 4008 in unpatched upstream v2.0.0). Callers must NOT multiply v2.0.0 Form-2 results
  by an extra `(-1)^Total[a]` (which was only required on v1.2.x).

For a local smoke test, `STNewton[1 + x + y + x y, {x, y}, 30, True]` should
return four vertices, four facets and `"equations" -> {}`. A one-variable
call does not exercise polymake.

The Wolfram runtime sources (`SubTropica.wl`, `HyperIntica.wl`, `mzv.wl`,
`PolynomialQuotientFF.wl` and `Kernel/init.m`) remain MIT-licensed (see
`LICENSE`). `library-bundled/` and `ui/library.json` are excluded; their
upstream license is CC BY-NC-SA 4.0 No-ML (see `LICENSE-DATA`).
