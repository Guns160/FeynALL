# Task `46_1l_hqet_heavy_light`: One-Loop HQET Heavy-Light Propagator Integral

## Objective

Evaluate the one-loop HQET heavy-light scalar integral $I_{\text{hl}}(1,1)$ at unit timelike velocity $v^2 = 1$ ($v^0 > 0$) and residual energy $\omega = -1/2$ across the Laurent orders $\epsilon^{-1}, \epsilon^0, \epsilon^1, \epsilon^2$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescriptions on all propagators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_{\text{hl}}(a_1, a_2) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2}}.$$
- **Propagators**:
  $$D_1 = k^2 + i0, \qquad D_2 = v \cdot k + \omega + i0.$$
- **External kinematics**: $v^2 = 1$, $v^0 > 0$, $\omega = -1/2$.
- **Target integral**:
  $$I_{\text{hl}}(1,1) = \sum_{n=-1}^{2} c_n\, \epsilon^n + \mathcal{O}(\epsilon^3).$$

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `hqet_1l_hl_eps_m1`
- `hqet_1l_hl_eps_0`
- `hqet_1l_hl_eps_p1`
- `hqet_1l_hl_eps_p2`
