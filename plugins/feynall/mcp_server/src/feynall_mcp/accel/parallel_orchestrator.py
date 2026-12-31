"""Multi-integral parallel fan-out, speculative Stage 5a/5b overlap, and 1.0x vs Phase-2 telemetry."""

from __future__ import annotations

import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from feynall_mcp.accel.pak_canon import (
    MICacheStore,
    SubTropicaLibraryIndex,
    canonicalize_family_integrals,
)
from feynall_mcp.encoding import normalize_posix_path, resolve_data_dir


class TelemetryStore:
    """Persistent wall-clock speedup telemetry (~/.feynall/telemetry.sqlite) comparing upstream vs feynall-fast."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else (resolve_data_dir() / "telemetry.sqlite")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    benchmark_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    timing_sec REAL NOT NULL,
                    phase_timings_json TEXT,
                    cache_hits INTEGER NOT NULL DEFAULT 0,
                    scaleless_pruned INTEGER NOT NULL DEFAULT 0,
                    dedup_saved INTEGER NOT NULL DEFAULT 0,
                    matching_digits REAL,
                    recorded_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tel_bench ON runs(benchmark_id, stage, channel)")
            conn.commit()

    def record(
        self,
        *,
        benchmark_id: str,
        stage: str,
        channel: str,
        timing_sec: float,
        phase_timings: dict[str, float] | None = None,
        cache_hits: int = 0,
        scaleless_pruned: int = 0,
        dedup_saved: int = 0,
        matching_digits: float | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO runs (
                    benchmark_id, stage, channel, timing_sec, phase_timings_json,
                    cache_hits, scaleless_pruned, dedup_saved, matching_digits, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    benchmark_id,
                    stage,
                    channel,
                    float(timing_sec),
                    json.dumps(phase_timings or {}),
                    int(cache_hits),
                    int(scaleless_pruned),
                    int(dedup_saved),
                    matching_digits,
                    now,
                ),
            )
            conn.commit()
            row_id = cur.lastrowid
        return {"recorded": True, "id": row_id, "benchmark_id": benchmark_id, "channel": channel, "timing_sec": float(timing_sec)}

    def speedup_summary(self, benchmark_id: str | None = None) -> dict[str, Any]:
        """Compare latest 'upstream' (1.0x baseline) vs latest 'feynall-fast' per (benchmark_id, stage)."""
        with self._connect() as conn:
            if benchmark_id:
                rows = conn.execute("SELECT * FROM runs WHERE benchmark_id = ? ORDER BY id ASC", (benchmark_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM runs ORDER BY id ASC").fetchall()

        latest: dict[tuple[str, str, str], dict[str, Any]] = {}
        for r in rows:
            rec = dict(r)
            rec["phase_timings"] = json.loads(rec.pop("phase_timings_json") or "{}")
            latest[(rec["benchmark_id"], rec["stage"], rec["channel"])] = rec

        pairs = sorted({(b, s) for b, s, _ in latest.keys()})
        comparisons: list[dict[str, Any]] = []
        speedups: list[float] = []
        for bench, stage in pairs:
            base = latest.get((bench, stage, "upstream"))
            fast = latest.get((bench, stage, "feynall-fast"))
            ratio: float | None = None
            if base and fast and fast["timing_sec"] > 0:
                ratio = round(base["timing_sec"] / fast["timing_sec"], 3)
                speedups.append(ratio)
            comparisons.append(
                {
                    "benchmark_id": bench,
                    "stage": stage,
                    "baseline_sec": base["timing_sec"] if base else None,
                    "fast_sec": fast["timing_sec"] if fast else None,
                    "speedup_x": ratio,
                    "fast_cache_hits": fast["cache_hits"] if fast else 0,
                    "fast_scaleless_pruned": fast["scaleless_pruned"] if fast else 0,
                    "fast_dedup_saved": fast["dedup_saved"] if fast else 0,
                    "matching_digits": fast["matching_digits"] if fast else (base["matching_digits"] if base else None),
                }
            )

        geomean = None
        if speedups:
            prod = 1.0
            for s in speedups:
                prod *= s
            geomean = round(prod ** (1.0 / len(speedups)), 3)

        return {
            "db_path": normalize_posix_path(self.db_path),
            "total_records": len(rows),
            "comparisons": comparisons,
            "geomean_speedup_x": geomean,
        }


def plan_master_integral_execution(
    *,
    families: Sequence[dict[str, Any]],
    integrals_by_family: dict[str, Sequence[Sequence[int]]],
    cni_hints: dict[str, str] | None = None,
    min_eps_order: int = 0,
    mi_cache: MICacheStore | None = None,
    lib_index: SubTropicaLibraryIndex | None = None,
    conventions_key: str = "metric=+---|d=4-2*eps|measure=msbar",
) -> dict[str, Any]:
    """Deduplicate MIs across diagrams/families, prune scaleless zeros, hit caches, and route elliptic MIs to AMFlow."""
    t0 = time.perf_counter()
    cache = mi_cache or MICacheStore()
    global_unique: dict[str, dict[str, Any]] = {}
    scaleless_zeros: list[dict[str, Any]] = []
    cross_family_duplicates: list[dict[str, Any]] = []
    total_requested = 0

    for fam in families:
        fid = fam.get("family_id", "fam")
        ilist = integrals_by_family.get(fid, [])
        total_requested += len(ilist)
        if not ilist:
            continue
        res = canonicalize_family_integrals(fam, ilist, conventions_key=conventions_key)
        for z in res["scaleless_zeros"]:
            scaleless_zeros.append({"family_id": fid, **z})
        for rep in res["canonical_integrals"]:
            if rep["scaleless_zero"]:
                continue
            ihash = rep["pak_integral_hash"]
            if ihash in global_unique:
                cross_family_duplicates.append(
                    {"family_id": fid, "indices": rep["indices"], "duplicate_of_hash": ihash}
                )
            else:
                global_unique[ihash] = {"family_id": fid, **rep}

    # Tier-1 persistent SQLite MI cache lookup
    tier1_hits = cache.lookup(list(global_unique.keys()), min_eps_order=min_eps_order)

    cache_hits: list[dict[str, Any]] = []
    elliptic_amflow_only: list[dict[str, Any]] = []
    subtropica_queue: list[dict[str, Any]] = []
    amflow_queue: list[dict[str, Any]] = []

    # Numeric-only hits cannot replace the analytic result. Batch the remaining
    # hints before routing, preserving the original order of the two queues.
    analytic_hits = {
        key: hit for key, hit in tier1_hits.items()
        if hit["conventions_key"] == conventions_key and (hit["analytic_wl"] or hit["analytic_mpmath"])
    }
    pending_cnis: dict[str, str] = {}
    library_hits = {}
    if lib_index is not None and cni_hints:
        for ihash, rep in global_unique.items():
            if ihash not in analytic_hits:
                cni = cni_hints.get(ihash) or cni_hints.get(f"{rep['family_id']}:{rep['indices']}")
                if cni:
                    pending_cnis[ihash] = cni
        library_hits = lib_index.lookup_cnis(list(pending_cnis.values()), load_compressed_results=False)

    for ihash, rep in global_unique.items():
        hit = analytic_hits.get(ihash)
        if hit:
            cache_hits.append({"pak_integral_hash": ihash, "tier": "mi_cache", "record": hit})
            # 缺少当前运动学点的验证证据时，解析命中不能省略独立数值计算。
            amflow_queue.append(rep)
            continue

        # Optional Tier-2 read-only SubTropica library lookup when CNI hint is available
        cni = pending_cnis.get(ihash)
        if cni and cni in library_hits:
            lhit = library_hits[cni]
            if lhit["early_route_to_amflow"]:
                elliptic_amflow_only.append(
                    {
                        "pak_integral_hash": ihash,
                        "family_id": rep["family_id"],
                        "indices": rep["indices"],
                        "cni": cni,
                        "function_class": lhit["function_class"],
                        "genus": lhit["genus"],
                        "reason": "Skipped SubTropica LR search (elliptic / Genus >= 1); routed directly to AMFlow.",
                    }
                )
                amflow_queue.append(rep)
                continue
            if lhit["has_results"] and lhit.get("max_eps_order") is not None and lhit["max_eps_order"] >= min_eps_order:
                cache_hits.append({"pak_integral_hash": ihash, "tier": "subtropica_library", "record": lhit})
                amflow_queue.append(rep)
                continue

        subtropica_queue.append(rep)
        amflow_queue.append(rep)

    return {
        "total_requested": total_requested,
        "scaleless_pruned": len(scaleless_zeros),
        "dedup_saved": len(cross_family_duplicates),
        "cache_hits_count": len(cache_hits),
        "elliptic_short_circuited": len(elliptic_amflow_only),
        "subtropica_to_compute": len(subtropica_queue),
        "amflow_to_compute": len(amflow_queue),
        "scaleless_zeros": scaleless_zeros,
        "cache_hits": cache_hits,
        "elliptic_amflow_only": elliptic_amflow_only,
        "subtropica_queue": subtropica_queue,
        "amflow_queue": amflow_queue,
        "planning_ms": round((time.perf_counter() - t0) * 1000.0, 3),
    }


def run_parallel_fanout(
    tasks: Sequence[tuple[str, Callable[[], Any]]],
    *,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Execute independent Stage 5a (SubTropica) and Stage 5b (AMFlow) tasks concurrently and measure overlap speedup."""
    if not tasks:
        return {"results": {}, "wall_sec": 0.0, "sum_task_sec": 0.0, "parallel_overlap_speedup_x": 1.0}

    t_wall0 = time.perf_counter()
    results: dict[str, Any] = {}
    task_timings: dict[str, float] = {}

    def _run_one(label: str, fn: Callable[[], Any]) -> tuple[str, Any, float]:
        ts = time.perf_counter()
        val = fn()
        return label, val, time.perf_counter() - ts

    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(tasks)))) as ex:
        futs = [ex.submit(_run_one, label, fn) for label, fn in tasks]
        for f in as_completed(futs):
            label, val, dt = f.result()
            results[label] = val
            task_timings[label] = round(dt, 4)

    wall_sec = time.perf_counter() - t_wall0
    sum_sec = sum(task_timings.values())
    overlap_speedup = round(sum_sec / max(wall_sec, 1e-6), 3)

    return {
        "results": results,
        "task_timings_sec": task_timings,
        "wall_sec": round(wall_sec, 4),
        "sum_task_sec": round(sum_sec, 4),
        "parallel_overlap_speedup_x": overlap_speedup,
    }
