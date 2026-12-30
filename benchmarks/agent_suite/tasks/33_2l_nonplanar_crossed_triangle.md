# Task `33_2l_nonplanar_crossed_triangle`: Two-Loop Nonplanar Crossed Massless One-Off-Shell Triangle Integral ($\epsilon^{-4}\dots\epsilon^{0}$)

## Objective

Evaluate the two-loop nonplanar crossed massless six-propagator triangle scalar Feynman integral with two lightlike external momenta $p_1, p_2$ and one spacelike off-shell external momentum $q = -(p_1 + p_2)$ across the Laurent orders $\epsilon^{-4}, \epsilon^{-3}, \epsilon^{-2}, \epsilon^{-1}, \epsilon^{0}$ at $q^2 = -1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescription on every propagator.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$T_{\text{NP}}(a_1, \dots, a_6) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3} D_4^{a_4} D_5^{a_5} D_6^{a_6}}.$$
- **Propagator basis**:
  $$\begin{aligned}
  D_1 &= k_1^2 + i0, & D_2 &= (k_1 - p_1)^2 + i0, & D_3 &= k_2^2 + i0, \\
  D_4 &= (k_2 - p_2)^2 + i0, & D_5 &= (k_1 - k_2 + p_2)^2 + i0, & D_6 &= (k_2 - k_1 + p_1)^2 + i0.
  \end{aligned}$$
- **Target integral**:
  $$T_{\text{NP}}(1, 1, 1, 1, 1, 1) = \sum_{k=-4}^{0} c_k\, \epsilon^k + \mathcal{O}(\epsilon^1).$$
- **External kinematics**:
  $$p_1^2 = 0, \quad p_2^2 = 0, \quad (p_1 + p_2)^2 = -1 \quad \bigl(p_1 \cdot p_2 = -1/2\bigr).$$

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `nptri_eps_m4`
- `nptri_eps_m3`
- `nptri_eps_m2`
- `nptri_eps_m1`
- `nptri_eps_0`
