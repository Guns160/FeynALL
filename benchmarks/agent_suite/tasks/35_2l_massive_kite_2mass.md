# Task `35_2l_massive_kite_2mass`: Two-Loop Two-Mass Kite Integral ($\epsilon^{0}$)

## Objective

Evaluate the finite $\mathcal{O}(\epsilon^{0})$ value of the two-loop five-propagator two-point kite scalar Feynman integral with two massive propagators of unit mass ($m = 1$) and three massless propagators at the Euclidean kinematic point $p^2 = -1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescription on every propagator.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$K_{2m}(a_1, \dots, a_5) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3} D_4^{a_4} D_5^{a_5}}.$$
- **Propagator basis** (with $m = 1$):
  $$\begin{aligned}
  D_1 &= k_1^2 - 1 + i0, & D_2 &= k_2^2 - 1 + i0, & D_3 &= (k_1 - p)^2 + i0, \\
  D_4 &= (k_2 - p)^2 + i0, & D_5 &= (k_1 - k_2)^2 + i0.
  \end{aligned}$$
- **Target integral**:
  $$K_{2m}(1, 1, 1, 1, 1) = c_0 + \mathcal{O}(\epsilon).$$
- **External kinematics**:
  $$p^2 = -1, \quad m = 1.$$

## Deliverable

Compute the requested observable listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `kite2m_eps_0`
