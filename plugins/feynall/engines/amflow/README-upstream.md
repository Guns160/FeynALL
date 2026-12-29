AMFlow 2.0
==========

#### Descriptions

This is a proof-of-concept implementation of the auxiliary mass flow method, which can evaluate Feynman loop integrals and/or phase-space integrations, with arbitrary number of loops and external legs, in arbitrary spacetime dimension, at arbitrary kinematic point, to arbitrary precision. The only input for this implementation is the integration-by-parts reduction table for relevant integrals.

The auxiliary mass flow method computes integrals by: 1) introducing an auxiliary mass parameter to some of the propagator denominators to obtain an auxiliary family, 2) setting up closed differential equations for the master integrals in this family with respect to the auxiliary parameter, taking advantage of integration-by-parts reduction, 3) and solving the differential equations numberically with boundary conditions chosen at the infinity, where all integrals become linear combinations of simpler ones. These simpler boundary integrals also have similar structures and can be again evaluated using this method. Therefore, zero-input of boundary conditions can be realized with the iterative applications of this method.

As a by product, this tool also provides a solver for ordinary differential equations with user-provided differential equations and boundary conditions. See the instructions for installation below.

#### References

About this tool:
- Xiao Liu and Yan-Qing Ma. AMFlow: a Mathematica package for Feynman integrals computation via Auxiliary Mass Flow. [Comput. Phys. Commun. 283 (2023) 108565][arXiv: 2201.11669]
- Rui-Jun Huang, Xiao Liu and Yan-Qing Ma. AMFlow 2.0: significant algorithmic and software improvements for Feynman integral evaluation. [arXiv: 2607.08477]

About the auxiliary mass flow method towards loop integrals:
- Xiao Liu, Yan-Qing Ma and Chen-Yu Wang. A systematic and efficient method to compute multi-loop master integrals. [Phys. Lett. B 779 (2018) 353-357][arXiv: 1711.09572]
- Xiao Liu and Yan-Qing Ma. Multiloop corrections for collider processes using auxiliary mass flow. [Phys. Rev. D 105 (2022) 5, L051503][arXiv: 2107.01864]
- Zhi-Feng Liu and Yan-Qing Ma. Determining Feynman integrals with only input from linear algebra. [Phys. Rev. Lett. 129 (2022) 22, 222001][arXiv: 2201.11637]

About the auxiliary mass flow method towards phase-space integrals:
- Xiao Liu, Yan-Qing Ma, Wei Tao and Peng Zhang. Calculation of Feynman loop integration and phase-space integration via auxiliary mass flow. [Chin. Phys. C 44 (2020) 1, 013115][arXiv: 2009.07987]

About the extension towards loop integrals with linear propagators:
- Zhi-Feng Liu and Yan-Qing Ma. Automatic computation of Feynman integrals containing linear propagators via auxiliary mass flow. [Phys. Rev. D 105 (2022) 7, 074003][arXiv: 2201.11636]

About the Hidding-Usovitsch approach (for users who use the "FT" recursion mode):
- Martijn Hidding and Johann Usovitsch. Feynman parameter integration through differential equations. [Phys. Rev. D 108 (2023) 3, 036024][arXiv: 2206.14790]

IBP interfaces
==============

In general, this tool depends on external programs to do integration-by-parts reductions. Currently, interfaces to Blade, FiniteFlow+LiteRed, FIRE+LiteRed and Kira are provided. Interfaces to any other programs can be added freely by users according to their own requirements.

#### Blade

If Blade is preferred, the user should first install:
 - Blade (https://gitlab.com/multiloop-pku/blade/).

Then reset the variable listed in ibp_interface/Blade/install.m:
 - $BladePath, as path to [Blade.wl], e.g., "<path-to-local-install>/blade".

#### FiniteFlow+LiteRed

If FiniteFlow+LiteRed is preferred, the user should first install:
 - FiniteFlow (https://github.com/peraro/finiteflow/);
 - LiteIBP.m (https://github.com/peraro/finiteflow-mathtools/);
 - LiteRed v1.83 or later (https://www.inp.nsk.su/~lee/programs/LiteRed/).

Then reset the variables listed in ibp_interface/FiniteFlow/install.m:
 - $FFPath, as path to [FiniteFlow.m], e.g., "<path-to-local-install>/finiteflow-master/mathlink";
 - $FFLibraryPath, as path to [fflowmlink.so] in Linux or [fflowmlink.dylib] in MacOS, e.g., "<path-to-local-install>/finiteflow-master";
 - $LiteIBPPath, as path to [LiteIBP.m], e.g., "<path-to-local-install>/finiteflow-mathtools-master/packages";
 - $LiteRedPath, as path to [LiteRed.m], e.g., "<path-to-local-install>/LiteRed".

#### FIRE+LiteRed

If FIRE+LiteRed is preferred, the user should first install:
 - FIRE, version 7 or later (https://gitlab.srcc.msu.ru/feynmanintegrals/fire).

Note that LiteRed (https://www.inp.nsk.su/~lee/programs/LiteRed/) has been provided in the FIRE distribution, so the user doesn't have to install LiteRed.

Then reset the variables listed in ibp_interface/FIRE+LiteRed/install.m:
 - $FIREInstallationDirectory, as the installation directory of FIRE, e.g., "<path-to-local-install>/fire/FIRE7";
 - $FIREVersion, as the version of FIRE, which should be an integer, e.g., 7.

#### Kira

If Kira is preferred, the user should first install:
 - Kira v3.0 or later (https://kira.hepforge.org/);
 - Fermat (http://home.bway.net/lewis/);
 - Ratarcer (optional) (https://github.com/magv/ratracer).

Then reset the variables listed in ibp_interface/Kira/install.m:
 - $KiraExecutable, as path to Kira executable, e.g., "<path-to-local-install>/kira-3.1";
 - $FermatExecutable, as path to Fermat executable, e.g., "<path-to-local-install>/ferl6/fer64";
 - $RatracerExecutable (optional), as path to Ratracer executable, e.g., "<path-to-local-install>/ratracer".

Installation of high-performance differential equation solver
=============================================================

From version 2.0, the package provides a high-performance differential equation solver written in C++ and a Wolfram Symbolic Transfer Protocol (WSTP) link for Mathematica interface. This includes a standalone binary `desolver` operating on yaml configuration files and a binary `link` for the WSTP interface.

This package defaults to use the C++ backend for `DESolver.m`. However, the user can set `SetAMFOptions["DESolver" -> "MMA"]` to use Mathematica differential equation solver exclusively. In this case, the user can skip the installation of `desolver` and `link` binaries.

#### Quick Start (auto_install.sh)

If internet access is available, the `auto_install.sh` script will automatically install the required dependencies and build the binaries.
```bash
cd diffeq_solver && chmod +x auto_install.sh
./auto_install.sh
```

Note that the `link` binary requires the Wolfram WSTP Developer Kit. It is typically located at:
- Linux: `/usr/local/Wolfram/Wolfram/<version>/SystemFiles/Links/WSTP/DeveloperKit/<architecture>`
- macOS: `/Applications/Wolfram.app/Contents/SystemFiles/Links/WSTP/DeveloperKit/<architecture>`

The `auto_install.sh` may not find it if it's not in default locations. In this case, please specify its path in the `config` file.

The script will:
- Create a `deps/` subdirectory in `diffeq_solver/`
- Install dependencies locally
- Add MPSolve to your PATH via `~/.bashrc` or `~/.zshrc`

After installation, verify everything works:
```bash
source ~/.bashrc # or source ~/.zshrc
cd check && chmod +x check_install.sh
./check_install.sh
```
This will test:
- MPSolve availability
- desolver binary with the AMFlow example
- (if Mathematica is available) link binary

Use `./check_install.sh --no-check-link` to skip the link binary check.

#### Building from Source

The user should first install `mpsolve` from the [MPSolve](https://github.com/robol/MPSolve) package.
Additionally, the following dependencies are required:
- GMP (https://gmplib.org/)
- MPFR (https://www.mpfr.org/)
- MPC (https://www.multiprecision.org/mpc/)
- Boost >= 1.83 (https://www.boost.org/)
- yaml-cpp (https://github.com/jbeder/yaml-cpp)

After installing dependencies, specify path to them in the `config` file (if not in system path), and then run:
```bash
make
```
to build both the C++ solver and the WSTP link executable. Use the `-j N` argument to use `N` parallel cores for building. Use `make desolver` or `make link` to build either of them.

Usage
=====

Several examples are provided to explain the basic usage of this tool, in examples/
 - automatic_loop - introduction to automatic evaluation of Feynman loop integrals;
 - automatic_phasespace - introduction to automatic evaluation of phase-space integrations;
 - automatic_vs_manual - introduction to automatic evaluation, and also manual evaluation in case that the automatic evaluation cannot give satisfactory results, including options setting, computing with given spacetime dimension values and fitting;
 - complex_kinematics - introduction to automatic evaluation at complex kinematic points;
 - differential_equation_solver - introduction to usage of differential equations solver, including validation of the results and computation of asymptotic expansions;
 - differential_equation_solver_cpp - introduction to new C++ functionalities via WSTP and via standalone binary;
 - feynman_prescription - introduction to user-defined Feynman prescription;
 - linear_propagator - introduction to automatic evaluation of integrals with linear propagators;
 - spacetime_dimension - introduction to automatic evaluation with arbitrary spacetime dimension;
 - user_defined_amfmode - introduction to user defined mode to insert eta;
 - user_defined_ending - introduction to user defined ending systems and boundary integrals when performing manual computation.

A folder named "backup" is attached in each example, which contains some outputs during the evaluations serving as benchmarks.

NOTE for prefactor: $1/(i \pi^{D/2})$ for each loop ($-1/(i \pi^{D/2})$ for each loop with -i0 prescription) and $\delta_+(p^2-m^2)/(2 \pi)^{D-1}$ for each integrated final state particle, where $D = D_0-2\epsilon$ with $D_0 = 4$ by default is the spacetime dimension and $p (m)$ is the momentum (mass) of the corresponding particle. Please see also https://gitlab.com/multiloop-pku/amflow/-/issues/1 for clarification.

## Contact
For questions and updates, use the upstream AMFlow project page:
https://gitlab.com/multiloop-pku/amflow
