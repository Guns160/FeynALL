# FeynALL bundled AMFlow runtime

This directory packages the MIT-licensed AMFlow 2.0 Wolfram runtime from the
upstream AMFlow project, together with its IBP adapters and the Wolfram
Language differential-equation solver. `AMFlow.m` resolves `DESolver.m` and
the optional C++ executable relative to this directory's `diffeq_solver/`
subdirectory; `DESolver.m` therefore lives beside that executable, not at the
package root.

The default is the pure Wolfram Language solver (`"DESolver" -> "MMA"`), so a
fresh installation does not require a private or platform-specific binary.
The previously built macOS ARM `desolver` is retained outside the distributable
bundle in a temporary quarantine directory. It is not published and its
private Homebrew/user paths must not be used as package configuration.

IBP reduction is an external dependency. The bundled `ibp_interface/` files
are adapters only; Blade, FIRE 7+, FiniteFlow with LiteIBP/LiteRed, or Kira
3.0+ with Fermat (Ratracer optional) must be installed and configured locally.
Each `install.m` is deliberately path-neutral. Configure it on the machine
that supplies the selected reducer, or define the documented variables before
loading the interface.

The upstream source and MIT license are recorded in `README-upstream.md` and
`LICENSE.md`. This bundle is a runtime distribution, not proof that every
numeric benchmark has been run through AMFlow. FeynALL result metadata must
state backend usage explicitly.
