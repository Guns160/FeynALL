# Task `50_1l_scet_cusp_angle`: One-Loop Timelike Cusp-Angle Integral

## Objective

Evaluate the one-loop two-velocity timelike Wilson-line scalar integral $I_{\text{cusp}}(1,1,1)$ at $v_1 \cdot v_2 = \cosh\theta = 5/4$ (equivalently $x = e^{-\theta} = 1/2$) and $\omega_1 = \omega_2 = -1/2$ across the Laurent orders $\epsilon^{-1}, \epsilon^0, \epsilon^1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescriptions on all propagators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_{\text{cusp}}(a_1, a_2, a_3) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3}}.$$
- **Propagators**:
  $$D_1 = k^2 + i0, \qquad D_2 = v_1 \cdot k + \omega_1 + i0, \qquad D_3 = v_2 \cdot k + \omega_2 + i0.$$
- **External kinematics**:
  $$v_1^2 = 1, \quad v_2^2 = 1, \quad v_1^0 > 0, \quad v_2^0 > 0, \quad v_1 \cdot v_2 = \frac{5}{4}, \quad \omega_1 = \omega_2 = -\frac{1}{2}.$$
- **Target integral**:
  $$I_{\text{cusp}}(1,1,1) = \sum_{n=-1}^{1} c_n\, \epsilon^n + \mathcal{O}(\epsilon^2).$$

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `scet_1l_cusp_eps_m1`
- `scet_1l_cusp_eps_0`
- `scet_1l_cusp_eps_p1`
