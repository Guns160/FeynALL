"""Security and resilience tests for wl_guard, MCP ToolAnnotations, and bounded license-seat retry."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from feynall_mcp.jobs import poll_job_status, submit_job
from feynall_mcp.runners.local import LocalRunner, build_stage_command_argv
from feynall_mcp.wl_guard import (
    DANGEROUS_WL_HEADS,
    WLSecurityError,
    sanitize_header_comment,
    validate_trusted_executable_path,
    validate_wl_math_expr,
)


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "feynall_data"))
    monkeypatch.delenv("FEYNALL_ALLOW_UNSAFE_LOCATIONS", raising=False)
    monkeypatch.delenv("FEYNALL_STRICT_TRUSTED_PATHS", raising=False)
    monkeypatch.delenv("FEYNALL_LICENSE_RETRY_MAX", raising=False)
    monkeypatch.delenv("FEYNALL_LICENSE_RETRY_DELAY_SEC", raising=False)
    monkeypatch.delenv("FEYNALL_JOB_TIMEOUT_SEC", raising=False)
    monkeypatch.delenv("FEYNALL_MIN_FREE_DISK_GB", raising=False)


# ---------------------------------------------------------------------------
# 1. Adversarial Wolfram Language injection rejection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        'Run["touch MARKER"]',
        'RunProcess[{"/bin/sh", "-c", "id"}]',
        'StartProcess[{"/bin/sh"}]',
        'Import["/etc/passwd"]',
        'Export["/tmp/pwn.txt", "pwned"]',
        'k^2; DeleteFile["x"]',
        'k^2; 1',
        'k^2 *) Run["id"] (*',
        'k^2 (* comment *)',
        '<< /etc/passwd',
        'k^2 >> "/tmp/out.m"',
        'k^2 >>> "/tmp/out.m"',
        '!!/etc/passwd',
        'k^2\r - m^2',
        'k^2\x0b - m^2',
        'k^2\x0c - m^2',
        'k^2\x85 - m^2',
        'k^2\u2028 - m^2',
        'k^2\u2029 - m^2',
        'k^2\nRun["id"]',
        'k^2\x00 - m^2',
        "",
        "   ",
        "(k1 + k2^2",
        "k1 + k2)",
        "(k1 + k2]",
        "SFAD[k1",
        "SFAD[k1]]",
        "{k1, k2",
        'k1 + "unterminated',
        'ToExpression["1+1"]',
        'LibraryFunctionLoad["libc", "system", {"UTF8String"}, Integer]',
        'System`Run["id"]',
        '"id" // Run',
        'Run @ "id"',
        'k^2 // UnknownEvilHead',
        'k^2 // (Run[#] &)',
        'Symbol["Run"]["id"]',
        'R\\:0075n["id"]',
        'k^2 \\[RawSemicolon] m^2',
        'f[x_] := x^2',
        'x = 1',
    ],
)
def test_validate_wl_math_expr_rejects_hostile_payloads(payload: str) -> None:
    with pytest.raises(WLSecurityError):
        validate_wl_math_expr(payload, field_name="propagator")


@pytest.mark.parametrize("head", sorted(DANGEROUS_WL_HEADS))
def test_validate_wl_math_expr_blocks_every_dangerous_head(head: str) -> None:
    with pytest.raises(WLSecurityError):
        validate_wl_math_expr(f'k^2 + {head}["arg"]')
    with pytest.raises(WLSecurityError):
        validate_wl_math_expr(f"k^2 + {head}")
    with pytest.raises(WLSecurityError):
        validate_wl_math_expr(f'System`{head}["arg"]')


def test_validate_wl_math_expr_flags_allow_rules_and_allow_feyncalc() -> None:
    assert validate_wl_math_expr("p^2 -> mb^2", allow_rules=True) == "p^2 -> mb^2"
    with pytest.raises(WLSecurityError):
        validate_wl_math_expr("p^2 -> mb^2", allow_rules=False)
    with pytest.raises(WLSecurityError):
        validate_wl_math_expr("expr /. {p^2 -> mb^2}", allow_rules=False)

    with pytest.raises(WLSecurityError):
        validate_wl_math_expr("ScalarProduct[p, p] = mb^2", allow_feyncalc=False)
    for value in ("ScalarProduct[p, p] = mb^2", "SPD[p, q] = s/2", "SP[p] == 1"):
        assert validate_wl_math_expr(value, allow_feyncalc=True) == value
    for invalid in ("x = 1", "x += 1", "SP[p] = x = 1", "SPD[p, q] =.", "SP[p] + f[x] = 1"):
        with pytest.raises(WLSecurityError):
            validate_wl_math_expr(invalid, allow_feyncalc=True)

    with pytest.raises(WLSecurityError):
        validate_wl_math_expr("expr // DiracSimplify", allow_feyncalc=False)
    assert validate_wl_math_expr("expr // DiracSimplify", allow_feyncalc=True) == "expr // DiracSimplify"


# ---------------------------------------------------------------------------
# 2. Header comment sanitization
# ---------------------------------------------------------------------------


def test_sanitize_header_comment_strips_controls_and_rejects_breakout() -> None:
    raw = "FeynALL\nline2\rline3\x0bline4\x0cline5\x85line6\u2028line7\u2029line8\x00end"
    cleaned = sanitize_header_comment(raw)
    for bad in ("\n", "\r", "\x0b", "\x0c", "\x85", "\u2028", "\u2029", "\x00"):
        assert bad not in cleaned
    assert "FeynALL" in cleaned and "end" in cleaned

    # Balanced nested comments stay inside WL comments safely
    assert sanitize_header_comment("Generated (* nested *) cleanly") == "Generated (* nested *) cleanly"

    # Unbalanced comment delimiters break out of (* ... *) and must raise WLSecurityError
    for hostile in (
        'k^2 *) Run["id"] (*',
        'comment *) Run["id"]',
        "comment (* unclosed",
        "comment (*)",
        "comment (* (* only one close *)",
    ):
        with pytest.raises(WLSecurityError):
            sanitize_header_comment(hostile)


# ---------------------------------------------------------------------------
# 3. Legitimate physics WL expressions (positive cases)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "expr",
    [
        "k^2 - m^2",
        "(k1 + k2)^2",
        "CenterDot[k[1], p]",
        "CenterDot[k1, p]",
        "p^2 -> mb^2",
        "SFAD[k1]",
        "SFAD[{{k1, 0}, {mb^2, 1}, 1}]",
        "FVD[p, mu]",
        "GSD[p]",
        "DiracTrace[(GSD[p]+mb).expr]",
        "DiracTrace[(GSD[p] + mb) . expr]/2",
        "SUNDelta[a, b]",
        "4*mb^2*(d - 2)/(d - 1)",
        "1/(2*eps^2) + 5/(4*eps) + 11/8 + 5*Pi^2/12 + I*Pi*Log[2]",
        "Sqrt[mb^2] + PolyLog[2, x] + Hlog[{0, 1}, x] + Zeta[3] + Gamma[1 + eps] + EulerGamma",
        "GaugeXi",
        "k1^2 - mb^2 // Expand // Simplify",
        "run_var + running + Runtime",
    ],
)
def test_validate_wl_math_expr_accepts_legitimate_physics_syntax(expr: str) -> None:
    assert validate_wl_math_expr(expr) == expr


# ---------------------------------------------------------------------------
# 4. Trusted executable path validation
# ---------------------------------------------------------------------------


def test_validate_trusted_executable_path_blocks_temp_and_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "calc_workspace"
    ws_bin = ws / "bin" / "wolframscript"
    ws_bin.parent.mkdir(parents=True)
    ws_bin.write_text("#!/bin/sh\n", encoding="utf-8")

    # Reject paths in /tmp and /var/tmp
    with pytest.raises(WLSecurityError):
        validate_trusted_executable_path("/tmp/fake_wolframscript")
    with pytest.raises(WLSecurityError):
        validate_trusted_executable_path("/var/tmp/fake_kira")

    # Reject paths inside workspace_dir (even when workspace is outside /tmp)
    with pytest.raises(WLSecurityError):
        validate_trusted_executable_path("/home/example_ws/bin/wolframscript", workspace_dir="/home/example_ws")

    # Reject relative paths
    with pytest.raises(WLSecurityError):
        validate_trusted_executable_path("./wolframscript", workspace_dir="/home/example_ws")

    # Sibling directory with matching string prefix must NOT be falsely rejected
    sibling = validate_trusted_executable_path("/home/example_ws_other/bin/tool", workspace_dir="/home/example_ws")
    assert sibling == Path("/home/example_ws_other/bin/tool").resolve()

    # Standard system path passes
    trusted = validate_trusted_executable_path("/usr/bin/env", workspace_dir="/home/example_ws")
    assert trusted == Path("/usr/bin/env").resolve()

    # Explicit allow_unsafe=True overrides temp & workspace rejection
    assert validate_trusted_executable_path("/tmp/fake_wolframscript", allow_unsafe=True) == Path(
        "/tmp/fake_wolframscript"
    ).resolve()
    assert validate_trusted_executable_path(ws_bin, workspace_dir=ws, allow_unsafe=True) == ws_bin.resolve()

    # FEYNALL_ALLOW_UNSAFE_LOCATIONS=1 also overrides rejection
    monkeypatch.setenv("FEYNALL_ALLOW_UNSAFE_LOCATIONS", "1")
    assert validate_trusted_executable_path("/tmp/fake_wolframscript") == Path("/tmp/fake_wolframscript").resolve()
    assert validate_trusted_executable_path(ws_bin, workspace_dir=ws) == ws_bin.resolve()


def test_local_runner_strict_trusted_paths_env_and_stage_argv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Verify amflow_cpp (.py) and physics_invariants (.wl) argv construction
    assert build_stage_command_argv("amflow_cpp", Path("/opt/ws/run_cpp.py"), {}) == [
        sys.executable,
        "/opt/ws/run_cpp.py",
    ]
    assert build_stage_command_argv(
        "physics_invariants",
        Path("/opt/ws/check_inv.wl"),
        {"wolframscript": "/usr/local/bin/wolframscript"},
    ) == ["/usr/local/bin/wolframscript", "-file", "/opt/ws/check_inv.wl"]

    # When FEYNALL_STRICT_TRUSTED_PATHS=1, a workspace/temp binary in profile is blocked
    ws = tmp_path / "ws_strict"
    stage_dir = ws / "05_numeric"
    stage_dir.mkdir(parents=True)
    wl_script = stage_dir / "check.wl"
    wl_script.write_text("Print[1];\n", encoding="utf-8")
    evil_ws = ws / "evil_wolframscript"
    evil_ws.write_text("#!/bin/sh\n", encoding="utf-8")

    monkeypatch.setenv("FEYNALL_STRICT_TRUSTED_PATHS", "1")
    runner = LocalRunner({"type": "local", "wolframscript": str(evil_ws)})
    with pytest.raises(WLSecurityError):
        runner.submit(
            job_id="strict_test_1",
            stage="physics_invariants",
            entry_path=wl_script,
            workspace_dir=ws,
            stage_input_dir=stage_dir,
            dry_run=True,
        )


# ---------------------------------------------------------------------------
# 5. Real stdio MCP protocol test for ToolAnnotations
# ---------------------------------------------------------------------------


EXPECTED_READ_ONLY_TOOLS = {
    "spec_validate",
    "convert_conventions",
    "job_logs",
    "pak_canonicalize",
}

EXPECTED_MUTATING_TOOLS = {
    "job_status",
    "mi_cache_lookup",
    "env_doctor",
    "profile_manage",
    "project_manage",
    "generate_script",
    "wolfram_eval_quick",
    "compare_numeric",
    "compare_pysecdec_aux",
    "export_report",
    "submit_job",
    "job_fetch_outputs",
    "job_cancel",
    "daemon_manage",
    "accel_profile",
}


@pytest.mark.asyncio
async def test_mcp_list_tools_exposes_tool_annotations(tmp_path: Path) -> None:
    plugin_root = Path(__file__).resolve().parents[1] / "plugins" / "feynall"
    env = dict(os.environ)
    env["FEYNALL_PLUGIN_ROOT"] = str(plugin_root)
    env["FEYNALL_DATA_DIR"] = str(tmp_path / "mcp_ann_data")
    env["FEYNALL_AUTO_HYPERFLINT"] = "0"
    env["PYTHONUTF8"] = "1"

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "feynall_mcp.server"],
        cwd=str(plugin_root / "mcp_server"),
        env=env,
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools_res = await session.list_tools()

            assert len(tools_res.tools) == 19
            by_name = {t.name: t for t in tools_res.tools}
            assert set(by_name) == EXPECTED_READ_ONLY_TOOLS | EXPECTED_MUTATING_TOOLS

            for name, tool in by_name.items():
                assert tool.annotations is not None, f"Missing ToolAnnotations on {name}"
                wire = tool.annotations.model_dump(by_alias=True)
                can_go_remote = name in {
                    "env_doctor", "profile_manage", "wolfram_eval_quick", "accel_profile", "submit_job",
                    "job_status", "job_logs", "job_fetch_outputs", "job_cancel",
                }
                assert wire["openWorldHint"] is can_go_remote, name

                if name in EXPECTED_READ_ONLY_TOOLS:
                    assert wire["readOnlyHint"] is True, f"{name} must have readOnlyHint=True"
                    assert wire["idempotentHint"] is True, f"{name} must have idempotentHint=True"
                    assert wire["destructiveHint"] is False, f"{name} must have destructiveHint=False"
                else:
                    assert wire["readOnlyHint"] is False, f"{name} must have readOnlyHint=False"
                    assert wire["destructiveHint"] is (name in {"job_cancel", "wolfram_eval_quick", "submit_job"}), name


# ---------------------------------------------------------------------------
# 6. Real detached supervisor bounded no_license_seat retry tests
# ---------------------------------------------------------------------------


def test_supervisor_license_retry_recovers_on_third_attempt(tmp_path: Path) -> None:
    ws = tmp_path / "ws_lic_recover"
    stage_dir = ws / "05_analytic"
    stage_dir.mkdir(parents=True)
    counter_file = tmp_path / "attempt_counter_recover.txt"
    script = stage_dir / "flaky_license.py"
    script.write_text(
        "import pathlib, sys\n"
        f"cf = pathlib.Path({str(counter_file)!r})\n"
        "n = int(cf.read_text(encoding='utf-8')) + 1 if cf.exists() else 1\n"
        "cf.write_text(str(n), encoding='utf-8')\n"
        "if n <= 2:\n"
        "    sys.stderr.write('Wolfram Engine license error occurred\\n')\n"
        "    sys.exit(69)\n"
        "print('RECOVERED_ON_ATTEMPT_3')\n",
        encoding="utf-8",
    )

    sub = submit_job(
        workspace_dir=ws,
        stage="subtropica",
        entry_script_or_config=script,
        resources={"license_retry_max": 2, "license_retry_delay_sec": 0.05},
    )
    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    assert st["state"] == "SUCCEEDED"
    assert st["exit_code"] == 0
    assert st["failure_reason"] is None
    assert st["resource_usage"]["license_retries_attempted"] == 2
    second_poll = poll_job_status(workspace_dir=ws, job_id=sub["job_id"])
    assert second_poll["resource_usage"]["license_retries_attempted"] == 2
    assert second_poll["exit_code"] == st["exit_code"]
    assert int(counter_file.read_text(encoding="utf-8")) == 3

    status_json = json.loads((Path(sub["staged_dir"]) / "status.json").read_text(encoding="utf-8"))
    assert status_json["state"] == "SUCCEEDED"
    assert status_json["license_retries_attempted"] == 2

    stdout_text = (Path(sub["staged_dir"]) / "logs" / "stdout.log").read_text(encoding="utf-8")
    assert "RECOVERED_ON_ATTEMPT_3" in stdout_text


def test_supervisor_license_retry_exhausted_reports_no_license_seat(tmp_path: Path) -> None:
    ws = tmp_path / "ws_lic_exhaust"
    stage_dir = ws / "05_analytic"
    stage_dir.mkdir(parents=True)
    counter_file = tmp_path / "attempt_counter_exhaust.txt"
    script = stage_dir / "always_no_license.py"
    script.write_text(
        "import pathlib, sys\n"
        f"cf = pathlib.Path({str(counter_file)!r})\n"
        "n = int(cf.read_text(encoding='utf-8')) + 1 if cf.exists() else 1\n"
        "cf.write_text(str(n), encoding='utf-8')\n"
        "sys.stderr.write('Wolfram Engine license error occurred\\n')\n"
        "sys.exit(69)\n",
        encoding="utf-8",
    )

    sub = submit_job(
        workspace_dir=ws,
        stage="subtropica",
        entry_script_or_config=script,
        resources={"license_retry_max": 2, "license_retry_delay_sec": 0.05},
    )
    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    assert st["state"] == "FAILED"
    assert st["exit_code"] == 69
    assert st["failure_reason"] == "no_license_seat"
    assert st["resource_usage"]["license_retries_attempted"] == 2
    second_poll = poll_job_status(workspace_dir=ws, job_id=sub["job_id"])
    assert second_poll["resource_usage"]["license_retries_attempted"] == 2
    assert second_poll["exit_code"] == st["exit_code"]
    assert int(counter_file.read_text(encoding="utf-8")) == 3

    status_json = json.loads((Path(sub["staged_dir"]) / "status.json").read_text(encoding="utf-8"))
    assert status_json["state"] == "FAILED"
    assert status_json["failure_reason"] == "no_license_seat"
    assert status_json["license_retries_attempted"] == 2


def test_supervisor_license_retry_respects_overall_timeout_and_waiting_status(tmp_path: Path) -> None:
    from typing import get_args

    from feynall_mcp.runners.base import JobState

    assert "WAITING_LICENSE" in get_args(JobState)
    ws = tmp_path / "ws_lic_timeout"
    stage_dir = ws / "05_analytic"
    stage_dir.mkdir(parents=True)
    script = stage_dir / "lic_fail_fast.py"
    script.write_text(
        "import sys\n"
        "sys.stderr.write('Wolfram Engine license error occurred\\n')\n"
        "sys.exit(69)\n",
        encoding="utf-8",
    )

    t0 = time.monotonic()
    sub = submit_job(
        workspace_dir=ws,
        stage="subtropica",
        entry_script_or_config=script,
        resources={
            "license_retry_max": 3,
            "license_retry_delay_sec": 5.0,
            "timeout_sec": 0.45,
        },
    )
    # Observe WAITING_LICENSE briefly before the overall timeout triggers
    seen_waiting = False
    status_path = Path(sub["staged_dir"]) / "status.json"
    # The supervisor starts its 450 ms budget *after* portable interpreter
    # startup. Include queueing time and stop at the first terminal state.
    deadline = t0 + 3.0
    while time.monotonic() < deadline:
        if status_path.exists():
            try:
                cur = json.loads(status_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                cur = {}
            if cur.get("state") in ("FAILED", "SUCCEEDED", "CANCELLED"):
                break
            if cur.get("state") == "WAITING_LICENSE":
                seen_waiting = True
                assert cur.get("license_retry_attempt") == 1
                assert cur.get("license_retry_max") == 3
                break
        time.sleep(0.02)

    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    elapsed = time.monotonic() - t0
    assert seen_waiting is True, "Expected supervisor to enter WAITING_LICENSE during retry backoff"
    assert elapsed < 3.0, f"Retry backoff ignored overall timeout_sec (elapsed={elapsed:.2f}s)"
    assert st["state"] == "FAILED"
    assert st["failure_reason"] == "timeout"
    assert st["exit_code"] == 124


def test_generate_script_rejects_hostile_wl_injection_payloads(tmp_path: Path) -> None:
    from feynall_mcp import server

    ws = tmp_path / "ws_hostile_gen"
    (ws / "03_amplitude").mkdir(parents=True)

    # 1. Hostile propagator in AMFlow/SubTropica/Blade
    bad_spec = ws / "03_amplitude" / "bad_prop.json"
    bad_spec.write_text(
        json.dumps(
            {
                "family_id": "badfam",
                "loops": ["k1"],
                "external_momenta": ["p"],
                "kinematics_wl": ["p^2 -> s"],
                "mass_dimensions": {"s": 2},
                "propagators_wl": ['k1^2; Run["touch /tmp/pwned"]', "(k1 - p)^2"],
            }
        ),
        encoding="utf-8",
    )
    for stage in ("amflow", "subtropica", "ibp_blade", "ibp_fire"):
        with pytest.raises(WLSecurityError):
            server.generate_script(stage=stage, workspace_dir=str(ws), spec_path=str(bad_spec))

    # 2. Hostile header comment breakout
    good_spec = ws / "03_amplitude" / "good.json"
    good_spec.write_text(
        json.dumps(
            {
                "family_id": "goodfam",
                "loops": ["k1"],
                "external_momenta": ["p"],
                "kinematics_wl": ["p^2 -> s"],
                "mass_dimensions": {"s": 2},
                "propagators_wl": ["k1^2", "(k1 - p)^2"],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(WLSecurityError):
        server.generate_script(
            stage="subtropica",
            workspace_dir=str(ws),
            spec_path=str(good_spec),
            options={"header_comment": 'safe *) Run["id"] (*'},
        )

    # 3. Hostile stripped_prefactor_wl in assemble
    with pytest.raises(WLSecurityError):
        server.generate_script(
            stage="assemble",
            workspace_dir=str(ws),
            spec_path=str(good_spec),
            options={"stripped_prefactor_wl": '1 + Export["/tmp/x", "y"]'},
        )


@pytest.mark.parametrize("stage", ["subtropica", "amflow", "ibp_blade", "ibp_fire"])
def test_integer_targets_required_in_generated_scripts(tmp_path: Path, stage: str) -> None:
    from feynall_mcp.templates import generate_stage_scripts

    path = tmp_path / "family.json"
    family = {"family_id": "f", "loops": ["k"], "propagators_wl": ["k^2-1"]}
    path.write_text(json.dumps(family))
    for invalid in ([1, 2], [True], [1.5], ["a"]):
        with pytest.raises(ValueError, match="integer index"):
            generate_stage_scripts(stage=stage, workspace_dir=tmp_path, spec_path=path, options={"integrals": [invalid]})
    for invalid_id in ("not a family name", "end\n"):
        path.write_text(json.dumps({**family, "family_id": invalid_id}))
        with pytest.raises(ValueError, match="family_id"):
            generate_stage_scripts(stage=stage, workspace_dir=tmp_path, spec_path=path)


def test_feynarts_options_require_structured_values(tmp_path: Path) -> None:
    from feynall_mcp.templates import generate_stage_scripts

    path = tmp_path / "model.json"
    path.write_text("{}")
    for opts in ({"selected_indices": [True]}, {"selected_indices": "{1, x}"}, {"exclude_rules_wl": ["q + p"]}):
        with pytest.raises(ValueError):
            generate_stage_scripts(stage="feynarts", workspace_dir=tmp_path, spec_path=path, options=opts)
    allowed = "$ExcludeTopologies[Vertex4] = FreeQ[#, Vertex[4]] &;"
    generated = generate_stage_scripts(
        stage="feynarts", workspace_dir=tmp_path, spec_path=path,
        options={"exclude_rules_wl": allowed, "selected_indices": "{1, 2}"},
    )
    assert allowed in Path(generated["entry_script_path"]).read_text()
