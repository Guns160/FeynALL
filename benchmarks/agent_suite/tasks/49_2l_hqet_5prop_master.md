# Task `49_2l_hqet_5prop_master`: Two-Loop HQET Five-Propagator Integral

## Objective

Evaluate the two-loop HQET five-propagator scalar integral $I_{\text{5p}}(1,1,1,1,1)$ at unit timelike velocity $v^2 = 1$ ($v^0 > 0$) and residual energy $\omega = -1/2$ across the Laurent orders $\epsilon^{-2}, \epsilon^{-1}, \epsilon^0, \epsilon^1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescriptions on all propagators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_{\text{5p}}(a_1, a_2, a_3, a_4, a_5) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3} D_4^{a_4} D_5^{a_5}}.$$
- **Propagators**:
  $$\begin{aligned}
  D_1 &= k_1^2 + i0, & D_2 &= k_2^2 + i0, & D_3 &= (k_1 - k_2)^2 + i0, \\
  D_4 &= v \cdot k_1 + \omega + i0, & D_5 &= v \cdot k_2 + \omega + i0.
  \end{aligned}$$
- **External kinematics**: $v^2 = 1$, $v^0 > 0$, $\omega = -1/2$.
- **Target integral**:
  $$I_{\text{5p}}(1,1,1,1,1) = \sum_{n=-2}^{1} c_n\, \epsilon^n + \mathcal{O}(\epsilon^2).$$

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `hqet_2l_5p_eps_m2`
- `hqet_2l_5p_eps_m1`
- `hqet_2l_5p_eps_0`
- `hqet_2l_5p_eps_p1`
