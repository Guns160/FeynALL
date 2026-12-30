# Task `37_2l_double_triangle_box`: Two-Loop Massless Five-Propagator Four-Point Integral ($\epsilon^{-2} \dots \epsilon^{0}$)

## Objective

Evaluate the $\epsilon^{-2}$, $\epsilon^{-1}$, and $\epsilon^{0}$ Laurent coefficients of the two-loop five-propagator massless four-point on-shell scalar Feynman integral at the symmetric Euclidean point $s = t = -1$ ($u = -s - t = 2$).

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescription on every propagator.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$\text{DT}_4(a_1, \dots, a_5) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3} D_4^{a_4} D_5^{a_5}}.$$
- **Propagator basis**:
  $$\begin{aligned}
  D_1 &= k_1^2 + i0, & D_2 &= (k_1 + p_1)^2 + i0, & D_3 &= (k_2 + p_1 + p_2)^2 + i0, \\
  D_4 &= (k_2 + p_1 + p_2 + p_3)^2 + i0, & D_5 &= (k_1 - k_2)^2 + i0.
  \end{aligned}$$
- **Target integral**:
  $$\text{DT}_4(1, 1, 1, 1, 1) = \frac{c_{-2}}{\epsilon^2} + \frac{c_{-1}}{\epsilon} + c_0 + \mathcal{O}(\epsilon).$$
- **External kinematics**:
  $$p_1^2 = p_2^2 = p_3^2 = (p_1 + p_2 + p_3)^2 = 0, \quad s = (p_1 + p_2)^2 = -1, \quad t = (p_2 + p_3)^2 = -1.$$

## Deliverable

Compute the requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `dt4_eps_m2`
- `dt4_eps_m1`
- `dt4_eps_0`
