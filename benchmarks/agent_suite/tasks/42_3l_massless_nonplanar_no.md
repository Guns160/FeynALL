# Task `42_3l_massless_nonplanar_no`: Three-Loop Massless Nonplanar Two-Point Integral ($\epsilon^{0}$)

## Objective

Evaluate the finite $\mathcal{O}(\epsilon^{0})$ value of the three-loop eight-propagator massless nonplanar two-point scalar Feynman integral at the Euclidean kinematic point $p^2 = -1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescription on every propagator.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$\text{NO}_0(a_1, \dots, a_8) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_3}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} \cdots D_8^{a_8}}.$$
- **Propagator basis**:
  $$\begin{aligned}
  D_1 &= k_1^2 + i0, & D_2 &= (k_1 - p)^2 + i0, & D_3 &= k_2^2 + i0, & D_4 &= (p - k_2 - k_3)^2 + i0, \\
  D_5 &= (k_2 + k_3)^2 + i0, & D_6 &= k_3^2 + i0, & D_7 &= (k_1 - k_2)^2 + i0, & D_8 &= (p - k_1 - k_3)^2 + i0.
  \end{aligned}$$
- **Target integral**:
  $$\text{NO}_0(1, 1, 1, 1, 1, 1, 1, 1) = c_0 + \mathcal{O}(\epsilon).$$
- **External kinematics**:
  $$p^2 = -1.$$

## Deliverable

Compute the requested observable listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `no3l_eps_0`
