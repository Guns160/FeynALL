---
name: feynarts-feyncalc
description: Generate multi-loop Feynman topologies and diagrams with FeynArts (CreateTopologies, $ExcludeTopologies, InsertFields, headless Paint, CreateFeynAmp) and reduce Dirac/color algebra into canonical loop integral families (FCFAConvert, SFAD, ApartFF, FCLoopFindTopologies, FCLoopFindTopologyMappings, GLI) using FeynCalc 10.x. Use when generating diagrams, filtering topologies, performing trace/Dirac/color algebra, or extracting loop integral families.
---

# Stages 2 & 3: FeynArts Diagram Generation & FeynCalc 10.x Algebra

Generate filtered Feynman diagrams, export visual sheets headlessly, perform exact $D$-dimensional Dirac/color algebra, and map amplitudes onto complete, minimal loop integral families (`amplitude_family.json`).

## Stage 2: FeynArts Diagram Generation
1. Confirm model prefix (`01_model/model_spec.json`), loop order $L$, incoming/outgoing fields (e.g., `{F[1], S[1]} -> {F[1]}`), and topology filters.
2. Consult `references/feynarts-filters.md` for custom `$ExcludeTopologies` predicates (e.g., `V4onExt = FreeQ[Cases[#, Propagator[External][__]], Vertex[4]] &`), headless `Paint` export (`DisplayFunction -> Identity` + `Export`), and `CreateFeynAmp[..., PreFactor -> 1]`.
3. Call `generate_script(stage="feynarts", workspace_dir=..., spec_path=...)` and run via `wolfram_eval_quick` (or `submit_job` for large multi-loop sets).
4. Inspect `02_diagrams/diagrams_manifest.json` and confirm diagram count, symmetry factors, fermion-loop signs, and exact index of the requested diagram(s) (e.g., `T6 C2 N11`).

## Stage 3: FeynCalc 10.x Algebra & Family Mapping
1. Consult `references/feyncalc10-multiloop.md` for:
   - `FCFAConvert` (`ChangeDimension -> D`, `UndoChiralSplittings -> True`, `DropSumOver -> True`, `LoopMomenta -> {k1, ...}`).
   - Applying forward/on-shell kinematics ($q \to 0$, $p^2 = m_b^2$, $n^2 = 0$, $p \cdot n = p_n$), spin projectors (e.g., $\frac{1}{2}\mathrm{Tr}[(\not{p}+m_b)\Gamma]$), and color algebra (`SUNSimplify[..., SUNNToCACF -> True]`).
   - Handling zero Gram determinants via FeynCalc 10.2 `FCLoopTensorReduce`, partial fractioning via `ApartFF`, and mapping onto canonical `SFAD`/`GLI` families via `FCLoopFindTopologies` + `FCLoopFindTopologyMappings`.
2. **Watch the `SFAD` mass sign trap**: `SFAD[{{q, p.r}, {m^2, 1}, n}]` means $\frac{1}{[q^2 + p\cdot r - m^2 + i\eta]^n}$ (auto-subtracts `m^2`), whereas internal `StandardPropagatorDenominator[q, p.r, -m^2, {n, 1}]` is additive. Always use `convert_conventions` before passing propagators to downstream tools.
3. Call `generate_script(stage="feyncalc", workspace_dir=..., spec_path=...)` and execute via `wolfram_eval_quick` (or `submit_job` if >45s).
4. Record `stripped_prefactor_wl` (couplings, $C_F$/$C_A$, external spinor/momentum scalars) and `qft_to_target_measure_wl` ($\frac{i^L e^{-L\gamma_E\epsilon}}{(4\pi)^{Ld/2}}$) in `03_amplitude/amplitude_family.json`.
5. Validate completeness ($N = L(L+1)/2 + LE$, full rank, mass dimensions) via `spec_validate(schema_type="amplitude_family", path="03_amplitude/amplitude_family.json")`.
6. **Optional one-loop cross-checks (FeynHelpers)**: only when needed, pass `options={"load_feynhelpers": true}` to `generate_script(stage="feyncalc"|"feyncalc_auto")`. This adds FeynHelpers to `$LoadAddOns` and points `FerPath` / `LToolsPath` at the Fermat / LoopTools installed by `setup_deps.sh --with-extras` (`FERMATPATH`, `FEYNALL_LOOPTOOLS_MLINK`), enabling `PaXEvaluate` (Package-X analytic one-loop), `LToolsEvaluate` (LoopTools numerics, after `LToolsLoadLibrary[]`) and `FerSolve`. Leave it off (default) for production runs: FeynCalc then loads only FeynArts.

## Wolfram Official MCP Cooperation
- **Tier A (`feynall`)**: Mandatory for all FeynArts and FeynCalc execution.
- **Tier B (Wolfram Cloud MCP, if connected)**: Optional for quick standalone algebraic checks (e.g., checking a simplified rational polynomial coefficient or $D \to 4 - 2\epsilon$ expansion while local kernel runs). NEVER call Tier B with `<< FeynCalc\``.
