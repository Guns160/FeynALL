# Task `08_scalar_phi4_beta_1_2_3loop`: Real Scalar $\phi^4$ Beta Function (1–3 Loop) & Field Anomalous Dimension

## Objective

Compute from first principles — starting from the single-component real scalar $\phi^4$ Lagrangian (accompanying model file [`models/scalar_phi4.fr`](models/scalar_phi4.fr)) — the exact **1-loop ($\beta_1$)**, **2-loop ($\beta_2$)**, and **3-loop ($\beta_3$)** coefficients of the $\overline{\text{MS}}$ $\beta$-function, together with the **2-loop ($\gamma_{\phi,2}$)** and **3-loop ($\gamma_{\phi,3}$)** coefficients of the scalar field anomalous dimension.

## Exact Definitions & Conventions

- **Lagrangian & metric**: Minkowski metric $(+,-,-,-)$,
  $$\mathcal{L} = \frac{1}{2}(\partial_\mu \phi)(\partial^\mu \phi) - \frac{1}{2} m^2 \phi^2 - \frac{\lambda}{4!} \phi^4.$$
- **Dimensional regularization**: $d = 4 - 2\epsilon$, loop measure $\frac{e^{\gamma_E \epsilon} d^d k}{i\pi^{d/2}}$ per loop, bare field $\phi_0 = Z_\phi^{1/2} \phi$, bare coupling $\lambda_0 = \mu^{2\epsilon} Z_g \lambda$.
- **Normalized coupling**: $g(\mu) \equiv \frac{\lambda(\mu)}{16\pi^2}$ in the $\overline{\text{MS}}$ scheme.
- **RG functions** (note the factor of $2$ in $-2\epsilon g$ because $d = 4 - 2\epsilon$):
  $$\beta(g) \equiv \mu \frac{d g(\mu)}{d \mu} = -2\epsilon\, g + \beta_1\, g^2 + \beta_2\, g^3 + \beta_3\, g^4 + \mathcal{O}(g^5),$$
  $$\gamma_\phi(g) \equiv \frac{1}{2} \mu \frac{d \ln Z_\phi}{d \mu} = \gamma_{\phi,2}\, g^2 + \gamma_{\phi,3}\, g^3 + \mathcal{O}(g^4).$$

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `beta1`
- `beta2`
- `beta3`
- `gamma_phi_2`
- `gamma_phi_3`
