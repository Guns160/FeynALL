# Task `04_higgs_gamma_gamma_2loop`: Heavy-Quark Induced $H \to \gamma\gamma$ Matching (1-Loop & 2-Loop QCD)

## Objective

Compute from first principles the 1-loop (LO) and 2-loop (NLO QCD) heavy-top-quark-mediated $H \to \gamma\gamma$ decay amplitude in the heavy-mass expansion $\tau = M_H^2 / (4 M_t^2) \ll 1$ through $\mathcal{O}(\tau^2)$ using the accompanying model file [`models/higgs_top_qcd_qed.fr`](models/higgs_top_qcd_qed.fr).

## Exact Definitions & Conventions

- **Process**: $H(p_1 + p_2) \to \gamma(p_1, \mu) + \gamma(p_2, \nu)$ with on-shell external photons ($p_1^2 = p_2^2 = 0$, $2 p_1\cdot p_2 = M_H^2$) and heavy top quark pole mass $M_t$ ($N_c = 3$, $C_F = 4/3$, $Q_t = 2/3$, fixed VEV $v$) in dimensional regularization $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$.
- **Amplitude normalization**: Dropping longitudinal terms orthogonal to physical photon polarizations,
  $$i\mathcal{M}^{\mu\nu} = -i\,\frac{2 N_c \alpha Q_t^2}{3\pi v}\,\left[(p_1\cdot p_2) g^{\mu\nu} - p_2^\mu p_1^\nu\right] \left[ F_0(\tau) + \frac{\alpha_s}{\pi} F_1(\tau) + \mathcal{O}(\alpha_s^2) \right], \qquad \tau \equiv \frac{M_H^2}{4 M_t^2}.$$
- **Heavy-mass expansion** through $\mathcal{O}(\tau^2)$:
  $$F_0(\tau) = F_{0,0} + F_{0,1}\,\tau + F_{0,2}\,\tau^2 + \mathcal{O}(\tau^3), \qquad F_1(\tau) = F_{1,0} + F_{1,1}\,\tau + F_{1,2}\,\tau^2 + \mathcal{O}(\tau^3),$$
  with $F_1(\tau) = C_F\, F_{1, C_F}(\tau)$ and $M_t$ renormalized in the on-shell (pole) scheme.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `F0_tau0`
- `F0_tau1`
- `F0_tau2`
- `F1_tau0_CF`
- `F1_tau0_su3`
- `F1_tau1_su3`
- `F1_tau2_su3`
