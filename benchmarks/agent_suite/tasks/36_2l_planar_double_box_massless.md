# Task `36_2l_planar_double_box_massless`: Two-Loop Planar Massless On-Shell Double-Box Integral ($\epsilon^{-4}\dots\epsilon^{0}$)

## Objective

Evaluate the two-loop planar massless seven-propagator on-shell four-point double-box scalar Feynman integral across the Laurent orders $\epsilon^{-4}, \epsilon^{-3}, \epsilon^{-2}, \epsilon^{-1}, \epsilon^{0}$ at the symmetric Euclidean kinematic point $s = -1$, $t = -1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescription on every propagator.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$\text{DB}_P(a_1, \dots, a_7) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3} D_4^{a_4} D_5^{a_5} D_6^{a_6} D_7^{a_7}}.$$
- **Propagator basis**:
  $$\begin{aligned}
  D_1 &= k_1^2 + i0, & D_2 &= (k_1 + p_1)^2 + i0, & D_3 &= (k_1 + p_1 + p_2)^2 + i0, \\
  D_4 &= (k_2 + p_1 + p_2)^2 + i0, & D_5 &= (k_2 - p_4)^2 + i0, & D_6 &= k_2^2 + i0, \\
  D_7 &= (k_1 - k_2)^2 + i0.
  \end{aligned}$$
- **Target integral**:
  $$\text{DB}_P(1, 1, 1, 1, 1, 1, 1) = \sum_{k=-4}^{0} c_k\, \epsilon^k + \mathcal{O}(\epsilon^1).$$
- **External kinematics** (all external momenta incoming, $p_1 + p_2 + p_3 + p_4 = 0$):
  $$p_1^2 = p_2^2 = p_3^2 = p_4^2 = 0, \qquad s = (p_1 + p_2)^2 = -1, \qquad t = (p_2 + p_3)^2 = -1,$$
  so $p_1 \cdot p_2 = -1/2$, $p_2 \cdot p_3 = -1/2$, $p_1 \cdot p_3 = 1$, and $u = (p_1 + p_3)^2 = 2$.

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `dbox_eps_m4`
- `dbox_eps_m3`
- `dbox_eps_m2`
- `dbox_eps_m1`
- `dbox_eps_0`
