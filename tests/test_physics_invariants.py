"""Unit, security, StrictUndefined template, and live Wolfram 14.3 tests for physics_checks."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from feynall_mcp.encoding import normalize_posix_path, sha256_file
from feynall_mcp.physics_checks import (
    INVARIANTS_REPORT_NAME,
    INVARIANTS_REQUIRED_CONTEXT_KEYS,
    INVARIANTS_TEMPLATE_NAME,
    WLValidationError,
    build_invariants_context,
    load_current_invariants_report,
    sanitize_fr_for_blind_audit,
    validate_wl_expression,
    validate_wl_symbol,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "feynall"
TEMPLATES_DIR = PLUGIN_ROOT / "templates"


def _find_wolframscript() -> str | None:
    found = shutil.which("wolframscript")
    if found:
        return found
    for candidate in (
        Path.home() / ".local" / "bin" / "wolframscript",
        Path("/usr/local/bin/wolframscript"),
        Path("/Applications/Mathematica.app/Contents/MacOS/wolframscript"),
        Path("/Applications/Wolfram.app/Contents/MacOS/wolframscript"),
    ):
        if candidate.is_file():
            return str(candidate)
    return None


WOLFRAM_SCRIPT = _find_wolframscript()


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(PLUGIN_ROOT))
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OMP_NUM_THREADS", "1")


def _render_invariants(ctx: dict[str, Any]) -> str:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
    )
    return env.get_template(INVARIANTS_TEMPLATE_NAME).render(**ctx)


def _run_invariants_live(ws: Path, opts: dict[str, Any], *, timeout: int = 90) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    assert WOLFRAM_SCRIPT is not None
    ctx = build_invariants_context(opts, ws)
    rendered = _render_invariants(ctx)
    assert rendered.isascii(), "Generated WL script must be pure 7-bit ASCII"
    script_dir = ws / "06_report"
    script_dir.mkdir(parents=True, exist_ok=True)
    script_path = script_dir / "run_physics_invariants.wl"
    script_path.write_text(rendered, encoding="utf-8")

    env = os.environ.copy()
    env.setdefault("OMP_NUM_THREADS", "1")
    proc = subprocess.run(
        [WOLFRAM_SCRIPT, "-file", str(script_path)],
        cwd=ws,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    out_json = ws / "06_report" / INVARIANTS_REPORT_NAME
    report = json.loads(out_json.read_text(encoding="utf-8")) if out_json.is_file() else {}
    return proc, report


# ---------------------------------------------------------------------------
# 1. Blind Reverse-Lagrangian .fr Sanitizer
# ---------------------------------------------------------------------------


SAMPLE_FR = r"""(* Top-level header (* nested comment with "unmatched quote and ; *) still commented *)
M$ModelName = "SecretPaper_BSM_Zprime_2027";
M$Information = {
  Authors -> {"Alice Researcher", "Bob Theorist"},
  Institutions -> {"Secret Institute"},
  Date -> "2027-01-01",
  Description -> "Contains (* fake comment *), ; semicolons, {braces} and \"escaped quotes\""
};
M$Description = "Proprietary arXiv:2701.99999 dark-photon EFT";

M$InteractionOrderHierarchy = {
  {QCD, 1},
  {QED, 2}
};

M$GaugeGroups = {
  SU3C == {
    Abelian -> False,
    GaugeBoson -> G,
    StructureConstant -> f,
    CouplingConstant -> gs
  }
};

M$ClassesDescription = {
  F[1] == {
    ClassName -> q,
    SelfConjugate -> False,
    Mass -> {Mq, 4.7},
    Description -> "Quark with (* literal marker inside string *)"
  },
  V[1] == {
    ClassName -> G,
    SelfConjugate -> True,
    Mass -> 0
  }
};

M$Parameters = {
  gs == { ParameterType -> Internal, Value -> Sqrt[4 Pi aS] },
  gL == { ParameterType -> External, Value -> 0.25 }
};

LQCD = -1/4 FS[G, mu, nu, a] FS[G, mu, nu, a]
     + I qbar.Ga[mu].DC[q, mu]
     + gL qbar.Ga[mu].ProjM.q Zp[mu]; (* trailing comment *)
CheckHermiticity[LQCD];
"""


def test_sanitize_fr_strips_nested_comments_and_metadata_preserves_physics() -> None:
    res = sanitize_fr_for_blind_audit(SAMPLE_FR)

    assert res["removed_comments"] == 2
    assert res["removed_metadata_keys"] == ["M$ModelName", "M$Information", "M$Description"]
    assert res["sha256_original"] == hashlib.sha256(SAMPLE_FR.encode("utf-8")).hexdigest()
    assert res["sha256_sanitized"] == hashlib.sha256(res["sanitized_fr"].encode("utf-8")).hexdigest()
    assert res["sha256_original"] != res["sha256_sanitized"]

    sanitized = res["sanitized_fr"]
    # Metadata and comments completely removed
    for secret in (
        "SecretPaper_BSM_Zprime_2027",
        "Alice Researcher",
        "Secret Institute",
        "arXiv:2701.99999",
        "Top-level header",
        "nested comment",
        "trailing comment",
        "M$ModelName",
        "M$Information",
        "M$Description",
    ):
        assert secret not in sanitized

    # String literal containing (* ... *) inside M$ClassesDescription preserved verbatim
    assert '"Quark with (* literal marker inside string *)"' in sanitized

    # All physics blocks strictly preserved
    for physics_token in (
        "M$InteractionOrderHierarchy",
        "M$GaugeGroups",
        "M$ClassesDescription",
        "M$Parameters",
        "LQCD = -1/4 FS[G, mu, nu, a] FS[G, mu, nu, a]",
        "ProjM",
        "CheckHermiticity[LQCD];",
    ):
        assert physics_token in sanitized

    prompt = res["blind_audit_prompt"]
    assert "LaTeX" in prompt
    assert "coupling" in prompt.lower()
    assert "1/2" in prompt
    assert "chirality" in prompt.lower()
    assert "color/flavor" in prompt.lower()
    assert "SecretPaper" not in prompt


def test_sanitize_fr_preserves_token_separation_and_deep_nesting() -> None:
    src = 'a(* level1 (* level2 (* level3 *) *) *)b = "keep (* literal *) and \\"(* literal2 *)\\"";\n'
    res = sanitize_fr_for_blind_audit(src)
    assert res["removed_comments"] == 1
    assert res["removed_metadata_keys"] == []
    assert 'a b = "keep (* literal *) and \\"(* literal2 *)\\"";' in res["sanitized_fr"]


def test_sanitize_fr_handles_setdelayed_and_no_semicolon_metadata() -> None:
    src = 'M$ModelName := "LeakA"\nM$Description = "Part1" <>\n "Part2";\nL = 1/2 phi^2;\n'
    res = sanitize_fr_for_blind_audit(src)
    assert res["removed_metadata_keys"] == ["M$ModelName", "M$Description"]
    assert "LeakA" not in res["sanitized_fr"]
    assert "Part1" not in res["sanitized_fr"]
    assert "Part2" not in res["sanitized_fr"]
    assert "L = 1/2 phi^2;" in res["sanitized_fr"]


# ---------------------------------------------------------------------------
# 2. Input Validation, Injection Rejection & StrictUndefined Rendering
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_expr",
    [
        "1; Run[\"id\"]",
        "Run[1]",
        "System`Run[1]",
        "Import[x]",
        "Export[x, y]",
        "ToExpression[x]",
        "Get[x]",
        "Needs[x]",
        "x = 5",
        "x := 5",
        "x /. a -> b",
        "x // Simplify",
        "x << foo",
        "x >> foo",
        "x (* comment *)",
        "x + (1 + 2",
        "x + y]",
        "\"string\"",
        "x @ y",
        "Internal`Foo[x]",
    ],
)
def test_validate_wl_expression_rejects_injections(bad_expr: str) -> None:
    with pytest.raises(WLValidationError):
        validate_wl_expression(bad_expr, "test_expr")


@pytest.mark.parametrize(
    "bad_sym",
    [
        "",
        "mu; Run[1]",
        "Run",
        "Import",
        "System`mu",
        "mu_1",
        "GaugeXi[V];1",
        "123abc",
        "GaugeXi[Run]",
    ],
)
def test_validate_wl_symbol_rejects_unsafe(bad_sym: str) -> None:
    with pytest.raises(WLValidationError):
        validate_wl_symbol(bad_sym, "test_sym", allow_indexed=True)


def test_build_invariants_context_validation_and_strict_render(tmp_path: Path) -> None:
    with pytest.raises(WLValidationError):
        build_invariants_context({}, tmp_path)

    with pytest.raises(WLValidationError):
        build_invariants_context({"ward": {"expression_wl": "q^2*g[mu,nu]"}}, tmp_path)

    with pytest.raises(WLValidationError):
        build_invariants_context(
            {"gauge_xi": {"expression_wl": "1/eps", "test_points": ["1", "2/2"]}},
            tmp_path,
        )

    # Path escape rejected
    with pytest.raises(Exception):
        build_invariants_context(
            {"gauge_xi": {"expression_file": "../../etc/passwd"}},
            tmp_path,
        )

    # Pure algebraic context -> use_feyncalc False
    assembled = tmp_path / "06_report" / "assembled_summary.json"
    assembled.parent.mkdir(parents=True, exist_ok=True)
    assembled.write_text(json.dumps({"assembled_amplitude_wl": "(1 + GaugeXi*eps - GaugeXi*eps)/eps + 2"}), encoding="utf-8")

    ctx = build_invariants_context(
        {
            "gauge_xi": {"expression_file": "06_report/assembled_summary.json", "symbols": ["GaugeXi", "GaugeXi[V]"]},
            "ward": {
                "expression_wl": "(q^2*g[mu,nu] - q[mu]*q[nu])*Pi0",
                "momentum": "q",
                "index": "mu",
                "kinematics_wl": ["q^2 -> 0"],
                "transverse_drops": [["p1", "mu1"]],
            },
        },
        tmp_path,
    )
    for req_key in INVARIANTS_REQUIRED_CONTEXT_KEYS:
        assert req_key in ctx
    assert ctx["use_feyncalc"] is False
    assert ctx["input_sha256"]["06_report/assembled_summary.json"] == sha256_file(assembled)

    rendered = _render_invariants(ctx)
    assert rendered.isascii()
    assert "Undefined" not in rendered
    assert '$CharacterEncoding = "UTF-8";' in rendered
    assert 'Needs["FeynCalc`"]' not in rendered
    assert '"RawJSON"' in rendered

    # FeynCalc heads auto-detected -> use_feyncalc True
    ctx_fc = build_invariants_context(
        {
            "ward": {
                "expression_wl": "(SPD[q, q]*MTD[mu, nu] - FVD[q, mu]*FVD[q, nu])*Pi0",
                "momentum": "q",
                "index": "mu",
            }
        },
        tmp_path,
    )
    assert ctx_fc["use_feyncalc"] is True
    rendered_fc = _render_invariants(ctx_fc)
    assert rendered_fc.isascii()
    assert 'Needs["FeynCalc`"]' in rendered_fc


# ---------------------------------------------------------------------------
# 3. Provenance & Integrity Loader (load_current_invariants_report)
# ---------------------------------------------------------------------------


def _write_report(ws: Path, payload: dict[str, Any]) -> Path:
    path = ws / "06_report" / INVARIANTS_REPORT_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def test_load_current_invariants_report_lifecycle_and_tamper_checks(tmp_path: Path) -> None:
    # Missing report -> ({}, None)
    assert load_current_invariants_report(tmp_path) == ({}, None)

    src = tmp_path / "06_report" / "assembled_summary.json"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text('{"assembled_amplitude_wl": "1/eps + 2"}\n', encoding="utf-8")
    src_sha = sha256_file(src)

    base_report = {
        "schema_version": "1.0",
        "stage": "physics_invariants",
        "verdict": "ok",
        "blocks_pass": False,
        "checks": {"gauge_xi": {"status": "ok"}},
        "gamma5_4d_trace_count": 0,
        "provenance": {"input_sha256": {"06_report/assembled_summary.json": src_sha}},
    }
    _write_report(tmp_path, base_report)

    # Fresh ok report + matching expected_digests (relative and absolute)
    rep, err = load_current_invariants_report(tmp_path, {"06_report/assembled_summary.json": src_sha})
    assert err is None
    assert rep["verdict"] == "ok"

    rep_abs, err_abs = load_current_invariants_report(tmp_path, {normalize_posix_path(src): src_sha})
    assert err_abs is None
    assert rep_abs["verdict"] == "ok"

    # Overlapping expected_digests mismatch -> invalidated
    rep_bad_exp, err_bad_exp = load_current_invariants_report(
        tmp_path, {"06_report/assembled_summary.json": "0" * 64}
    )
    assert rep_bad_exp == {}
    assert err_bad_exp and "expected" in err_bad_exp.lower()

    # Valid failed report preserves blocks_pass=True
    _write_report(tmp_path, {**base_report, "verdict": "failed", "blocks_pass": True,
                             "checks": {"gauge_xi": {"status": "failed"}}})
    rep_fail, err_fail = load_current_invariants_report(tmp_path)
    assert err_fail is None
    assert rep_fail["verdict"] == "failed"
    assert rep_fail["blocks_pass"] is True

    # Tampered blocks_pass=False on verdict=failed -> rejected
    _write_report(tmp_path, {**base_report, "verdict": "failed", "blocks_pass": False})
    rep_tamp, err_tamp = load_current_invariants_report(tmp_path)
    assert rep_tamp == {}
    assert err_tamp and "blocks_pass" in err_tamp

    # Path escape outside workspace -> rejected
    outside = tmp_path.parent / "outside_secret.m"
    outside.write_text("1", encoding="utf-8")
    try:
        _write_report(
            tmp_path,
            {**base_report, "provenance": {"input_sha256": {str(outside): sha256_file(outside)}}},
        )
        rep_esc, err_esc = load_current_invariants_report(tmp_path)
        assert rep_esc == {}
        assert err_esc and "outside" in err_esc.lower()
    finally:
        outside.unlink(missing_ok=True)

    # Stale when source file modified
    _write_report(tmp_path, base_report)
    src.write_text('{"assembled_amplitude_wl": "1/eps + 999"}\n', encoding="utf-8")
    rep_stale, err_stale = load_current_invariants_report(tmp_path)
    assert rep_stale == {}
    assert err_stale and "stale" in err_stale.lower()

    # Missing when source file deleted
    src.unlink()
    rep_del, err_del = load_current_invariants_report(tmp_path)
    assert rep_del == {}
    assert err_del and "missing" in err_del.lower()


# ---------------------------------------------------------------------------
# 4. Live Wolfram Engine 14.3 Positive, Negative, Absent & FeynCalc Controls
# ---------------------------------------------------------------------------


@pytest.mark.skipif(WOLFRAM_SCRIPT is None, reason="wolframscript not installed")
def test_live_ward_positive_and_negative_controls_algebraic(tmp_path: Path) -> None:
    # Positive control: transverse QED vacuum polarization
    ws_pos = tmp_path / "ward_pos"
    proc_pos, rep_pos = _run_invariants_live(
        ws_pos,
        {
            "ward": {
                "expression_wl": "(q^2*g[mu,nu] - q[mu]*q[nu])*Pi0",
                "momentum": "q",
                "index": "mu",
            }
        },
    )
    assert proc_pos.returncode == 0, proc_pos.stdout + proc_pos.stderr
    assert rep_pos["schema_version"] == "1.0"
    assert rep_pos["stage"] == "physics_invariants"
    assert rep_pos["verdict"] == "ok"
    assert rep_pos["blocks_pass"] is False
    assert rep_pos["gamma5_4d_trace_count"] == 0
    assert rep_pos["checks"]["ward"]["status"] == "ok"
    assert rep_pos["checks"]["ward"]["used_feyncalc"] is False
    assert rep_pos["checks"]["ward"]["orders"][0]["vanishes"] is True
    loaded, err = load_current_invariants_report(ws_pos)
    assert err is None and loaded["verdict"] == "ok"

    # Negative control: corrupted non-transverse tensor
    ws_neg = tmp_path / "ward_neg"
    proc_neg, rep_neg = _run_invariants_live(
        ws_neg,
        {
            "ward": {
                "expression_wl": "(q^2*g[mu,nu] - 0.5*q[mu]*q[nu])",
                "momentum": "q",
                "index": "mu",
            }
        },
    )
    assert proc_neg.returncode == 0, proc_neg.stdout + proc_neg.stderr
    assert rep_neg["verdict"] == "failed"
    assert rep_neg["blocks_pass"] is True
    assert rep_neg["checks"]["ward"]["status"] == "failed"
    assert rep_neg["checks"]["ward"]["orders"][0]["vanishes"] is False
    assert rep_neg["checks"]["ward"]["residual_wl"] != "0"
    loaded_neg, err_neg = load_current_invariants_report(ws_neg)
    assert err_neg is None and loaded_neg["blocks_pass"] is True


@pytest.mark.skipif(WOLFRAM_SCRIPT is None, reason="wolframscript not installed")
def test_live_gauge_xi_positive_negative_and_absent_controls(tmp_path: Path) -> None:
    # Positive control: canceling GaugeXi loaded from 06_report/assembled_summary.json
    ws_pos = tmp_path / "gxi_pos"
    assembled = ws_pos / "06_report" / "assembled_summary.json"
    assembled.parent.mkdir(parents=True, exist_ok=True)
    assembled.write_text(
        json.dumps({"assembled_amplitude_wl": "(1 + GaugeXi*eps - GaugeXi*eps)/eps + 2"}),
        encoding="utf-8",
    )
    proc_pos, rep_pos = _run_invariants_live(ws_pos, {"gauge_xi": True})
    assert proc_pos.returncode == 0, proc_pos.stdout + proc_pos.stderr
    assert rep_pos["verdict"] == "ok"
    assert rep_pos["blocks_pass"] is False
    gxi = rep_pos["checks"]["gauge_xi"]
    assert gxi["status"] == "ok"
    assert "GaugeXi" in gxi["present_symbols"]
    orders = {o["eps_power"]: o for o in gxi["symbols"]["GaugeXi"]["orders"]}
    assert {-1, 0}.issubset(orders.keys())
    assert all(o["symbolic_derivative_zero"] and o["spot_check_diff_zero"] for o in orders.values())
    assert rep_pos["provenance"]["input_sha256"]["06_report/assembled_summary.json"] == sha256_file(assembled)

    loaded, err = load_current_invariants_report(
        ws_pos, {"06_report/assembled_summary.json": sha256_file(assembled)}
    )
    assert err is None and loaded["verdict"] == "ok"

    # Negative control: uncancelled GaugeXi -> MUST FAIL and set blocks_pass=True
    ws_neg = tmp_path / "gxi_neg"
    proc_neg, rep_neg = _run_invariants_live(
        ws_neg,
        {"gauge_xi": {"expression_wl": "1/eps + 3 + GaugeXi"}},
    )
    assert proc_neg.returncode == 0, proc_neg.stdout + proc_neg.stderr
    assert rep_neg["verdict"] == "failed"
    assert rep_neg["blocks_pass"] is True
    assert rep_neg["checks"]["gauge_xi"]["status"] == "failed"
    orders_neg = {o["eps_power"]: o for o in rep_neg["checks"]["gauge_xi"]["symbols"]["GaugeXi"]["orders"]}
    assert orders_neg[-1]["passed"] is True
    assert orders_neg[0]["passed"] is False
    assert orders_neg[0]["symbolic_derivative_zero"] is False
    assert orders_neg[0]["spot_check_diff_zero"] is False

    # Absent control: fixed Feynman gauge (no GaugeXi) -> MUST report not_applicable, never fake ok
    ws_abs = tmp_path / "gxi_absent"
    proc_abs, rep_abs = _run_invariants_live(
        ws_abs,
        {"gauge_xi": {"expression_wl": "1/eps + 2"}},
    )
    assert proc_abs.returncode == 0, proc_abs.stdout + proc_abs.stderr
    assert rep_abs["verdict"] == "not_applicable"
    assert rep_abs["blocks_pass"] is False
    assert rep_abs["checks"]["gauge_xi"]["status"] == "not_applicable"
    assert rep_abs["checks"]["gauge_xi"]["present_symbols"] == []
    assert "reason" in rep_abs["checks"]["gauge_xi"]


@pytest.mark.skipif(WOLFRAM_SCRIPT is None, reason="wolframscript not installed")
def test_live_gauge_xi_indexed_symbol(tmp_path: Path) -> None:
    ws_ok = tmp_path / "gxi_idx_ok"
    proc_ok, rep_ok = _run_invariants_live(
        ws_ok,
        {
            "gauge_xi": {
                "expression_wl": "1/eps + (GaugeXi[V] - GaugeXi[V])*5",
                "symbols": ["GaugeXi", "GaugeXi[V]"],
            }
        },
    )
    assert proc_ok.returncode == 0, proc_ok.stdout + proc_ok.stderr
    assert rep_ok["verdict"] == "ok"
    assert "GaugeXi[V]" in rep_ok["checks"]["gauge_xi"]["present_symbols"]

    ws_bad = tmp_path / "gxi_idx_bad"
    proc_bad, rep_bad = _run_invariants_live(
        ws_bad,
        {
            "gauge_xi": {
                "expression_wl": "1/eps + 2*GaugeXi[V]",
                "symbols": ["GaugeXi"],
            }
        },
    )
    assert proc_bad.returncode == 0, proc_bad.stdout + proc_bad.stderr
    assert rep_bad["verdict"] == "failed"
    assert rep_bad["blocks_pass"] is True


@pytest.mark.skipif(WOLFRAM_SCRIPT is None, reason="wolframscript not installed")
def test_live_ward_feyncalc_replacements_transverse_drops_and_gamma5_audit(tmp_path: Path) -> None:
    # Full FeynCalc Ward identity exercising momentum_replacements + kinematics_wl + transverse_drops
    ws_fc = tmp_path / "ward_fc"
    amp_file = ws_fc / "03_amplitude" / "tensor_amp.m"
    amp_file.parent.mkdir(parents=True, exist_ok=True)
    amp_file.write_text(
        "(SPD[p2, p2] - SPD[p1, p1])*MTD[mu, mu1] - 2*FVD[p2, mu]*FVD[q, mu1] + 5*FVD[p1, mu]*FVD[p1, mu1]\n",
        encoding="utf-8",
    )
    proc_fc, rep_fc = _run_invariants_live(
        ws_fc,
        {
            "ward": {
                "expression_file": "03_amplitude/tensor_amp.m",
                "momentum": "q",
                "index": "mu",
                "momentum_replacements": {"p2": "p1 + q"},
                "kinematics_wl": ["q^2 -> 0"],
                "transverse_drops": [["p1", "mu1"]],
            }
        },
    )
    assert proc_fc.returncode == 0, proc_fc.stdout + proc_fc.stderr
    assert rep_fc["verdict"] == "ok"
    assert rep_fc["blocks_pass"] is False
    assert rep_fc["checks"]["ward"]["used_feyncalc"] is True
    assert rep_fc["gamma5_4d_trace_count"] == 0
    assert rep_fc["provenance"]["input_sha256"]["03_amplitude/tensor_amp.m"] == sha256_file(amp_file)

    # Without transverse_drops, the same amplitude MUST fail Ward contraction
    ws_nodrop = tmp_path / "ward_fc_nodrop"
    proc_nd, rep_nd = _run_invariants_live(
        ws_nodrop,
        {
            "ward": {
                "expression_wl": (
                    "(SPD[p2, p2] - SPD[p1, p1])*MTD[mu, mu1] "
                    "- 2*FVD[p2, mu]*FVD[q, mu1] + 5*FVD[p1, mu]*FVD[p1, mu1]"
                ),
                "momentum": "q",
                "index": "mu",
                "momentum_replacements": {"p2": "p1 + q"},
                "kinematics_wl": ["q^2 -> 0"],
            }
        },
    )
    assert proc_nd.returncode == 0, proc_nd.stdout + proc_nd.stderr
    assert rep_nd["verdict"] == "failed"
    assert rep_nd["blocks_pass"] is True

    # 4D gamma5 trace audit must never be silent
    ws_g5 = tmp_path / "ward_g5"
    proc_g5, rep_g5 = _run_invariants_live(
        ws_g5,
        {
            "ward": {
                "expression_wl": (
                    "DiracTrace[GA[mu] . GA[nu] . GA[rho] . GA[si] . GA[5]] "
                    "- DiracTrace[GA[mu] . GA[nu] . GA[rho] . GA[si] . GA[5]]"
                ),
                "momentum": "q",
                "index": "mu",
            }
        },
    )
    assert proc_g5.returncode == 0, proc_g5.stdout + proc_g5.stderr
    assert rep_g5["gamma5_4d_trace_count"] == 2
    assert rep_g5["checks"]["ward"]["gamma5_4d_warning"] is True


@pytest.mark.skipif(WOLFRAM_SCRIPT is None, reason="wolframscript not installed")
def test_live_wl_runtime_rejects_malicious_input_file(tmp_path: Path) -> None:
    ws = tmp_path / "malicious_file"
    bad_m = ws / "03_amplitude" / "evil.m"
    bad_m.parent.mkdir(parents=True, exist_ok=True)
    bad_m.write_text('Run["echo pwned"] + 1/eps\n', encoding="utf-8")

    proc, rep = _run_invariants_live(
        ws,
        {"gauge_xi": {"expression_file": "03_amplitude/evil.m"}},
    )
    assert proc.returncode != 0
    assert rep == {}
    assert "disallowed" in (proc.stdout + proc.stderr).lower()


def test_generate_script_stage_physics_invariants_end_to_end(tmp_path: Path) -> None:
    from feynall_mcp import server

    ws = tmp_path / "ws_inv_gen"
    (ws / "06_report").mkdir(parents=True)
    spec_file = ws / "project.json"
    spec_file.write_text(
        json.dumps({"schema_version": "1.0", "conventions": {"dimension": "4 - 2*eps"}}),
        encoding="utf-8",
    )
    gen = server.generate_script(
        stage="physics_invariants",
        workspace_dir=str(ws),
        spec_path=str(spec_file),
        options={
            "gauge_xi": {
                "expression_wl": "1/eps + (GaugeXi - GaugeXi)*x",
                "symbols": ["GaugeXi"],
            }
        },
    )
    assert gen["stage"] == "physics_invariants"
    assert gen["checks_enabled"] == ["gauge_xi"]
    assert gen["use_feyncalc"] is False
    entry = Path(gen["entry_script_path"])
    assert entry.is_file()
    assert entry.name == "run_physics_invariants.wl"
    assert "$CharacterEncoding = \"UTF-8\";" in entry.read_text(encoding="utf-8")



def test_reject_vacuous_invariant_settings(tmp_path: Path) -> None:
    for options in (
        {"gauge_xi": {"expression_wl": "GaugeXi+1", "kinematics_wl": ["GaugeXi -> 1"]}},
        {"gauge_xi": {"expression_wl": "GaugeXi+1", "kinematics_wl": ["a"]}},
        {"ward": {"expression_wl": "q[mu]", "momentum": "q", "index": "mu",
                  "transverse_drops": [["q", "mu"]]}},
        {"ward": {"expression_wl": "q[mu]", "momentum": "q", "index": "mu",
                  "transverse_drops": [{"momentum": "q"}]}},
    ):
        with pytest.raises(ValueError):
            build_invariants_context(options, tmp_path)


@pytest.mark.skipif(WOLFRAM_SCRIPT is None, reason="wolframscript not installed")
def test_inline_check_is_bound_to_generated_script_and_specification(tmp_path: Path) -> None:
    from feynall_mcp.templates import generate_stage_scripts

    source = tmp_path / "project.json"
    source.write_text('{"conventions":{"dimension":"4 - 2*eps"}}')
    gen = generate_stage_scripts(
        stage="physics_invariants", workspace_dir=tmp_path, spec_path=source,
        options={"gauge_xi": {"expression_wl": "1/eps + (GaugeXi - GaugeXi)*x"}},
    )
    entry = Path(gen["entry_script_path"])
    command = [WOLFRAM_SCRIPT, "-file", str(entry)]
    subprocess.run(command, check=True, timeout=60, cwd=tmp_path)
    report, reason = load_current_invariants_report(tmp_path)
    assert reason is None and report["verdict"] == "ok"
    original = entry.read_bytes()
    entry.write_bytes(original + b"\n")
    assert "stale" in load_current_invariants_report(tmp_path)[1]
    entry.write_bytes(original)
    source.write_text('{"conventions":{"dimension":"6 - 2*eps"}}')
    assert "stale" in load_current_invariants_report(tmp_path)[1]
    assert subprocess.run(command, timeout=60, cwd=tmp_path).returncode != 0


def test_spec_used_as_expression_keeps_generation_time_conventions(tmp_path: Path) -> None:
    from feynall_mcp.templates import generate_stage_scripts

    source = tmp_path / "spec.json"
    source.write_text(json.dumps({
        "conventions": {"dimension": "4 - 2*eps"},
        "assembled_amplitude_wl": "GaugeXi*(d-4+2*eps)",
    }))
    gen = generate_stage_scripts(
        stage="physics_invariants", workspace_dir=tmp_path, spec_path=source,
        options={"gauge_xi": {"expression_file": "spec.json"}},
    )
    script = Path(gen["entry_script_path"]).read_text()
    assert script.count(sha256_file(source)) == 1


@pytest.mark.skipif(WOLFRAM_SCRIPT is None, reason="wolframscript not installed")
@pytest.mark.parametrize(("expr", "rules", "expected"), [
    ("q[mu]*p^2 - p[mu]*(p*q)", [], "failed"),
    ("q[mu]*p^2 - p[mu]*sp[p,q]", ["p^2 -> 1", "q^2 -> 1", "q*p -> 0"], "failed"),
    ("q[mu]*sp[q,p] - p[mu]*q^2", [], "ok"),
    ("q[mu]*SP[p,q] - p[mu]*q^2", [], "ok"),
    ("p[mu]*q^2 - q[mu]*s/2", ["2*q*p -> s"], "ok"),
])
def test_live_ward_distinct_momenta(tmp_path: Path, expr: str, rules: list[str], expected: str) -> None:
    proc, report = _run_invariants_live(tmp_path, {"ward": {
        "expression_wl": expr, "momentum": "q", "index": "mu",
        "kinematics_wl": rules, "use_feyncalc": False,
    }})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert report["verdict"] == expected, report["checks"]["ward"]
    assert report["blocks_pass"] == (expected == "failed")


@pytest.mark.skipif(WOLFRAM_SCRIPT is None, reason="wolframscript not installed")
@pytest.mark.parametrize(("expr", "replacement", "rules", "expected"), [
    # The Gram determinant of two independent momenta need not vanish.
    ("q[mu]*((p^2-r^2-s^2)^2-4*r^2*s^2)", "r+s", [], "failed"),
    ("q[mu]*sp[p,q]-p[mu]*q^2", "r+s", [], "ok"),
    # Exercise the norm, mixed product and a free Lorentz component independently.
    ("q[mu]*(4*p^2-r^2-s^2+t)", "(r-s)/2", ["2*r*s -> t"], "ok"),
    ("x*(2*p[mu]-r[mu]+s[mu])", "(r-s)/2", [], "ok"),
    ("q[mu]*(p[nu]+r[nu]-s[nu])", "-r+s", [], "ok"),
])
def test_live_ward_momentum_substitution_is_bilinear(
    tmp_path: Path, expr: str, replacement: str, rules: list[str], expected: str,
) -> None:
    proc, report = _run_invariants_live(tmp_path, {"ward": {
        "expression_wl": expr, "momentum": "q", "index": "mu", "use_feyncalc": False,
        "momentum_replacements": {"p": replacement}, "kinematics_wl": rules,
    }})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert report["verdict"] == expected, report["checks"]["ward"]
    assert report["blocks_pass"] == (expected == "failed")
    if expected == "failed":
        assert "sp[" in report["checks"]["ward"]["residual_wl"]


@pytest.mark.skipif(WOLFRAM_SCRIPT is None, reason="wolframscript not installed")
def test_live_ward_rejects_nonlinear_momentum_substitution(tmp_path: Path) -> None:
    proc, report = _run_invariants_live(tmp_path, {"ward": {
        "expression_wl": "q[mu]*(p^2-r^2*s^2)", "momentum": "q", "index": "mu",
        "momentum_replacements": {"p": "r*s"}, "use_feyncalc": False,
    }})
    assert proc.returncode != 0 and not report
    assert "rational linear combinations" in proc.stdout + proc.stderr
