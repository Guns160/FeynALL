# Task `39_3l_massless_banana`: Three-Loop Massless Four-Propagator Banana Integral ($\epsilon^{-2}\dots\epsilon^{2}$)

## Objective

Evaluate the three-loop massless two-point four-propagator banana scalar Feynman integral across the Laurent orders $\epsilon^{-2}, \epsilon^{-1}, \epsilon^{0}, \epsilon^{1}, \epsilon^{2}$ at the Euclidean kinematic point $p^2 = -1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescription on every propagator.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$B_{4,0}(a_1, a_2, a_3, a_4) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_3}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3} D_4^{a_4}}.$$
- **Propagator basis**:
  $$\begin{aligned}
  D_1 &= k_1^2 + i0, & D_2 &= k_2^2 + i0, \\
  D_3 &= k_3^2 + i0, & D_4 &= (k_1 + k_2 + k_3 - p)^2 + i0.
  \end{aligned}$$
- **Target integral**:
  $$B_{4,0}(1, 1, 1, 1) = \sum_{k=-2}^{2} c_k\, \epsilon^k + \mathcal{O}(\epsilon^3).$$
- **External kinematics**:
  $$p^2 = -1.$$

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `ban3l_eps_m2`
- `ban3l_eps_m1`
- `ban3l_eps_0`
- `ban3l_eps_p1`
- `ban3l_eps_p2`
