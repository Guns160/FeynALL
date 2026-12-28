# AMFlow 1.x & AMFlow 2.0 API Reference

## Canonical `AMFlowInfo` & `SolveIntegrals` Template
```wl
$CharacterEncoding = "UTF-8";
Get["/path/to/AMFlow/AMFlow.m"];

SetAMFOptions[
  "D0" -> 4,
  "RecursionMode" -> "AMF",   (* MUST be "AMF" for physical / timelike / linear propagators! *)
  "RefineBasis" -> True,
  "UseCache" -> True
];

AMFlowInfo["Family"] = n11fam;
AMFlowInfo["Loop"] = {k1, k2};
AMFlowInfo["Leg"] = {p, n};
AMFlowInfo["Conservation"] = {};
AMFlowInfo["Replacement"] = {p^2 -> mb^2, n^2 -> 0, p*n -> pn};
AMFlowInfo["Propagator"] = {
  k1^2, k2^2, (k1 + k2)^2, (k2 - p)^2 - mb^2, (k1 + p)^2 - mb^2, k1*n, k2*n
};
AMFlowInfo["Numeric"] = {mb -> 1, pn -> 1};
AMFlowInfo["NThread"] = 8;
AMFlowInfo["Prescription"] = {1, 1};           (* Length == Length[Loop] *)
AMFlowInfo["Cut"] = {0, 0, 0, 0, 0, 0, 0};     (* Length == Length[Propagator] *)

(* Target max eps order K=0 at L=2 loops -> epsorder = K + 2*L + 2 = 6 *)
sol = SolveIntegrals[{j[n11fam, 1, 0, 1, 1, 0, 0, 0]}, 30, 6];

(* Multiply bare AMFlow result by Exp[L*eps*EulerGamma] BEFORE truncating to K *)
resMSbar = Series[
  Normal[j[n11fam, 1, 0, 1, 1, 0, 0, 0] /. sol] * Exp[2 * eps * EulerGamma],
  {eps, 0, 0}
];
```

## AMFlow 2.0 Highlights (`arXiv:2607.08477`)
- **Compiled C++ `diffeq_solver`**: Default fast ODE integrator (`DESolver` using MPSolve, GMP, MPFR, MPC, Boost ≥ 1.83, yaml-cpp) via WSTP `link` or standalone YAML `desolver`. Fall back to `"DESolver" -> "MMA"` only on platforms without compiled C++ binaries and for lightweight integrals.
- **Performance options**: Enable `"RefineBasis" -> True`, `"UseCache" -> True`, and `"SkipReduction" -> True` when master integrals are already reduced in Stage 4.
- **Measure**: AMFlow always returns the **bare Minkowski** integral $\prod_{l=1}^L \int \frac{d^d k_l}{i\pi^{d/2}} \frac{1}{\prod_e (D_e + i0)^{\nu_e}}$ with exact Minkowski sign (`+1`) and **no** $e^{L\gamma_E\epsilon}$ factor.
