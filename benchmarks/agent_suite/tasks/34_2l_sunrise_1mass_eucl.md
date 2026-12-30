# Task `34_2l_sunrise_1mass_eucl`: Two-Loop One-Mass Sunrise Integral ($\epsilon^{-2}\dots\epsilon^{1}$)

## Objective

Evaluate the two-loop two-point sunrise scalar Feynman integral with one massive propagator ($m = 1$) and two massless propagators across the Laurent orders $\epsilon^{-2}, \epsilon^{-1}, \epsilon^{0}, \epsilon^{1}$ at the Euclidean kinematic point $p^2 = -1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescription on every propagator.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$S_{1m}(a_1, a_2, a_3) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3}}.$$
- **Propagator basis** (with $m = 1$):
  $$\begin{aligned}
  D_1 &= k_1^2 - 1 + i0, & D_2 &= k_2^2 + i0, & D_3 &= (k_1 + k_2 - p)^2 + i0.
  \end{aligned}$$
- **Target integral**:
  $$S_{1m}(1, 1, 1) = \sum_{k=-2}^{1} c_k\, \epsilon^k + \mathcal{O}(\epsilon^2).$$
- **External kinematics**:
  $$p^2 = -1, \quad m = 1.$$

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `sun1m_eps_m2`
- `sun1m_eps_m1`
- `sun1m_eps_0`
- `sun1m_eps_p1`
