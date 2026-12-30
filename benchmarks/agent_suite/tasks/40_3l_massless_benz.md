# Task `40_3l_massless_benz`: Three-Loop Massless $K_4$ Wheel Two-Point Integral ($\epsilon^{-2} \dots \epsilon^{-1}$)

## Objective

Evaluate the $\epsilon^{-2}$ and $\epsilon^{-1}$ Laurent coefficients of the three-loop six-propagator massless $K_4$ (wheel) two-point scalar Feynman integral at the Euclidean kinematic point $p^2 = -1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescription on every propagator.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$W_{3,0}(a_1, \dots, a_6) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_3}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} \cdots D_6^{a_6}}.$$
- **Propagator basis**:
  $$\begin{aligned}
  D_1 &= k_1^2 + i0, & D_2 &= k_2^2 + i0, & D_3 &= (p - k_1 - k_2)^2 + i0, \\
  D_4 &= k_3^2 + i0, & D_5 &= (k_1 - k_3 - p)^2 + i0, & D_6 &= (k_2 + k_3)^2 + i0.
  \end{aligned}$$
- **Target integral**:
  $$W_{3,0}(1, 1, 1, 1, 1, 1) = \frac{c_{-2}}{\epsilon^2} + \frac{c_{-1}}{\epsilon} + \mathcal{O}(\epsilon^0).$$
- **External kinematics**:
  $$p^2 = -1.$$

## Deliverable

Compute the requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `w3_eps_m2`
- `w3_eps_m1`
