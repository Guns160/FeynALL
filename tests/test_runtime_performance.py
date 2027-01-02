"""Regression guards for hot paths. Count work and check outputs without timing thresholds."""

from __future__ import annotations

import io
import json
import os
from fractions import Fraction
from hashlib import sha256
from itertools import permutations
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from feynall_mcp import doctor, jobs as job_api, server
from feynall_mcp.accel import pak_canon
from feynall_mcp.runners.base import JobStatusResult
from feynall_mcp.runners.local import LocalRunner, build_stage_command_argv
from feynall_mcp.templates import render_template

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "feynall"
SCRIPTS = PLUGIN / "skills" / "feynall-run" / "scripts"


def test_workspace_check_resolves_only_needed_roots(tmp_path, monkeypatch):
    from feynall_mcp import encoding

    ws, data = tmp_path / "work", tmp_path / "data"
    ws.mkdir()
    lookup = Mock(return_value=data)
    monkeypatch.setattr(encoding, "resolve_data_dir", lookup)
    for write in (False, True):
        assert encoding.validate_workspace_path("job.wl", ws, write=write) == ws / "job.wl"
    lookup.assert_not_called()
    target = data / "stored.json"
    assert encoding.validate_workspace_path(target, ws, write=True) == target
    lookup.assert_called_once_with()
    with pytest.raises(encoding.PathSecurityError):
        encoding.validate_workspace_path("../work-copy/job.wl", ws, write=True)


@pytest.mark.skipif(os.name != "posix", reason="symlinks require privileges on Windows")
def test_workspace_check_still_resolves_symlinks_on_each_call(tmp_path, monkeypatch):
    from feynall_mcp import encoding

    ws = tmp_path / "work"
    ws.mkdir()
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    assert encoding.validate_workspace_path("out/file", ws, write=True) == ws / "out/file"
    (ws / "out").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(encoding.PathSecurityError):
        encoding.validate_workspace_path("out/file", ws, write=True)


@pytest.mark.skipif(os.name != "posix", reason="symlinks require privileges on Windows")
@pytest.mark.parametrize("swapped", ["spec", "output"])
def test_script_generation_resolves_root_once_and_rechecks_members(tmp_path, monkeypatch, swapped):
    from feynall_mcp import encoding, templates

    ws = tmp_path.resolve() / "work"
    ws.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    spec = ws / "family.json"
    spec.write_text(json.dumps({"source_fr": "model.fr", "lagrangian_symbol": "LQCD"}))
    out = ws / "generated"
    resolve = Path.resolve
    calls = []

    def tracked(path, *args, **kwargs):
        calls.append(path)
        return resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", tracked)

    def generate():
        return templates.generate_stage_scripts(
            stage="feynrules", workspace_dir=ws, spec_path=spec.name,
            options={"output_subdir": out.name, "header_comment": "Test"},
        )

    assert Path(generate()["entry_script_path"]).is_file()
    assert calls.count(ws) == 1
    assert spec in calls and out in calls
    if swapped == "spec":
        spec.rename(outside / spec.name)
        spec.symlink_to(outside / spec.name)
    else:
        out.rename(ws / "previous")
        out.symlink_to(outside, target_is_directory=True)
    with pytest.raises(encoding.PathSecurityError):
        generate()
    assert calls.count(ws) == 2
    assert not (outside / "run_feynrules.wl").exists()


def test_quick_doctor_shares_one_data_root_only_within_one_call(tmp_path, monkeypatch):
    from feynall_mcp import profiles
    from feynall_mcp.accel import upstream_forks

    lookup = Mock(wraps=doctor.resolve_data_dir)
    for module in (doctor, upstream_forks, profiles):
        monkeypatch.setattr(module, "resolve_data_dir", lookup)
    for index, name in enumerate(("alpha", "beta"), 1):
        data = tmp_path / name
        engine = data / "custom"
        engine.mkdir(parents=True)
        (engine / "AMFlow.m").touch()
        (data / "profiles.yaml").write_text(json.dumps({"profiles": {name: {"type": "local"}}}))
        (data / "engines.yaml").write_text(json.dumps({
            "accel": {"amflow_channel": "feynall-fast"},
            "installed": {"amflow": {"feynall-fast": {"path": str(engine)}}},
        }))
        monkeypatch.setenv("FEYNALL_DATA_DIR", str(data))
        report = doctor.run_doctor(mode="quick")
        assert lookup.call_count == index
        assert name in report["profiles"]
        info = report["tools"]["amflow"]
        assert Path(info.get("configured_path") or info["path"]) == engine
        assert (data / "doctor_cache.json").is_file()


def test_local_cli_defers_stdio_and_numeric_comparison_imports():
    env = dict(os.environ, PYTHONPATH=str(PLUGIN / "mcp_server" / "src"))
    subprocess.run(
        [sys.executable, "-c", "import sys; from feynall_mcp import server; assert not {'mcp', 'mpmath'}.intersection(sys.modules)"],
        env=env, check=True,
    )


@pytest.mark.parametrize("binary", ["WolframKernel", "MathKernel", "wolframscript"])
def test_explicit_launcher_matches_profile_for_quick_and_detached_jobs(tmp_path, monkeypatch, binary):
    executable = str(tmp_path / binary)
    monkeypatch.setenv("FEYNALL_WOLFRAMSCRIPT", executable)
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    entry = tmp_path / "test.wl"
    entry.write_text("Print[42]")
    flags = ["-file"] if binary == "wolframscript" else ["-noinit", "-noprompt", "-script"]
    expected = [executable, *flags, str(entry)]
    assert build_stage_command_argv("amflow", entry, {}) == expected
    assert build_stage_command_argv("amflow", entry, {"wolframscript": executable}) == expected
    invoke = Mock(return_value=(0, "42", "", False))
    monkeypatch.setattr(job_api, "_run_isolated_subprocess", invoke)
    assert server.wolfram_eval_quick(str(tmp_path), script_path=str(entry))["exit_code"] == 0
    assert invoke.call_args.args[0] == expected


def test_explicit_windows_gui_kernel_is_excluded(monkeypatch):
    launcher = r"C:\Program Files\Wolfram\WolframKernel.exe"
    monkeypatch.setenv("FEYNALL_WOLFRAMSCRIPT", launcher)
    assert all(c["path"] != launcher for c in doctor.discover_wolfram_candidates(sys_override="Windows"))


@pytest.mark.parametrize(("target", "ready", "delays"), [
    ("local", True, []), ("local", False, [0.05, 0.1]), ("ssh", False, [0.5, 0.5]),
])
def test_wait_for_supervisor_preserves_remote_and_portable_polling(tmp_path, monkeypatch, target, ready, delays):
    record = {"state": "RUNNING", "stage": "amflow", "profile": "local", "pid": 123,
              "target_type": target, "output_files": []}
    monkeypatch.setattr(job_api, "get_job_record", lambda *_: record)
    monkeypatch.setattr(job_api, "resolve_profile_for_stage", lambda *a, **k: ("local", {}))
    runner = Mock()
    states = ["RUNNING"] if ready else ["RUNNING", "RUNNING"]
    runner.poll_status.side_effect = [JobStatusResult("test", state) for state in [*states, "SUCCEEDED"]]
    monkeypatch.setattr(job_api, "get_runner", lambda _: runner)
    wait = Mock(return_value=ready)
    monkeypatch.setattr(job_api, "_wait_for_local_supervisor", wait)
    clock = Mock(monotonic=Mock(return_value=0))
    monkeypatch.setattr(job_api, "time", clock)
    assert server.job_status(str(tmp_path), "test", wait_seconds=60)["state"] == "SUCCEEDED"
    if target == "local":
        wait.assert_called_once_with(123, 25)
    else:
        wait.assert_not_called()
    assert [call.args[0] for call in clock.sleep.call_args_list] == delays


def test_unsupported_process_descriptors_fall_back_without_waiting(monkeypatch):
    monkeypatch.delattr(os, "pidfd_open", raising=False)
    assert not job_api._wait_for_local_supervisor(123, 0.1)
    denied = Mock(side_effect=PermissionError)
    monkeypatch.setattr(os, "pidfd_open", denied, raising=False)
    assert not job_api._wait_for_local_supervisor(123, 0)
    denied.assert_not_called()
    assert not job_api._wait_for_local_supervisor(123, 0.1)
    denied.assert_called_once_with(123)


@pytest.mark.parametrize("weights", [None, [(1, 0), (2, 1), (2, 0), (2, 1)]])
def test_pak_projection_matches_lexicographic_reference(weights):
    poly = {
        (1, 0, 3, 0): {(): Fraction(-2, 3)},
        (0, 3, 0, 1): {(): Fraction(-2, 3)},
        (1, 3, 0, 0): {(("s", 1),): Fraction(1)},
        (0, 0, 1, 3): {(): Fraction(7)},
    }

    def rows(columns):
        return sorted((tuple(e[c] for c in columns), pak_canon._scalar_canonical_key(sc)) for e, sc in poly.items())

    def score(order):
        return [(tuple(weights[c] for c in order[:end]) if weights else (), rows(order[:end]))
                for end in range(1, 5)]

    expected = max(permutations(range(4)), key=score)
    assert pak_canon._pak_canonicalize_poly(poly, 4, edge_weights=weights) == (list(expected), rows(expected))


def test_fraction_free_lee_elimination_handles_cancellation_and_free_variables():
    one = {(): Fraction(1)}
    u = {(0, 2, 0): one, (1, 1, 0): one, (4, 4, 2): one}
    f = {(4, 4, 2): {(): Fraction(-1)}}
    assert pak_canon.detect_scaleless_lee(u, f, 3) == (True, "lee_criterion_Vc_eq_1", ["1/2", "1/2", "0"])
    assert pak_canon.detect_scaleless_lee(u, {**f, (2, 1, 0): one}, 3) == (False, "non_scaleless", None)
    assert pak_canon.detect_scaleless_lee({(4, 4, 2): one}, f, 3) == (True, "G_identically_zero", None)


def test_weighted_hash_matches_full_sorted_json(monkeypatch):
    uf = pak_canon.compute_symanzik_uf(["k"], ["p"], ["k^2", "(k+p)^2"], ["p^2 -> s"], [1, 1])
    poly = pak_canon._poly_mul(uf["U"], uf["F"])
    perm, rows = pak_canon._pak_canonicalize_poly(poly, 2, edge_weights=[(1, 0), (1, 0)])
    search = Mock(wraps=pak_canon._pak_canonicalize_poly)
    monkeypatch.setattr(pak_canon, "_pak_canonicalize_poly", search)
    sector = pak_canon._PakSector(uf["U"], uf["F"], 2)
    for basis in [None, {"terms": [["k*p", -1, 0]], "label": "质量"}, {"nested": {"b": 2, "a": 1}}]:
        convention = 'metric="x", μ'
        expected = json.dumps({
            "n_active": 2, "canon_exponents": [1, 1], "cuts": [0, 0],
            "momentum_basis": basis, "int_rows": rows, "conventions": convention,
        }, sort_keys=True, default=str)
        result = sector.integral([1, 1], [0, 0], basis, convention)
        assert result["canonical_permutation"] == perm
        assert result["pak_integral_hash"] == sha256(expected.encode()).hexdigest()
    assert search.call_count == 1  # Uniform weights and unchanged coefficient ranks.


def test_equal_weights_recompute_order_when_renaming_reverses_ranks():
    u = {(1, 0): {(): Fraction(1)}, (0, 1): {(): Fraction(1)}}
    f = {(2, 0): {(("z", 1),): Fraction(1)}, (0, 2): {(("a", 1),): Fraction(2)}}
    result = pak_canon.pak_canonicalize_uf(u, f, [1, 1])
    assert result["kinematic_renaming"] == {"z": "K0", "a": "K1"}
    assert result["sector_permutation"] == [0, 1]
    assert result["canonical_permutation"] == [1, 0]
    assert result["pak_integral_hash"] == "04103579a2113d7c73a14e88d3a625ed65e460f417a4ec9db25eb45424f01620"


def test_pak_reuses_work_within_family_only(monkeypatch):
    family = {
        "family_id": "bubble", "loops": ["k"], "external_momenta": ["p"], "kinematics_wl": ["p^2 -> s"],
        "propagators_wl": ["k^2", "(k + p)^2", "k*p", "unused!"], "cut_vector": [1, 0, 0, 0],
    }
    inputs = [
        [1, 1, 0, 0], [1, 0, 0, 0], [2, 1, 0, 0], [1, 1, -1, 0],
        [1, 0, -1, 0], [1, 1, 0, 0], [1, 1, -2, 0], [0, 1, 0, 0],
    ]
    calls = {}
    for name in ("_build_external_gram_matrix", "parse_propagator_quadratic_form", "detect_scaleless_lee",
                 "_pak_canonicalize_poly"):
        calls[name] = Mock(wraps=getattr(pak_canon, name))
        monkeypatch.setattr(pak_canon, name, calls[name])
    result = pak_canon.canonicalize_family_integrals(family, inputs)
    assert calls["_build_external_gram_matrix"].call_count == 1
    assert calls["parse_propagator_quadratic_form"].call_count == 2
    assert calls["detect_scaleless_lee"].call_count == 3
    # One non-zero sector with two distinct sets of positive powers.
    assert calls["_pak_canonicalize_poly"].call_count == 3
    rows = result["canonical_integrals"]
    assert [r["indices"] for r in rows] == inputs
    assert [r["input_index"] for r in result["unique_representatives"]] == [0, 2, 3, 6]
    assert [r["input_index"] for r in result["scaleless_zeros"]] == [1, 4, 7]
    # Existing SQLite entries depend on these exact pre-optimization hashes.
    assert rows[0]["pak_sector_hash"] == "72185c16c5b5ff04735ea30d81052881b589e60bdc0893e3163cdf9ae1340c22"
    assert rows[0]["pak_integral_hash"] == "aff914bad8e772ef411b810dd5d6d32b19969f803f68cec3d8a54a8a1f283a39"
    assert rows[3]["pak_integral_hash"] == "58bde730e1cd5fa5c9539e236de5b1abd39ffa34e12a405d6cb0093e66acce97"
    assert result["symmetry_map"][rows[0]["pak_integral_hash"]] == [0, 5]
    for field in ("indices", "active_propagator_indices", "canonical_permutation", "sector_permutation",
                  "canonical_exponents", "kinematic_renaming"):
        assert rows[0][field] is not rows[5][field]
        assert rows[0][field] is not rows[3][field]
    for change in ({"kinematics_wl": ["p^2 -> 0"]}, {"cut_vector": [0] * 4}, {"prescriptions": [-1]}):
        other = pak_canon.canonicalize_family_integrals({**family, **change}, inputs[:1])
        assert other["canonical_integrals"][0]["pak_integral_hash"] != rows[0]["pak_integral_hash"]
    with pytest.raises(ValueError, match="indices length"):
        pak_canon.canonicalize_family_integrals(family, [inputs[0], [1, 1]])


def test_large_mi_batch_counts_only_distinct_eligible_hits(tmp_path):
    cache = pak_canon.MICacheStore(tmp_path / "mi.sqlite")
    for key, order in [("early", 1), ("late", 2), ("filtered", 0)]:
        cache.store({"pak_integral_hash": key, "eps_order": order, "analytic_wl": "1 + eps + eps^2"})
    keys = ["early", "filtered", *[f"miss{i}" for i in range(1100)], "late", "early"]
    hits = cache.lookup(keys, min_eps_order=1)
    assert set(hits) == {"early", "late"}
    assert hits["early"]["hit_count"] == 0 and hits["early"]["analytic_mpmath"] is None
    assert cache.stats()["total_hits"] == 2
    assert cache.lookup(["late"])["late"]["hit_count"] == 1


def test_template_cache_isolated_by_path_and_reloads_edits(tmp_path, monkeypatch):
    from jinja2 import Environment

    compile_calls = Mock(wraps=Environment.compile)
    monkeypatch.setattr(Environment, "compile", lambda self, *a, **kw: compile_calls(self, *a, **kw))
    template = tmp_path / "test.j2"
    template.write_text("first {{ value }}")
    for value in range(3):
        assert render_template(template.name, {"value": value}, templates_dir=tmp_path) == f"first {value}"
    assert compile_calls.call_count == 1
    other = tmp_path / "other"
    other.mkdir()
    (other / template.name).write_text("second")
    assert render_template(template.name, {}, templates_dir=other) == "second"
    mtime = template.stat().st_mtime
    template.write_text("updated")
    os.utime(template, (mtime + 5, mtime + 5))
    assert render_template(template.name, {}, templates_dir=tmp_path) == "updated"


@pytest.mark.parametrize(("data", "limit"), [
    (b"", 5), (b"first\r\nlast\r\n", 2), (b"a\rb\rc", 2), (b"\xff\nnew\n", 1),
    ("行一\u2028二\r\n三".encode(), 2), (("头\n" + "字" * 11000 + "\nend").encode(), 2),
    (b"prefix\n" * 600 + b"\n", 900), (b"start\n" + b"x" * 25000, 0),
])
def test_log_tail_matches_full_utf8_read(tmp_path, data, limit):
    log = tmp_path / "logs" / "stdout.log"
    log.parent.mkdir()
    log.write_bytes(data)
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    tail = LocalRunner({}).read_logs({"staged_dir": str(tmp_path), "job_id": "test"}, tail_lines=limit)
    assert tail.lines == lines[-max(1, min(limit, 500)):]
    assert tail.truncated == (len(lines) > len(tail.lines))
    assert tail.total_bytes == len(data)


def test_status_tail_reads_only_a_suffix(tmp_path, monkeypatch):
    data = b"solver output\n" * 100000
    stream = io.BytesIO(data)
    read = Mock(wraps=stream.read)
    monkeypatch.setattr(stream, "read", read)
    monkeypatch.setattr(Path, "open", lambda *_: stream)
    tail = LocalRunner({}).read_logs({"staged_dir": str(tmp_path), "job_id": "test"}, tail_lines=40)
    assert tail.truncated and tail.lines == ["solver output"] * 40
    assert tail.total_bytes == len(data)
    assert read.call_count == 1 and 0 < read.call_args.args[0] < len(data) // 10


def test_parallel_jobs_can_rendezvous_and_recover_ordered_outputs(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    from local_jobs import run_jobs

    # Each child must observe its sibling before returning. This cannot pass
    # with serial execution, and requires neither a solver nor a timing ratio.
    requests = []
    for stage, peer in [("subtropica", "amflow"), ("amflow", "subtropica")]:
        script = tmp_path / stage / "entry.py"
        script.parent.mkdir()
        script.write_text(
            "from pathlib import Path\nimport time\n"
            f"Path({str(tmp_path / stage / 'ready')!r}).touch()\n"
            "deadline = time.monotonic() + 10\n"
            f"while not Path({str(tmp_path / peer / 'ready')!r}).exists():\n"
            "    assert time.monotonic() < deadline\n    time.sleep(0.02)\n"
            f"Path('result.txt').write_text({stage!r})\n", encoding="utf-8",
        )
        requests.append((stage, script, {"stage_inputs": True, "threads": 1}))
    jobs = [{"id": "earlier"}]
    destinations = run_jobs(tmp_path, requests, jobs, timeout_sec=15)
    assert [(dest / "result.txt").read_text() for dest in destinations] == ["subtropica", "amflow"]
    assert [job["stage"] for job in jobs[1:]] == ["subtropica", "amflow"]
    assert all(job["checksums_ok"] for job in jobs[1:])
    assert json.loads((tmp_path / "jobs.json").read_text()) == jobs


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("mismatch", [False, True])
def test_pipeline_keeps_dual_backend_gate(tmp_path, monkeypatch, parallel, mismatch):
    """Replace native engines with fixture outputs. Keep the real templates, schemas and verifier."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.setattr(os, "environ", os.environ.copy())
    import pipeline

    spec = json.loads((SCRIPTS.parent / "specs/phi4_selfenergy.json").read_text(encoding="utf-8"))
    spec.pop("assembly")
    spec["loop_orders"] = [1]
    spec["masters_policy"]["threads"] = 3
    source = tmp_path / "spec.json"
    pipeline._write_json(source, spec)
    ws = tmp_path / "fresh"
    monkeypatch.setattr(pipeline.masters, "_is_valid_blade_dir", lambda _: True)
    monkeypatch.setattr(pipeline, "_stage1_and_stage2", lambda *_: {1: [ws / "amp.m"]})
    calls = []
    ref = {"id": "M1", "family_id": "tad", "indices": [1]}

    def quick(ws, entry, engine_root, timeout_sec):
        assert entry.is_file()
        if entry.name.startswith("run_feyncalc_auto"):
            pipeline._write_json(entry.parent / "amplitude_family.json", {
                "diagram_label": "toy", "gli_round_trip": True, "families": [{
                    "family_id": "tad", "loops": ["k1"], "propagators_wl": ["k1^2 - 1"],
                    "amplitude_terms": [{"indices": [1], "coeff_wl": "1"}],
                }],
            })
        else:
            calls.append("assemble")
            pipeline._write_json(entry.parent / "assembled_summary.json", {
                "assembled_amplitude_wl": "1", "assembled_amplitude_tex": "1",
                "numeric_amplitude_wl": "1", "input_sha256": {},
            })

    def execute(stage, entry):
        assert entry.is_file()
        dest = ws / "outputs" / stage
        if stage == "ibp_blade_tad":
            pipeline._write_json(entry.parent / "ibp_reduction.json", {
                "backend": {}, "family_id": "tad", "reduction_complete": True, "unreduced_integrals": [],
                "master_integrals": [ref],
            })
        elif stage == "subtropica_tad":
            pipeline._write_json(dest / "master_integrals_analytic.json", {
                "integrals": [{**ref, "eps_coefficients_symbolic": {"0": "1"}}],
            })
        else:
            assert stage == "amflow_tad"
            pipeline._write_json(dest / "master_integrals_numeric.json", {
                "integrals": [{**ref, "eps_coefficients": {"0": {"re": "2" if mismatch else "1", "im": "0"}}}],
            })
        return dest

    def single(ws, entry, jobs, *, stage, timeout_sec, threads=1):
        assert timeout_sec == 17
        calls.append((stage, threads))
        return execute(stage, entry)

    def pair(ws, requests, jobs, *, timeout_sec):
        assert timeout_sec == 17 and all(opts["stage_inputs"] for _, _, opts in requests)
        calls.append([(stage, opts["threads"]) for stage, _, opts in requests])
        return [execute(stage, entry) for stage, entry, _ in requests]

    monkeypatch.setattr(pipeline, "_run_quick_script", quick)
    monkeypatch.setattr(pipeline, "_run_job", single)
    monkeypatch.setattr(pipeline, "run_jobs", pair)
    options = {"parallel_masters": True} if parallel else {}
    if mismatch:
        with pytest.raises(ValueError, match="dual-backend mismatch"):
            pipeline.run_schema_driven_pipeline(source, ws, timeout_sec=17, **options)
    else:
        result = pipeline.run_schema_driven_pipeline(source, ws, timeout_sec=17, **options)
        assert result["master_integrals_verified"]["tad"]["min_matching_digits"] >= 20
    stages = [("subtropica_tad", 1), ("amflow_tad", 3)]
    assert calls == [("ibp_blade_tad", 3)] + ([stages] if parallel else stages) + ([] if mismatch else ["assemble"])


@pytest.mark.parametrize("failure", ["submit", "interrupted", "checksum", "failed", "timeout", "poll", "peer_done"])
def test_group_failure_cancels_only_its_unfinished_jobs(tmp_path, monkeypatch, failure):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import local_jobs

    submissions = [{"job_id": "new1"}, RuntimeError("submit") if failure == "submit" else {"job_id": "new2"}]
    monkeypatch.setattr(server, "submit_job", Mock(side_effect=submissions))
    status = {"state": "RUNNING"}
    first = {"state": "FAILED" if failure == "failed" else "SUCCEEDED"}
    if failure in {"interrupted", "peer_done"}:
        first = KeyboardInterrupt()
    elif failure == "poll":
        first = RuntimeError("poll")
    elif failure == "timeout":
        first = status
        monkeypatch.setattr(local_jobs, "time", Mock(monotonic=Mock(side_effect=[0, 0, 2, 2])))
    responses = [status] if failure == "submit" else [first, status, status]
    if failure == "poll":
        responses[1] = RuntimeError("poll")
    if failure == "peer_done":
        responses[2] = {"state": "SUCCEEDED"}
    monkeypatch.setattr(server, "job_status", Mock(side_effect=responses))
    monkeypatch.setattr(server, "job_fetch_outputs", Mock(return_value={
        "dest_dir": str(tmp_path / "outputs"), "checksums_ok": failure != "checksum",
    }))
    monkeypatch.setattr(server, "job_logs", Mock(return_value={}))
    cancelled = []
    monkeypatch.setattr(server, "job_cancel", lambda ws, jid: cancelled.append(jid))
    error = {"interrupted": KeyboardInterrupt, "peer_done": KeyboardInterrupt, "timeout": TimeoutError}.get(
        failure, RuntimeError,
    )
    with pytest.raises(error):
        local_jobs.run_jobs(tmp_path, [("a", tmp_path / "a", {}), ("b", tmp_path / "b", {})],
                            [{"id": "existing"}], timeout_sec=1)
    assert cancelled == {
        "submit": ["new1"], "interrupted": ["new1", "new2"], "timeout": ["new1", "new2"],
        "failed": ["new2"], "checksum": ["new2"], "poll": ["new1", "new2"], "peer_done": ["new1"],
    }[failure]
