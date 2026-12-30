# Task `47_1l_hqet_massive_quark`: One-Loop HQET Massive-Quark Static Integral

## Objective

Evaluate the one-loop massive-quark static-line integral $I_{\text{mq}}(1,2)$ at unit mass $m = 1$, unit timelike velocity $v^2 = 1$ ($v^0 > 0$), and zero residual energy $\omega = 0$ across the Laurent orders $\epsilon^{-1}, \epsilon^0, \epsilon^1, \epsilon^2$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescriptions on all propagators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_{\text{mq}}(a_1, a_2) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{D_1^{a_1} D_2^{a_2}}.$$
- **Propagators** ($m = 1$, $\omega = 0$):
  $$D_1 = k^2 - 1 + i0, \qquad D_2 = v \cdot k + i0.$$
- **External kinematics**: $v^2 = 1$, $v^0 > 0$.
- **Target integral**:
  $$I_{\text{mq}}(1,2) = \sum_{n=-1}^{2} c_n\, \epsilon^n + \mathcal{O}(\epsilon^3).$$

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `hqet_1l_mq_eps_m1`
- `hqet_1l_mq_eps_0`
- `hqet_1l_mq_eps_p1`
- `hqet_1l_mq_eps_p2`
