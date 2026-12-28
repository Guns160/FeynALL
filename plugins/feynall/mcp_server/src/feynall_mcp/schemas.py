"""Pydantic v2 data contracts for all 6 FeynALL pipeline stages and paper benchmarks."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ConventionsSpec(BaseModel):
    """Canonical QFT / dimensional regularization conventions for a project."""

    model_config = ConfigDict(extra="allow")

    metric: Literal["+---", "-+++"] = "+---"
    dimension: str = "4 - 2*eps"
    eps_symbol: str = "eps"
    loop_measure_target: str = "exp(L*EulerGamma*eps)/(I*Pi^(d/2))^L"
    propagator_sign: str = "q^2 - m^2 + I*0"
    qft_prefactor_policy: Literal["strip_and_record", "keep_full"] = "strip_and_record"


class ProjectSpec(BaseModel):
    """Stage 0 project.json workspace contract."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    project_name: str = Field(min_length=1)
    workspace_root: str = Field(min_length=1)
    conventions: ConventionsSpec = Field(default_factory=ConventionsSpec)
    external_readonly_inputs: list[str] = Field(default_factory=list)
    created_at: str | None = None


class FieldSpec(BaseModel):
    """Particle or auxiliary operator field entry in model_spec.json."""

    model_config = ConfigDict(extra="allow")

    fa_symbol: str
    mass: str = "0"
    color: str | None = None
    role: str | None = None


class ModelSpec(BaseModel):
    """Stage 1 FeynRules -> FeynArts model_spec.json contract."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    model_name: str = Field(min_length=1)
    source_fr: str | None = None
    feynarts_model_prefix: str = Field(min_length=1)
    generic_model: str = "Lorentz"
    hermiticity_checked: bool = False
    fields: dict[str, FieldSpec] = Field(default_factory=dict)
    couplings: dict[str, str] = Field(default_factory=dict)


class SelectedDiagramSpec(BaseModel):
    """Selected Feynman diagram entry produced by Stage 2."""

    model_config = ConfigDict(extra="allow")

    index: int = Field(ge=1)
    label: str
    description: str = ""
    internal_fields: list[str] = Field(default_factory=list)
    symmetry_factor: float | str = 1
    fermion_loops: int = Field(default=0, ge=0)
    amp_file: str
    image_file: str | None = None


class DiagramsManifest(BaseModel):
    """Stage 2 FeynArts diagrams_manifest.json contract."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    loop_order: int = Field(ge=0)
    process: dict[str, list[str]]
    exclude_topologies: list[str] = Field(default_factory=list)
    prefactor_option: int | str = 1
    total_diagrams: int = Field(ge=0)
    selected_diagrams: list[SelectedDiagramSpec] = Field(default_factory=list)


class AmplitudeIntegralTerm(BaseModel):
    """Single family integral with its symbolic coefficient."""

    indices: list[int] = Field(min_length=1)
    coeff_wl: str


class IntegralFamilySpec(BaseModel):
    """Complete loop integral family definition used across FeynCalc, IBP, SubTropica, AMFlow."""

    model_config = ConfigDict(extra="allow")

    family_id: str = Field(min_length=1)
    loops: list[str] = Field(min_length=1)
    external_momenta: list[str] = Field(default_factory=list)
    conservation: list[str] = Field(default_factory=list)
    kinematics_wl: list[str] = Field(default_factory=list)
    mass_dimensions: dict[str, int] = Field(default_factory=dict)
    propagators_wl: list[str] = Field(min_length=1)
    propagator_types: list[Literal["quadratic", "linear"]] | None = None
    feynman_prescriptions: list[Literal[-1, 0, 1]] | None = None
    cut_vector: list[Literal[0, 1]] | None = None
    isps: list[int] = Field(default_factory=list)
    amplitude_terms: list[AmplitudeIntegralTerm] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_cardinalities(self) -> IntegralFamilySpec:
        n_props = len(self.propagators_wl)
        n_loops = len(self.loops)

        if self.propagator_types is not None and len(self.propagator_types) != n_props:
            raise ValueError(
                f"propagator_types length ({len(self.propagator_types)}) must equal "
                f"propagators_wl length ({n_props})"
            )
        if self.feynman_prescriptions is not None and len(self.feynman_prescriptions) != n_loops:
            raise ValueError(
                f"feynman_prescriptions length ({len(self.feynman_prescriptions)}) must equal "
                f"Length[Loop] ({n_loops}) per AMFlow convention"
            )
        if self.cut_vector is not None and len(self.cut_vector) != n_props:
            raise ValueError(
                f"cut_vector length ({len(self.cut_vector)}) must equal "
                f"propagators_wl length ({n_props})"
            )
        for idx, term in enumerate(self.amplitude_terms):
            if len(term.indices) != n_props:
                raise ValueError(
                    f"amplitude_terms[{idx}].indices length ({len(term.indices)}) "
                    f"must equal propagators_wl length ({n_props})"
                )
        return self


class AmplitudeFamilySpec(BaseModel):
    """Stage 3 FeynCalc amplitude_family.json contract."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    diagram_label: str
    stripped_prefactor_wl: str = "1"
    qft_to_target_measure_wl: str | None = None
    families: list[IntegralFamilySpec] = Field(min_length=1)
    amplitude_wl_file: str | None = None


class MasterIntegralRef(BaseModel):
    """Single master integral identifier and index vector."""

    id: str
    family_id: str
    indices: list[int] = Field(min_length=1)


class ReducedAmplitudeTerm(BaseModel):
    """Reduced master-integral contribution."""

    master_id: str
    coeff_wl: str


class IBPReductionSpec(BaseModel):
    """Stage 4 ibp_reduction.json contract."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    backend: dict[str, Any]
    family_id: str
    reduction_complete: bool
    unreduced_integrals: list[list[int]] = Field(default_factory=list)
    master_integrals: list[MasterIntegralRef] = Field(default_factory=list)
    reduction_rules_file: str | None = None
    reduced_amplitude: list[ReducedAmplitudeTerm] = Field(default_factory=list)


class ComplexValue(BaseModel):
    """High-precision decimal representation of a complex coefficient."""

    re: str
    im: str = "0"


class AnalyticMasterResult(BaseModel):
    """Single analytic master integral evaluation from SubTropica or exact form."""

    model_config = ConfigDict(extra="allow")

    id: str
    family_id: str | None = None
    indices: list[int]
    raw_wl: str | None = None
    sign_factor: int = 1
    normalized_wl: str | None = None
    eps_coefficients_symbolic: dict[str, str] = Field(default_factory=dict)
    eps_coefficients_mpmath_expr: dict[str, str] = Field(default_factory=dict)
    engine: str = "HyperIntica"


class MasterIntegralsAnalyticSpec(BaseModel):
    """Stage 5a SubTropica master_integrals_analytic.json contract."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    tool: str = "SubTropica"
    tool_version: str | None = None
    conventions: dict[str, Any] = Field(default_factory=dict)
    integrals: list[AnalyticMasterResult] = Field(min_length=1)


class NumericMasterResult(BaseModel):
    """Single numerical master integral evaluation from AMFlow or sector decomposition."""

    model_config = ConfigDict(extra="allow")

    id: str
    family_id: str | None = None
    indices: list[int]
    kin_point: dict[str, float | str] = Field(default_factory=dict)
    precision_digits: int = Field(default=30, ge=1)
    requested_max_eps_order: int = 0
    amflow_epsorder_used: int | None = None
    recursion_mode: str = "AMF"
    measure_conversion_applied: str | None = None
    eps_coefficients: dict[str, ComplexValue] = Field(default_factory=dict)


class MasterIntegralsNumericSpec(BaseModel):
    """Stage 5b AMFlow master_integrals_numeric.json contract."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    tool: str = "AMFlow"
    tool_version: str | None = None
    conventions: dict[str, Any] = Field(default_factory=dict)
    integrals: list[NumericMasterResult] = Field(min_length=1)


class OrderComparisonEntry(BaseModel):
    """Per-epsilon-order comparison between analytic and numeric evaluations."""

    eps_power: int
    analytic_re: str
    analytic_im: str
    numeric_re: str
    numeric_im: str
    abs_err: str
    rel_err: str
    matching_digits: float
    passed: bool


class IntegralComparisonReport(BaseModel):
    """Comparison summary for one integral."""

    integral_id: str
    passed: bool
    min_matching_digits: float
    max_rel_err: str
    orders: list[OrderComparisonEntry] = Field(default_factory=list)


class VerificationReportSpec(BaseModel):
    """Stage 6 verification_report.json contract."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    passed: bool
    target_digits: int = 15
    kin_point: dict[str, float | str] = Field(default_factory=dict)
    measure_ratio_applied: str | None = None
    integrals: list[IntegralComparisonReport] = Field(default_factory=list)
    checks: dict[str, Any] = Field(default_factory=dict)
    provenance: dict[str, Any] = Field(default_factory=dict)


class PaperBenchmarkSpec(BaseModel):
    """Published-paper benchmark schema for benchmarks/papers/<slug>/benchmark.json."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    id: str
    title: str
    paper: dict[str, Any]
    physics: dict[str, Any]
    conventions: dict[str, Any]
    target_integrals: list[dict[str, Any]] = Field(min_length=1)


SCHEMA_REGISTRY: dict[str, type[BaseModel]] = {
    "project": ProjectSpec,
    "model_spec": ModelSpec,
    "diagrams_manifest": DiagramsManifest,
    "amplitude_family": AmplitudeFamilySpec,
    "ibp_reduction": IBPReductionSpec,
    "master_integrals": MasterIntegralsAnalyticSpec,
    "master_integrals_analytic": MasterIntegralsAnalyticSpec,
    "master_integrals_numeric": MasterIntegralsNumericSpec,
    "verification": VerificationReportSpec,
    "verification_report": VerificationReportSpec,
    "benchmark": PaperBenchmarkSpec,
}
