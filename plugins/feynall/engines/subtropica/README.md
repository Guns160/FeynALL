# FeynALL bundled SubTropica patch

This directory contains the patched `SubTropica.wl` source used by the FeynALL
runtime when the optional local engine bundle is enabled.

Changes are limited to runtime correctness:

- discover `FEYNALL_POLYMAKE_PATH`, `~/.feynall/bin/polymake`, and `~/.local/bin/polymake`;
- run a fresh `polytope` + `fan` geometry probe before accepting polymake;
- use argument-vector `RunProcess` for polymake scripts, so non-ASCII workspaces do not corrupt paths;
- reject Git-LFS pointer files when selecting HyperFLINT LibraryLink candidates.

The bundle includes the required MIT-licensed Wolfram runtime siblings (`HyperIntica.wl`, `mzv.wl`, `PolynomialQuotientFF.wl`, and `Kernel/init.m`). The `library-bundled/` data remains excluded.

The Wolfram source remains MIT-licensed. `library-bundled/` data is deliberately
not included; it remains under the upstream CC BY-NC-SA 4.0 No-ML license.
