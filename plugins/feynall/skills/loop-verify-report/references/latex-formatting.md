# Publication LaTeX & Reproducible Bundle Formatting Reference

## Mandatory Convention Banner in Every Report
Always print the exact conventions block at the top of `result.tex` and `result.md` so no reader has to guess prefactors:
- Metric signature: $(+,-,-,-)$
- Spacetime dimension: $d = 4 - 2\epsilon$
- Propagator prescription: $D_e = q_e^2 - m_e^2 + i0$
- Target loop measure: $\int_L^{\overline{\text{MS}}} \equiv e^{L\gamma_E\epsilon} \prod_{l=1}^L \int \frac{d^d k_l}{i\pi^{d/2}}$
- Explicit stripped prefactor (couplings $g_s^{2L}$, color invariants $C_F, C_A, T_F n_f$, external spinor/kinematic invariants, and $\frac{i^L e^{-L\gamma_E\epsilon}}{(4\pi)^{Ld/2}}$ QFT-to-$\overline{\text{MS}}$ factor).

## Verification Table Format
Include a compact order-by-order verification table in `result.md` / `result.tex`:

| Order | Analytic Coefficient | Analytic Numeric Value | AMFlow Numeric Value | Matching Digits | Status |
|---|---|---|---|---|---|
| $\epsilon^{-2}$ | `1/2` | `0.5000000000...` | `0.5000000000...` | `>30` | PASS |
| $\epsilon^{-1}$ | `5/4` | `1.2500000000...` | `1.2500000000...` | `>30` | PASS |
| $\epsilon^{0}$ | `11/8 + 5*Pi^2/12` | `5.4873351671...` | `5.4873351671...` | `>29` | PASS |

## Standalone Mathematica Reproducibility
Every exported bundle MUST include `reproduce_in_mathematica.wl` (100% 7-bit ASCII with `\:xxxx` path escapes if needed) that executes cleanly inside desktop Mathematica with zero FeynALL runtime dependency. When Tier C (`WriteNotebook` on Mathematica 15+) is available, optionally emit `result.nb` as an interactive companion.
