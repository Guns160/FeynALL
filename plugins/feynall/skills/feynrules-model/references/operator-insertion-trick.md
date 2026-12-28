# Auxiliary External Scalar Field Trick for Composite Operators

When computing forward or off-forward matrix elements of a local composite operator such as the heavy-quark shape-function / light-cone current:
$$J(x) = \bar{b}_i(x)\,\frac{\not{n}_+}{2}\,b_i(x)$$
FeynArts expects standard QFT vertices in the Lagrangian rather than standalone operator insertions.

## Pattern
1. Declare an auxiliary unphysical real scalar field `Op` (`S[1]`, mass `0`, `SelfConjugate -> True`, no kinetic propagation needed on internal lines):
   ```wl
   S[1] == {
     ClassName     -> Op,
     SelfConjugate -> True,
     Mass          -> 0,
     Width         -> 0,
     PropagatorLabel -> "J",
     PropagatorType  -> D
   }
   ```
2. Add the linear source coupling to the Lagrangian:
   $$\mathcal{L}_{\text{op}} = \text{Op}(x)\,\bar{b}_i(x)\,\frac{\not{n}_+}{2}\,b_i(x)$$
3. In Stage 2 (`FeynArts`), generate the process `{F[1], S[1]} -> {F[1]}` (one incoming `S[1]` external leg carrying momentum $q$).
   - Restrict internal insertions so `S[1]` never appears as an internal propagator (`ExcludeFieldPoints` or `Restrictions` / `InsertionLevel -> {Classes}` with `LastSelections` or `ExcludeParticles -> {S[1]}` on internal lines).
4. In Stage 3 (`FeynCalc`), take the forward limit $q \to 0$ (so incoming and outgoing $b$-quark share momentum $p$ with $p^2 = m_b^2$, $n_+^2 = 0$, $p \cdot n_+ = p_n$) and check the tree-level normalization $\langle b(p)|J(0)|b(p)\rangle = \bar{u}(p)\frac{\not{n}_+}{2}u(p) \xrightarrow{\text{spin avg}} p_n$.
