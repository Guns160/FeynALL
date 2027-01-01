"""Phase-2 Acceleration Layer tests & live benchmarks:
- Alexey Pak canonicalizer, edge-permutation invariance & Lee scaleless criterion across all 5 papers
- O(1) SQLite MI cache & read-only SubTropica library-bundled index vs O(N) linear JSON scan
- Live warm polymake daemon (Unix socket + TCP bearer-token auth + SQLite tropical cache + shim)
- Parallel orchestrator (dedup, elliptic early-routing, speculative overlap, telemetry) & upstream fork switcher
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

import pytest

from feynall_mcp.accel.pak_canon import (
    MICacheStore,
    SUBTROPICA_DATA_ATTRIBUTION,
    SubTropicaLibraryIndex,
    canonicalize_family_integrals,
    compute_symanzik_uf,
    detect_scaleless_lee,
    pak_canonicalize_uf,
)
from feynall_mcp.accel.parallel_orchestrator import (
    TelemetryStore,
    plan_master_integral_execution,
    run_parallel_fanout,
)
from feynall_mcp.accel.polymake_daemon import (
    PolymakeDaemonClient,
    PolymakeDaemonServer,
    TropicalFanCache,
    benchmark_cold_vs_warm,
    install_polymake_daemon_shim,
    normalize_polymake_script_for_cache,
)
from feynall_mcp.accel.upstream_forks import (
    configure_accel,
    get_accel_status,
    install_fork,
    resolve_engine_paths,
    switch_fork,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
PAPERS_DIR = REPO_ROOT / "benchmarks" / "papers"
UPSTREAM_SUBTROPICA = Path("/tmp/upstream_inspect/SubTropica")
UPSTREAM_AMFLOW = Path("/tmp/upstream_inspect/amflow")
LIBRARY_ROOT = Path(os.getenv("FEYNALL_TEST_SUBTROPICA", str(UPSTREAM_SUBTROPICA))).expanduser()


# ---------------------------------------------------------------------------
# 1. Exact Symanzik (U, F), Pak Canonicalization & Lee Scaleless Detection
# ---------------------------------------------------------------------------


def test_pak_canonicalization_across_all_five_published_papers():
    """Verify exact (U, F), non-scalelessness, and edge-permutation invariance on all 5 published benchmarks."""
    bench_files = sorted(PAPERS_DIR.glob("*/benchmark.json"))
    assert len(bench_files) == 5

    for bf in bench_files:
        data = json.loads(bf.read_text(encoding="utf-8"))
        phys = data["physics"]
        base_fam = {
            "family_id": phys["family_id"],
            "loops": phys["loops"],
            "external_momenta": phys["external_momenta"],
            "conservation": phys.get("conservation", []),
            "kinematics_wl": phys["kinematics_wl"],
            "propagators_wl": phys["propagators_wl"],
        }

        checked_any = False
        for target in data["target_integrals"]:
            nu = target["indices"]
            if len(nu) != len(base_fam["propagators_wl"]):
                # Companion 1-loop integral with shorter propagator list; handled separately
                continue
            checked_any = True

            res_orig = canonicalize_family_integrals(base_fam, [nu])
            assert res_orig["scaleless_count"] == 0, f"{data['id']}/{target['id']} wrongly flagged scaleless!"
            rep_orig = res_orig["unique_representatives"][0]
            assert rep_orig["U_terms"] >= 1 and rep_orig["F_terms"] >= 1

            # Permute propagators & indices in reverse order (and cyclic shift) -> exact same Pak hashes!
            n_p = len(nu)
            perm = list(reversed(range(n_p)))
            perm_fam = dict(base_fam)
            perm_fam["propagators_wl"] = [base_fam["propagators_wl"][i] for i in perm]
            perm_nu = [nu[i] for i in perm]

            res_perm = canonicalize_family_integrals(perm_fam, [perm_nu])
            rep_perm = res_perm["unique_representatives"][0]
            assert rep_perm["pak_sector_hash"] == rep_orig["pak_sector_hash"], f"Sector hash not perm-invariant on {data['id']}"
            # When no negative numerators exist (numerators record family index), integral hash is strictly perm-invariant too
            if all(x >= 0 for x in nu):
                assert rep_perm["pak_integral_hash"] == rep_orig["pak_integral_hash"], f"Integral hash not perm-invariant on {data['id']}"

        assert checked_any, f"No matching family integral tested for {data['id']}"


def test_pak_kinematic_renaming_sector_invariance_and_dedup():
    """Renaming mb -> M_b preserves pak_sector_hash; duplicate diagrams collapse to 1 unique representative."""
    fam1 = {
        "family_id": "n11_a",
        "loops": ["k1", "k2"],
        "external_momenta": ["p", "momlc"],
        "kinematics_wl": ["p^2 -> mb^2", "momlc^2 -> 0", "p*momlc -> pn"],
        "propagators_wl": ["k1^2", "k2^2", "(k1 + k2)^2", "(k2 - p)^2 - mb^2", "(k1 + p)^2 - mb^2", "k1*momlc", "k2*momlc"],
    }
    fam2 = {
        "family_id": "n11_b",
        "loops": ["q1", "q2"],
        "external_momenta": ["P", "n"],
        "kinematics_wl": ["P^2 -> M_heavy^2", "n^2 -> 0", "P*n -> Pn"],
        "propagators_wl": ["(q2 - P)^2 - M_heavy^2", "(q1 + q2)^2", "q1^2"],
    }
    r1 = canonicalize_family_integrals(fam1, [[1, 0, 1, 1, 0, 0, 0], [0, 1, 1, 0, 1, 0, 0]])
    r2 = canonicalize_family_integrals(fam2, [[1, 1, 1]])

    # Both integrals in fam1 are isomorphic 2-loop on-shell sunrises -> deduplicated to 1!
    assert r1["unique_count"] == 1
    assert r1["dedup_saved"] == 1
    # fam2 with renamed loop momenta, external momenta, mass symbol, and permuted edges has identical sector hash!
    assert r1["unique_representatives"][0]["pak_sector_hash"] == r2["unique_representatives"][0]["pak_sector_hash"]


def test_lee_scaleless_criterion_exact():
    """Verify instant detection of trivial (F=0) and non-trivial (U!=0, F!=0, V*c=1) scaleless integrals."""
    # 1. Massless 1-loop tadpole: F == 0
    uf1 = compute_symanzik_uf(["k1"], [], ["k1^2"], [], [1])
    ok1, reason1, _ = detect_scaleless_lee(uf1["U"], uf1["F"], 1)
    assert ok1 is True and reason1 == "F_identically_zero"

    # 2. Massless on-shell bubble (p^2 = 0): F == 0
    uf2 = compute_symanzik_uf(["k1"], ["p"], ["k1^2", "(k1 - p)^2"], ["p^2 -> 0"], [1, 1])
    ok2, _, _ = detect_scaleless_lee(uf2["U"], uf2["F"], 2)
    assert ok2 is True

    # 3. Non-trivial Lee criterion: k1^2, k1*n with n^2 = -1 (NO +1 shift!) -> U=x0, F=(1/4)x1^2 (BOTH non-zero!),
    # yet V=[[1,0],[0,2]] admits c=(1, 1/2) with V*c = (1,1)^T -> exact scaleless zero!
    uf3 = compute_symanzik_uf(["k1"], ["n"], ["k1^2", "k1*n"], ["n^2 -> -1"], [1, 1])
    assert uf3["U_terms"] == 1 and uf3["F_terms"] == 1
    ok3, reason3, witness3 = detect_scaleless_lee(uf3["U"], uf3["F"], 2)
    assert ok3 is True and reason3 == "lee_criterion_Vc_eq_1" and witness3 == ["1", "1/2"]

    # 4. Contrast: adding +1 shift (04_linear_propagator_hqet) breaks homogeneity -> non-scaleless!
    uf4 = compute_symanzik_uf(["l1"], ["n"], ["l1^2", "l1*n + 1"], ["n^2 -> -1"], [1, 1])
    ok4, _, _ = detect_scaleless_lee(uf4["U"], uf4["F"], 2)
    assert ok4 is False


# ---------------------------------------------------------------------------
# 2. Persistent MI Cache & Live O(1) vs O(N) SubTropica Library Index Benchmark
# ---------------------------------------------------------------------------


def test_mi_cache_store_and_synthetic_library_index(tmp_path: Path):
    cache = MICacheStore(tmp_path / "mi_cache.sqlite")
    cache.store(
        {
            "pak_integral_hash": "abc123",
            "pak_sector_hash": "sec123",
            "family_id": "n11fam",
            "indices": [1, 0, 1, 1, 0, 0, 0],
            "eps_order": 1,
            "analytic_wl": "1/(2*eps^2) + 5/(4*eps) + 11/8 + 5*Pi^2/12",
            "verified_digits": 35.0,
        }
    )
    hits = cache.lookup(["abc123"], min_eps_order=0)
    assert "abc123" in hits
    assert cache.lookup(["abc123"], min_eps_order=3) == {}
    assert cache.stats()["total_hits"] == 1

    # Synthetic read-only SubTropica library directory (MPL hit + elliptic early-route)
    lib_root = tmp_path / "mock_subtropica" / "library-bundled"
    (lib_root / "111__" / "001__").mkdir(parents=True)
    (lib_root / "1112_22__" / "1112_01__").mkdir(parents=True)
    (lib_root / "manifest.json").write_text(json.dumps({"version": 1, "commitSHA": "deadbeef"}), encoding="utf-8")
    (lib_root / "111__" / "001__" / "entry.json").write_text(
        json.dumps(
            {
                "CNickelIndex": "111||:001||",
                "Loops": 2,
                "NumPropagators": 3,
                "MassScales": 1,
                "FunctionClass": "MPL",
                "Results": [{"epsOrder": 0, "resultDataId": "r1", "alphabet": ["m^2"], "resultTeXPreview": "1/2/eps^2"}],
            }
        ),
        encoding="utf-8",
    )
    (lib_root / "111__" / "001__" / "results.json").write_text(
        json.dumps({"SchemaVersion": 1, "CNickelIndex": "111||:001||", "Results": {"r1": {"resultTeX": "1/2/eps^2"}}}),
        encoding="utf-8",
    )
    (lib_root / "1112_22__" / "1112_01__" / "entry.json").write_text(
        json.dumps(
            {
                "CNickelIndex": "1112|22||:1112|01||",
                "Loops": 4,
                "NumPropagators": 6,
                "MassScales": 2,
                "FunctionClass": "elliptic",
                "Genus": 1,
                "Results": [],
            }
        ),
        encoding="utf-8",
    )

    idx = SubTropicaLibraryIndex(tmp_path / "lib_idx.sqlite")
    build = idx.build_index(lib_root.parent)
    assert build["entries_indexed"] == 2 and build["entries_with_results"] == 1
    assert build["attribution"] == SUBTROPICA_DATA_ATTRIBUTION

    # Second build without force is an instant no-op (commitSHA match)
    assert idx.build_index(lib_root.parent)["rebuilt"] is False

    h_mpl = idx.lookup_cni("111||:001||")
    assert h_mpl is not None and h_mpl["has_results"] is True and h_mpl["early_route_to_amflow"] is False
    assert h_mpl["routing_hint"] == "library_hit" and "results_payload" in h_mpl

    h_ell = idx.lookup_cni("1112|22||:1112|01||")
    assert h_ell is not None and h_ell["early_route_to_amflow"] is True and h_ell["routing_hint"] == "amflow_only_elliptic"


@pytest.mark.skipif(not (LIBRARY_ROOT / "library-bundled").is_dir(), reason="Local upstream SubTropica inspect dir not present")
def test_live_subtropica_library_o1_vs_linear_scan_benchmark(tmp_path: Path):
    """使用本机实际安装的 SubTropica 积分库验收索引，不涉及积分计算。"""
    lib_dir = LIBRARY_ROOT / "library-bundled"
    idx = SubTropicaLibraryIndex(tmp_path / "live_lib_idx.sqlite")
    b = idx.build_index(LIBRARY_ROOT)
    assert b["entries_indexed"] >= 1000
    assert b["entries_with_results"] >= 350

    target_cni = "111||:001||"
    elliptic_cni = "1112|22||:1112|01||"

    # Measure upstream-style O(N) linear disk JSON scan (SubTropica.wl:6908-6911)
    t0 = time.perf_counter()
    found_linear = None
    for ef in sorted(lib_dir.rglob("entry.json")):
        obj = json.loads(ef.read_text(encoding="utf-8"))
        if obj.get("CNickelIndex") == target_cni:
            found_linear = obj
            break
    # Note: 111__ sorts near top, so also scan for a late-alphabetical key to measure realistic median scan
    late_cni = elliptic_cni
    t_lin0 = time.perf_counter()
    all_entries = sorted(lib_dir.rglob("entry.json"))
    last_entry_cni = json.loads(all_entries[-1].read_text(encoding="utf-8"))["CNickelIndex"]
    t_lin_full0 = time.perf_counter()
    for ef in all_entries:
        if json.loads(ef.read_text(encoding="utf-8")).get("CNickelIndex") == last_entry_cni:
            break
    linear_ms = (time.perf_counter() - t_lin_full0) * 1000.0
    assert found_linear is not None

    # Measure FeynALL O(1) SQLite lookup (averaged over 20 lookups)
    t_sq0 = time.perf_counter()
    for _ in range(20):
        res_late = idx.lookup_cni(last_entry_cni, load_compressed_results=False)
    sqlite_ms = ((time.perf_counter() - t_sq0) * 1000.0) / 20.0
    assert res_late is not None

    res_ell = idx.lookup_cni(late_cni, load_compressed_results=False)
    assert res_ell is not None and res_ell["early_route_to_amflow"] is True

    speedup = linear_ms / max(sqlite_ms, 1e-4)
    print(f"\n[LIVE BENCHMARK] SubTropica Library ({b['entries_indexed']} entries): linear_scan={linear_ms:.2f}ms vs SQLite_O1={sqlite_ms:.3f}ms => {speedup:.1f}x faster")
    assert speedup >= 50.0


# ---------------------------------------------------------------------------
# 3. Warm Polymake Daemon (Unix + TCP Token Auth + SQLite Cache + Live Benchmark)
# ---------------------------------------------------------------------------


def test_polymake_daemon_tcp_token_auth_and_perl_mock(tmp_path: Path):
    """Verify loopback TCP + bearer token auth (Windows<->WSL2 mode) and perl_mock fallback."""
    srv = PolymakeDaemonServer(
        transport="tcp",
        workers=2,
        backend="perl_mock",
        cache_db=tmp_path / "trop_cache.sqlite",
        runtime_dir=tmp_path / "run",
    )
    try:
        info = srv.start()
        assert info["transport"] == "tcp" and info["port"] and info["token"]

        # Wrong token MUST be rejected
        bad_client = PolymakeDaemonClient(transport="tcp", port=info["port"], token="wrong_token")
        assert bad_client.ping()["ok"] is False

        client = PolymakeDaemonClient(transport="tcp", port=info["port"], token=info["token"])
        assert client.ping()["ok"] is True

        out1 = tmp_path / "out1.pl"
        out2 = tmp_path / "out2.pl"
        s1 = tmp_path / "s1.pl"
        s2 = tmp_path / "s2.pl"
        body = 'use application "polytope";\nlocal_var_names<Polynomial>(qw(x_0 x_1));\nopen(FH, \'>\', "{OUT}");\nclose(FH);\n'
        s1.write_text(body.replace("{OUT}", str(out1)), encoding="ascii")
        s2.write_text(body.replace("{OUT}", str(out2)), encoding="ascii")

        # Normalization ignores volatile output paths
        h1, p1 = normalize_polymake_script_for_cache(s1.read_text())
        h2, p2 = normalize_polymake_script_for_cache(s2.read_text())
        assert h1 == h2 and p1 == str(out1) and p2 == str(out2)

        r1 = client.eval_script(s1)
        assert r1["ok"] is True and r1["cache_hit"] is False and out1.is_file()
        r2 = client.eval_script(s2)
        assert r2["ok"] is True and r2["cache_hit"] is True and out2.read_text() == out1.read_text()

        # Verify shim generator
        shim = install_polymake_daemon_shim(shim_dir=tmp_path / "shims", runtime_dir=tmp_path / "run")
        assert Path(shim["shim_path"]).is_file()
        assert "ConfigureSubTropica[PolymakePath ->" in shim["configure_wl"]
    finally:
        srv.stop()


def test_polymake_cold_vs_warm_daemon_benchmark_perl_mock():
    """Verify cold-vs-warm benchmark works identically when polymake is absent (CI / perl_mock fallback)."""
    res = benchmark_cold_vs_warm(workers=2, n_scripts=4, backend="perl_mock")
    assert res["backend"] == "perl_mock"
    assert res["byte_identical_warm"] is True
    assert res["byte_identical_hit"] is True


def test_live_polymake_cold_vs_warm_daemon_benchmark():
    """Live benchmark comparing real cold polymake --script vs warm PolymakeDaemonServer + SQLite tropical cache."""
    if not shutil.which("polymake"):
        with pytest.raises(FileNotFoundError, match="polymake"):
            benchmark_cold_vs_warm(backend="auto")
        return
    res = benchmark_cold_vs_warm(workers=2, n_scripts=4, backend="auto")
    print(
        f"\n[LIVE BENCHMARK] polymake ({res['backend']}, N={res['n_scripts']}): "
        f"cold={res['cold_total_ms']:.1f}ms | warm_miss={res['warm_miss_total_ms']:.1f}ms ({res['speedup_warm_miss']}x) | "
        f"cache_hit={res['warm_cache_hit_total_ms']:.2f}ms ({res['speedup_cache_hit']}x) | "
        f"byte_identical={res['byte_identical_warm'] and res['byte_identical_hit']}"
    )
    assert res["byte_identical_warm"] is True
    assert res["byte_identical_hit"] is True
    if shutil.which("polymake"):
        assert res["backend"] == "polymake"
        assert res["speedup_warm_miss"] >= 5.0
        assert res["speedup_cache_hit"] >= 50.0


# ---------------------------------------------------------------------------
# 4. Parallel Orchestrator, Telemetry & Upstream Fork Switcher
# ---------------------------------------------------------------------------


def test_parallel_orchestrator_dedup_elliptic_overlap_and_telemetry(tmp_path: Path):
    fam = {
        "family_id": "n11fam",
        "loops": ["k1", "k2"],
        "external_momenta": ["p", "momlc"],
        "kinematics_wl": ["p^2 -> mb^2", "momlc^2 -> 0", "p*momlc -> pn"],
        "propagators_wl": ["k1^2", "k2^2", "(k1 + k2)^2", "(k2 - p)^2 - mb^2", "(k1 + p)^2 - mb^2", "k1*momlc", "k2*momlc"],
    }
    cache = MICacheStore(tmp_path / "mi.sqlite")
    # Build tiny synthetic library with an elliptic entry
    lib_root = tmp_path / "lib" / "library-bundled"
    (lib_root / "ell" / "m1").mkdir(parents=True)
    (lib_root / "ell" / "m1" / "entry.json").write_text(
        json.dumps({"CNickelIndex": "ell:m1", "FunctionClass": "elliptic", "Genus": 1, "Results": []}),
        encoding="utf-8",
    )
    lib_idx = SubTropicaLibraryIndex(tmp_path / "lib.sqlite")
    lib_idx.build_index(lib_root.parent)

    # 4 requested integrals: 1 scaleless zero, 2 isomorphic sunrises (dedup to 1), 1 tagged elliptic
    plan = plan_master_integral_execution(
        families=[fam],
        integrals_by_family={
            "n11fam": [
                [1, 0, 0, 0, 0, 0, 0],  # scaleless zero
                [1, 0, 1, 1, 0, 0, 0],  # sunrise #1
                [0, 1, 1, 0, 1, 0, 0],  # isomorphic sunrise #2 -> deduplicated!
                [1, 1, 1, 1, 1, 0, 0],  # hinted as elliptic -> AMFlow-only
            ]
        },
        cni_hints={"n11fam:[1, 1, 1, 1, 1, 0, 0]": "ell:m1"},
        mi_cache=cache,
        lib_index=lib_idx,
    )
    assert plan["scaleless_pruned"] == 1
    assert plan["dedup_saved"] == 1
    assert plan["elliptic_short_circuited"] == 1
    assert plan["subtropica_to_compute"] == 1
    assert plan["amflow_to_compute"] == 2

    # Speculative Stage 5a/5b concurrent overlap speedup check
    fan = run_parallel_fanout(
        [
            ("stage5a_subtropica", lambda: (time.sleep(0.06), "ok_5a")[1]),
            ("stage5b_amflow", lambda: (time.sleep(0.06), "ok_5b")[1]),
        ],
        max_workers=2,
    )
    assert fan["results"] == {"stage5a_subtropica": "ok_5a", "stage5b_amflow": "ok_5b"}
    assert fan["parallel_overlap_speedup_x"] >= 1.5

    # Telemetry baseline vs fast comparison
    tel = TelemetryStore(tmp_path / "telemetry.sqlite")
    tel.record(benchmark_id="01_shape_qcd_n11", stage="subtropica", channel="upstream", timing_sec=12.0, matching_digits=35.0)
    tel.record(benchmark_id="01_shape_qcd_n11", stage="subtropica", channel="feynall-fast", timing_sec=0.8, cache_hits=1, matching_digits=35.0)
    summary = tel.speedup_summary("01_shape_qcd_n11")
    assert summary["comparisons"][0]["speedup_x"] == 15.0
    assert summary["geomean_speedup_x"] == 15.0


def test_upstream_forks_manager_and_license_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))

    # Create valid local mock checkouts honoring upstream licenses
    st_dir = tmp_path / "SubTropica_fast"
    st_dir.mkdir()
    (st_dir / "SubTropica.wl").write_text("(* mock *)\n", encoding="utf-8")
    (st_dir / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (st_dir / "LICENSE-DATA").write_text("CC BY-NC-SA 4.0\n", encoding="utf-8")

    amf_dir = tmp_path / "AMFlow_fast"
    amf_dir.mkdir()
    (amf_dir / "AMFlow.m").write_text("(* mock *)\n", encoding="utf-8")
    (amf_dir / "LICENSE.md").write_text("The MIT License (MIT)\n", encoding="utf-8")

    # Dry-run remote clone preview works cleanly without network
    dry = install_fork("subtropica", "feynall-fast", dry_run=True)
    assert dry["dry_run"] is True and "Guns160/SubTropica.git" in " ".join(dry["command"])

    # Register local checkouts and verify license validation + WL load header
    reg_st = install_fork("subtropica", "feynall-fast", local_source_path=st_dir)
    reg_amf = install_fork("amflow", "feynall-fast", local_source_path=amf_dir)
    assert reg_st["verification"]["valid"] is True
    assert reg_amf["verification"]["valid"] is True

    # Real upstream inspect dir verification if present on VM
    if UPSTREAM_SUBTROPICA.is_dir() and UPSTREAM_AMFLOW.is_dir():
        assert install_fork("subtropica", "upstream", local_source_path=UPSTREAM_SUBTROPICA)["verification"]["valid"] is True
        assert install_fork("amflow", "upstream", local_source_path=UPSTREAM_AMFLOW)["verification"]["valid"] is True

    # Workspace-scoped toggle baseline <-> fast
    ws = tmp_path / "ws"
    ws.mkdir()
    sw = switch_fork(subtropica_channel="upstream", amflow_channel="feynall-fast", workspace_dir=ws)
    assert sw["subtropica_channel"] == "upstream"
    assert sw["amflow_channel"] == "feynall-fast"
    assert "AMFlow.m" in sw["resolved_paths"]["amflow"]["wl_load_header"]

    cfg = configure_accel(mode="baseline", workspace_dir=ws)
    assert cfg["accel"]["pak_dedup"] is False and cfg["accel"]["subtropica_channel"] == "upstream"
    assert get_accel_status(ws)["accel"]["mode"] == "baseline"


@pytest.mark.parametrize("root_key", [None, "FEYNALL_ENGINES_ROOT", "FEYNALL_ENGINES_DIR"])
def test_accel_and_doctor_find_setup_engines_outside_plugin_data(tmp_path, monkeypatch, root_key):
    from feynall_mcp import doctor, server

    data = tmp_path / "plugin-data"
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(data))
    monkeypatch.delenv("FEYNALL_ENGINES_ROOT", raising=False)
    monkeypatch.delenv("FEYNALL_ENGINES_DIR", raising=False)
    root = home / ".feynall/engines"
    if root_key:
        root = tmp_path / "other engines"
        monkeypatch.setenv(root_key, str(root))
    paths = {}
    for engine, entry in (("subtropica", "SubTropica.wl"), ("amflow", "AMFlow.m")):
        path = root / engine / "feynall-fast"
        path.mkdir(parents=True)
        (path / entry).touch()
        paths[engine] = path.as_posix()
    monkeypatch.setattr(doctor, "discover_wolfram_candidates", lambda **kw: [])
    status = server.accel_profile(action="status")
    report = doctor.run_doctor(mode="quick")
    for engine, path in paths.items():
        active = status["resolved_paths"][engine]
        assert active["installed"] and active["path"] == path
        installed = status["installed"][engine]["feynall-fast"]
        assert installed["auto_discovered"] and installed["path"] == path
        assert report["tools"][engine]["path"] == path
    assert not (data / "engines.yaml").exists()
    (root / "amflow/feynall-fast/AMFlow.m").unlink()
    updated = get_accel_status()
    assert not updated["resolved_paths"]["amflow"]["installed"]
    assert "feynall-fast" not in updated["installed"]["amflow"]


@pytest.mark.parametrize("engine,marker", [("amflow", "AMFlow.m"), ("subtropica", "SubTropica.wl")])
def test_single_stage_looks_up_one_engine_and_resolves_data_once(tmp_path, monkeypatch, engine, marker):
    from feynall_mcp.accel import upstream_forks as forks

    data = tmp_path / "data"
    checkout = data / "engines" / engine / "feynall-fast"
    checkout.mkdir(parents=True)
    (checkout / marker).touch()
    calls = []
    probes = []
    is_file = Path.is_file

    def record_probe(path):
        if path.name in {"AMFlow.m", "SubTropica.wl"}:
            probes.append(path.name)
        return is_file(path)

    monkeypatch.setattr(forks, "resolve_data_dir", lambda: calls.append(data) or data)
    monkeypatch.setattr(Path, "is_file", record_probe)
    assert forks.resolve_engine_path(engine, tmp_path) == checkout.as_posix()
    assert calls == [data]
    assert probes == [marker]


def test_resolve_engine_paths_autodiscovers_setup_deps_fast_engines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """After setup_deps.sh installs into ~/.feynall/engines/*/feynall-fast, default runs auto-use them without engines.yaml."""
    from feynall_mcp.accel.upstream_forks import resolve_engine_paths
    from feynall_mcp.templates import generate_stage_scripts

    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("FEYNALL_ENGINES_ROOT", raising=False)

    st_fast = tmp_path / "data" / "engines" / "subtropica" / "feynall-fast"
    st_fast.mkdir(parents=True)
    (st_fast / "SubTropica.wl").write_text("(* mock fast *)\n", encoding="utf-8")

    amf_fast = tmp_path / "data" / "engines" / "amflow" / "feynall-fast"
    (amf_fast / "diffeq_solver").mkdir(parents=True)
    (amf_fast / "AMFlow.m").write_text("(* mock fast *)\n", encoding="utf-8")
    (amf_fast / "diffeq_solver" / "desolver").write_text("#!/bin/sh\n", encoding="utf-8")

    resolved = resolve_engine_paths()
    assert resolved["subtropica"]["installed"] is True
    assert resolved["subtropica"]["path"] == str(st_fast.resolve())
    assert resolved["amflow"]["installed"] is True
    assert resolved["amflow"]["path"] == str(amf_fast.resolve())
    assert resolved["amflow"]["desolver_bin"] == str((amf_fast / "diffeq_solver" / "desolver").resolve())

    # Default generate_script picks up feynall-fast and auto-enables DESolver -> "CPP"
    ws = tmp_path / "ws"
    ws.mkdir()
    spec = ws / "fam.json"
    spec.write_text(
        json.dumps(
            {
                "diagram_label": "tad",
                "families": [
                    {
                        "family_id": "tad1",
                        "loops": ["k1"],
                        "external_momenta": [],
                        "kinematics_wl": [],
                        "propagators_wl": ["k1^2 - 1"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    st_wl = Path(generate_stage_scripts(stage="subtropica", workspace_dir=ws, spec_path=spec)["entry_script_path"]).read_text(encoding="utf-8")
    amf_wl = Path(generate_stage_scripts(stage="amflow", workspace_dir=ws, spec_path=spec)["entry_script_path"]).read_text(encoding="utf-8")
    assert str(st_fast.resolve()) in st_wl
    assert str(amf_fast.resolve()) in amf_wl
    assert '"DESolver" -> "CPP"' in amf_wl

