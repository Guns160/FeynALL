# Task `02_qed_electron_g2`: QED Electron Anomalous Magnetic Moment $a_e$ at 1-Loop and 2-Loop

## Objective

Compute the 1-loop and 2-loop anomalous magnetic moment of the electron $a_e = (g_e - 2)/2 = F_2(0)$ in single-flavor QED from first principles using the accompanying model file [`models/qed_electron.fr`](models/qed_electron.fr).

## Exact Definitions & Conventions

- **Process**: On-shell electromagnetic vertex $e(p_1) + \gamma^*(q) \to e(p_2)$ with $p_1^2 = p_2^2 = m_e^2$ and $q = p_2 - p_1 \to 0$.
- **Form-factor decomposition**:
  $$\bar{u}(p_2)\,\Gamma^\mu(p_2, p_1)\,u(p_1) = \bar{u}(p_2)\left[\gamma^\mu F_1(q^2) + \frac{i\sigma^{\mu\nu} q_\nu}{2 m_e} F_2(q^2)\right] u(p_1), \qquad \sigma^{\mu\nu} = \frac{i}{2}[\gamma^\mu, \gamma^\nu].$$
- **Perturbative expansion**:
  $$a_e = F_2(0) = A_1^{(2)}\left(\frac{\alpha}{\pi}\right) + A_1^{(4)}\left(\frac{\alpha}{\pi}\right)^2 + \mathcal{O}\left(\left(\frac{\alpha}{\pi}\right)^3\right),$$
  where $\alpha = e^2/(4\pi)$ is the physical Thomson fine-structure constant renormalized on-shell at $q^2 = 0$, and $m_e$ is the electron pole mass.
- **2-loop decomposition**: Separate $A_1^{(4)} = A_{1,\text{photonic}}^{(4)} + A_{1,\text{VP}}^{(4)}$ into the quenched (no closed fermion loop) contribution and the closed electron vacuum-polarization loop contribution.
- **Regularization**: Dimensional regularization $d = 4 - 2\epsilon$ in Minkowski metric $(+,-,-,-)$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `a_e_1loop`
- `a_e_2loop_total`
- `a_e_2loop_vp_electron`
- `a_e_2loop_photonic`
