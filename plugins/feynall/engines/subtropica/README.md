# FeynALL bundled SubTropica patch

This optional source bundle patches SubTropica 1.2.16. It does not install
polymake or ship HyperFLINT binaries.

## Runtime checks

- Polymake discovery checks `FEYNALL_POLYMAKE_PATH`, `~/.feynall/bin`,
  `~/.local/bin`, Homebrew and `PATH`. The dependency probe computes a unit
  square and checks the actual `VERTICES`, `FACETS` and `MAXIMAL_CONES` rows.
  A banner, empty sections or a nonzero exit do not pass.
- `STNewton` and batch precomputation use unique script/output paths. The
  result must contain exactly four quoted fields in this order: `FACETS`,
  `VERTICES`, `MAXIMAL_CONES`, `AFFINE_HULL`. Only the last may be empty.
  Integer matrices and braced cone indices are parsed as data, not evaluated
  as Wolfram code. Only successful, validated results enter the tropical
  cache; a failed batch member does not invalidate its successful peers.
- HyperFLINT discovery checks `HyperFLINT/build-release`, `HyperFLINT/bin`
  and `HyperFLINT/dist/<arch>` beside this source before the add-on paclet.
  For a separate FeynALL installation it also checks
  `${FEYNALL_ENGINES_DIR:-~/.feynall/engines}/subtropica/feynall-fast/HyperFLINT/bin`
  before `~/.feynall/bin`. The CLI and LibraryLink candidates must have a
  native binary header, not a Git LFS pointer. LibraryLink still requires
  matching version and entry points.
- Apple Silicon 上的 HyperFLINT 1.2.16 曾在 `find_lr_orders` 中导致内核崩溃。
  内置引擎默认用 HyperIntica 搜索积分次序，并阻止单次和批量搜索调用该进程内接口。
  显式要求原生搜索时，只有原有策略允许的 CLI 子进程路径可用，否则返回失败。
  Stage 5a 模板在 Apple Silicon 上即使显式选择 HyperFLINT 积分也使用 HyperIntica
  搜索，结果中的 `lr_order_backend` 单独记录该选择。此隔离不修复外部 C++ 库本身。

For a local smoke test, `STNewton[1 + x + y + x y, {x, y}, 30, True]` should
return four vertices, four facets and `"equations" -> {}`. A one-variable
call does not exercise polymake.

The Wolfram runtime sources (`SubTropica.wl`, `HyperIntica.wl`, `mzv.wl`,
`PolynomialQuotientFF.wl` and `Kernel/init.m`) remain MIT-licensed.
`library-bundled/` is excluded; its upstream license is CC BY-NC-SA 4.0 No-ML.
