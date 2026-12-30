# Task `10_qcd_vector_current_2loop_massive`: Massive Heavy-Quark Vector Current Vacuum Polarization Moments (1-Loop & 2-Loop QCD)

## Objective

Compute from first principles — starting from $SU(N_c)$ QCD with one massive heavy quark $Q$ coupled to the color-singlet vector current $j^\mu(x) = \bar{Q}(x)\gamma^\mu Q(x)$ (accompanying model file [`models/qcd_heavy_vector.fr`](models/qcd_heavy_vector.fr)) — the exact **1-loop ($\mathcal{O}(\alpha_s^0)$)** and **2-loop ($\mathcal{O}(\alpha_s/\pi)$)** low-$q^2$ Taylor moments $C_1$ and $C_2$ of the heavy-quark vector vacuum polarization function $\Pi_V(q^2)$, in both the **on-shell pole mass** ($M_Q$) and **$\overline{\text{MS}}$ mass** ($\bar{m}_Q(\mu)$ at $\mu = \bar{m}_Q(\bar{m}_Q)$) schemes.

## Exact Definitions & Conventions

- **Metric & regularization**: Minkowski metric $(+,-,-,-)$, dimensional regularization $d = 4 - 2\epsilon$, loop measure $\frac{e^{\gamma_E \epsilon} d^d k}{i\pi^{d/2}}$ per loop.
- **Correlator & Lorentz decomposition** (setting unit quark charge $Q_Q = 1$, normalized by $\Pi_V(0) = 0$):
  $$\Pi^{\mu\nu}(q) = i \int d^4 x\, e^{i q\cdot x} \langle 0 | T\, j^\mu(x)\, j^\nu(0) | 0 \rangle = (-q^2 g^{\mu\nu} + q^\mu q^\nu)\, \Pi_V(q^2).$$
- **Low-$q^2$ moment expansion** ($N_c = 3$ overall color multiplicity):
  $$\Pi_V(q^2) = \frac{3}{16\pi^2} \sum_{n \ge 1} C_n^{\text{OS}}\, z^n = \frac{3}{16\pi^2} \sum_{n \ge 1} \bar{C}_n\, \bar{z}^n, \qquad z \equiv \frac{q^2}{4 M_Q^2}, \quad \bar{z} \equiv \frac{q^2}{4 \bar{m}_Q^2(\mu)}.$$
- **Perturbative and color expansion**:
  $$C_n = C_n^{(0)} + \frac{\alpha_s}{\pi}\, C_n^{(1)} + \mathcal{O}(\alpha_s^2), \qquad C_n^{(1)} = C_F\, C_{n,C_F}^{(1)},$$
  with $\overline{\text{MS}}$ moments evaluated at $\mu = \bar{m}_Q(\bar{m}_Q)$ and physical $SU(3)$ values $N_c = 3$, $C_F = 4/3$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `C1_0`
- `C2_0`
- `C1_1_OS_CF`
- `C1_1_OS_su3`
- `C2_1_OS_CF`
- `C2_1_OS_su3`
- `C1_1_MSbar_CF`
- `C1_1_MSbar_su3`
- `C2_1_MSbar_CF`
- `C2_1_MSbar_su3`
