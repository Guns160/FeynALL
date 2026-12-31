"""Measure FeynALL plugin overhead offline or run a live one-loop AMFlow calculation."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from decimal import Decimal
from hashlib import sha256
from itertools import count, product
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter_ns

HERE = Path(__file__).resolve().parent


def benchmark(root: Path, ws: Path, repeat: int, *, live_amflow: bool = False) -> dict:
    plugin = root / "plugins/feynall"
    sys.path.insert(0, str(plugin / "mcp_server/src"))
    os.environ.update(FEYNALL_PLUGIN_ROOT=str(plugin), FEYNALL_DATA_DIR=str(ws / "data"))
    from feynall_mcp import server
    from feynall_mcp.accel.pak_canon import canonicalize_family_integrals
    from feynall_mcp.encoding import encode_wl_path
    from feynall_mcp.runners.local import LocalRunner

    if not Path(server.__file__).resolve().is_relative_to(plugin):
        raise RuntimeError(f"Unexpected server path: {server.__file__}")
    results = {}

    def measure(name, run, normalize=lambda result: result):
        # Warm filesystem and template caches. Hashing and verification are not timed.
        def digest(result):
            canonical = json.dumps(normalize(result), sort_keys=True, allow_nan=False)
            return sha256(canonical.encode()).hexdigest()

        expected = digest(run())
        samples = []
        for _ in range(repeat):
            start = perf_counter_ns()
            output = run()
            samples.append((perf_counter_ns() - start) / 1e6)
            if digest(output) != expected:
                raise RuntimeError(f"Non-deterministic output for {name}")
        results[name] = {"median_ms": median(samples), "samples_ms": samples, "sha256": expected}

    if live_amflow:
        # A unit-mass vacuum tadpole is an AMFlow SingleMass ending scheme.
        # It needs one licensed kernel and no external IBP reducer.
        os.environ["FEYNALL_BLADE_DIR"] = ""
        runs = count()

        def tadpole():
            case = ws / f"run-{next(runs)}"
            case.mkdir()
            spec = case / "family.json"
            spec.write_text(json.dumps({
                "family_id": "tad1u", "loops": ["k1"], "propagators_wl": ["k1^2 - 1"],
                "external_momenta": [], "kinematics_wl": [], "target_max_eps_order": 2,
            }), encoding="utf-8")
            entry = server.generate_script("amflow", str(case), str(spec), {
                "amflow_dir": str(plugin / "engines/amflow"), "skip_reduction": True, "threads": 1,
                "precision_digits": 20, "target_max_eps_order": 2, "de_solver": "MMA",
                "output_json_path": "./master_integrals_numeric.json",
            })["entry_script_path"]
            ticket = server.submit_job(str(case), "amflow", entry, profile="local",
                                       resources={"threads": 1, "stage_inputs": True, "timeout_sec": 90})
            jid = ticket["job_id"]
            deadline = monotonic() + 100
            try:
                while monotonic() < deadline:
                    state = server.job_status(str(case), jid, wait_seconds=10)["state"]
                    if state in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                        break
                else:
                    raise TimeoutError("AMFlow job did not complete")
            except BaseException:
                server.job_cancel(str(case), jid)
                raise
            if state != "SUCCEEDED":
                raise RuntimeError(f"AMFlow {state}: {server.job_logs(str(case), jid, tail_lines=10)}")
            fetched = server.job_fetch_outputs(str(case), jid)
            if not fetched["checksums_ok"]:
                raise RuntimeError("AMFlow output checksum mismatch")
            result = Path(fetched["dest_dir"]) / "master_integrals_numeric.json"
            return json.loads(result.read_text(encoding="utf-8"))

        def verify_tadpole(result):
            # Coefficients of -Exp[EulerGamma eps] Gamma[eps - 1], powers -1 through 2.
            expected = ["1", "1", "1.82246703342411321823620758", "1.42178139903758178976962820"]
            coeffs = result["integrals"][0]["eps_coefficients"]
            for order, value in enumerate(expected, start=-1):
                pair = coeffs[str(order)]
                error = abs(Decimal(pair["re"]) - Decimal(value)) + abs(Decimal(pair["im"]))
                if not error.is_finite() or error >= Decimal("1e-17"):
                    raise RuntimeError(f"Incorrect AMFlow coefficient at order {order}")
            return {k: v for k, v in result.items() if k not in {"timing_sec", "phase_timings"}}

        measure("amflow_tadpole", tadpole, verify_tadpole)
        return results

    def launch_cli():
        proc = subprocess.run(
            [sys.executable, str(plugin / "skills/feynall-run/scripts/pipeline.py"), "--help"],
            stdout=subprocess.PIPE, check=True, timeout=30,
        )
        if b"--spec" not in proc.stdout:
            raise RuntimeError("Pipeline help unavailable")
        return proc.returncode

    measure("pipeline_help", launch_cli)
    paper = json.loads((HERE / "papers/03_amflow_doublebox/benchmark.json").read_text(encoding="utf-8"))
    family = paper["physics"]
    numerators = [[1] * 7 + [-a, -b] for a, b in product(range(6), range(5))]
    cases = {
        "pak_numerators_30": numerators,
        "pak_powers_29": [list(p) + [0, 0] for p in product((1, 2), repeat=7) if sum(p) <= 9],
        "pak_sectors_64": [list(p) + [0, 0] for p in product((1, 0), repeat=7) if sum(p) >= 4],
    }
    for name, vectors in cases.items():
        measure(
            name, lambda: canonicalize_family_integrals(family, vectors),
            lambda r: {k: v for k, v in r.items() if k != "elapsed_ms"},
        )

    spec = ws / "family.json"
    spec.write_text(json.dumps(family), encoding="utf-8")
    measure(
        "blade_script",
        lambda: server.generate_script("ibp_blade", str(ws), str(spec), {
            "integrals": numerators, "header_comment": "Benchmark",
        }),
        lambda r: Path(r["entry_script_path"]).read_text(encoding="utf-8").replace(encode_wl_path(ws, quote=False), "<ws>"),
    )
    keys = [f"unknown{i}:0" for i in range(200)]
    measure("cni_misses_200", lambda: server.mi_cache_lookup("lookup", cni_keys=keys))

    (ws / "logs").mkdir()
    (ws / "logs/stdout.log").write_bytes(b"solver progress\n" * (1 << 19))
    runner = LocalRunner({"type": "local"})
    log_record = {"staged_dir": str(ws), "job_id": "benchmark"}
    measure("tail_8MiB", lambda: runner.read_logs(log_record, tail_lines=40), asdict)

    script = ws / "job" / "example.py"
    script.parent.mkdir()
    script.write_text("print('done')\n", encoding="utf-8")

    def short_job():
        ticket = server.submit_job(str(ws), "subtropica", str(script), profile="local",
                                   resources={"stage_inputs": True, "threads": 1})
        status = server.job_status(str(ws), ticket["job_id"], wait_seconds=15)
        if status["state"] != "SUCCEEDED":
            if status["state"] not in {"FAILED", "CANCELLED"}:
                server.job_cancel(str(ws), ticket["job_id"])
            raise RuntimeError(f"Short job failed: {status}")
        return status["state"]

    measure("local_python_job", short_job)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=HERE.parent, help="FeynALL checkout to benchmark")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--live-amflow", action="store_true",
                        help="Run the single-mass tadpole instead of offline tests. Requires one licensed Wolfram kernel.")
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--compare", type=Path, help="Prior JSON report. Fail if stable outputs changed.")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    baseline = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
    with TemporaryDirectory(prefix="feynall-runtime-") as temp:
        results = benchmark(args.root.resolve(), Path(temp).resolve(), args.repeat, live_amflow=args.live_amflow)
    if baseline is not None and results.keys() != baseline.keys():
        parser.error("Comparison must use the same set of benchmark cases")
    for name, data in results.items():
        ms = data["median_ms"]
        comparison = ""
        if baseline is not None:
            if data["sha256"] != baseline[name]["sha256"]:
                raise RuntimeError(f"Output changed for {name}")
            comparison = f"  {baseline[name]['median_ms'] / ms:.2f}x"
        print(f"{name:22} {ms:10.3f} ms{comparison}")
    if args.json_out:
        args.json_out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
