# Task `05_hqet_2loop_j9`: Two-Loop HQET Linear-Propagator Master Integral $J_9$ ($\epsilon^{-4}\dots\epsilon^{-1}$)

## Objective

Evaluate the two-loop mixed timelike-lightlike Wilson-line (HQET/SCET) integral $J_9$ across the four Laurent pole orders $\epsilon^{-4}, \epsilon^{-3}, \epsilon^{-2}, \epsilon^{-1}$ at the fixed kinematic point $a_{12} = 1/2$, $y = 1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescriptions on all propagators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$G(a_1, \dots, a_9) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3} D_4^{a_4} D_5^{a_5} D_6^{a_6} D_7^{a_7} D_8^{a_8} D_9^{a_9}}.$$
- **Propagator basis** (3 quadratic massless gluon propagators + 6 linear/eikonal propagators):
  $$\begin{aligned}
  D_1 &= k_1^2, & D_2 &= k_2^2, & D_3 &= (k_1 + k_2)^2, \\
  D_4 &= v_1\cdot k_1 - 1, & D_5 &= v_2\cdot k_2 - 1, & D_6 &= -\beta\cdot (k_1 + k_2), \\
  D_7 &= v_2\cdot k_1, & D_8 &= \beta\cdot k_2, & D_9 &= v_1\cdot k_2.
  \end{aligned}$$
- **Target integral**:
  $$J_9 \equiv G(1, 1, 1, 1, 1, 1, -1, 0, 0) = \sum_{k=-4}^{-1} c_k\, \epsilon^k + \mathcal{O}(\epsilon^0).$$
- **External kinematics**:
  $$v_1^2 = 1, \quad v_2^2 = 1, \quad \beta^2 = 0, \quad v_1\cdot \beta = -y, \quad v_2\cdot \beta = -1, \quad v_1\cdot v_2 = -\frac{1}{2}\left(a_{12} + \frac{1}{a_{12}}\right),$$
  evaluated at the rational kinematic point $a_{12} = 1/2$, $y = 1$ (so $v_1\cdot v_2 = -5/4$, $v_1\cdot\beta = -1$, $v_2\cdot\beta = -1$).

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `j9_eps_m4`
- `j9_eps_m3`
- `j9_eps_m2`
- `j9_eps_m1`
