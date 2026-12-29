"""Persistent warm polymake worker daemon + SQLite tropical-fan cache + cross-OS client shim.

Eliminates cold Perl/polymake/PPL/CDD startup (~1.5-4.0s per SubTropica script!) by keeping a pool
of pre-warmed `polymake --script` workers (already loaded with `application "polytope"` and
`application "fan"`) serving requests over a Unix domain socket (Linux/macOS/WSL2) or loopback
TCP + bearer token (Windows <-> WSL2), backed by a persistent SQLite tropical-fan cache.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import queue
import re
import secrets
import shutil
import signal
import socket
import socketserver
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from feynall_mcp.doctor import which_augmented
from feynall_mcp.encoding import (
    has_non_ascii,
    normalize_posix_path,
    resolve_data_dir,
    validate_identifier,
    windows_to_wsl_path,
)


def _find_polymake_bin() -> str | None:
    """Locate polymake using doctor's augmented search path (~/.feynall/bin, ~/.local/bin, Homebrew, PATH)."""
    try:
        return which_augmented("polymake")
    except TypeError:
        # Respect unit tests monkeypatching shutil.which with a 1-arg callable.
        return shutil.which("polymake")


# Extracts `open(FH, '>', "<output_path>")` from SubTropica.wl-generated polymake scripts
_OUTPUT_OPEN_RE = re.compile(r"""open\s*\(\s*\w+\s*,\s*['"]>['"]\s*,\s*["']([^"']+)["']\s*\)""")
_CACHE_VERSION = 3
_GEOMETRY_SCRIPT_MARKERS = ("normal_fan", "MAXIMAL_CONES", "AFFINE_HULL", "$p-> FACETS", "$p->VERTICES")
_GEOMETRY_PAYLOAD_RE = re.compile(r"\A\s*\{\"(.*?)\",\"(.*?)\",\"(.*?)\",\"(.*?)\"\}\s*\Z", re.DOTALL)
_GEOMETRY_INT = r"[-+]?\d+"
_GEOMETRY_NUM = r"[-+]?\d+(?:/[1-9]\d*)?"
_GEOMETRY_MATRIX_ROW_RE = re.compile(rf"\s*{_GEOMETRY_NUM}(?:\s+{_GEOMETRY_NUM})*\s*")
_GEOMETRY_CONE_ROW_RE = re.compile(rf"\s*\{{\s*{_GEOMETRY_INT}(?:\s+{_GEOMETRY_INT})*\s*\}}\s*")

_POLYMAKE_WARM_WORKER_PL = r"""use application "polytope";
use application "fan";
$| = 1;
print "READY\n";
while (my $line = <STDIN>) {
    chomp $line;
    last if $line eq "QUIT";
    my $ok = 1;
    my $err = "";
    {
        local $@;
        eval {
            script($line);
        };
        if ($@) {
            $ok = 0;
            $err = $@;
            $err =~ s/[\r\n]+/ /g;
        }
    }
    print($ok ? "OK\n" : "ERR:$err\n");
}
"""

_PERL_MOCK_WORKER_PL = r"""use strict;
use warnings;
$| = 1;
print "READY\n";
while (my $line = <STDIN>) {
    chomp $line;
    last if $line eq "QUIT";
    my $ok = 1;
    my $err = "";
    eval {
        open(my $sfh, '<', $line) or die "cannot open $line: $!";
        local $/;
        my $code = <$sfh>;
        close($sfh);
        if ($code =~ /open\s*\(\s*\w+\s*,\s*['"]>['"]\s*,\s*["']([^"']+)["']\s*\)/) {
            my $out = $1;
            open(my $ofh, '>', $out) or die "cannot write $out: $!";
            print $ofh '{"0 1 0\n","1 0 0\n","{0}\n",""}';
            close($ofh);
        } else {
            die "no output file declaration found in mock script";
        }
    };
    if ($@) {
        $ok = 0;
        $err = $@;
        $err =~ s/[\r\n]+/ /g;
    }
    print($ok ? "OK\n" : "ERR:$err\n");
}
"""


def _valid_geometry_matrix(payload: str) -> bool:
    """Accept polymake's newline-delimited integer matrix, including one-column rows."""
    rows = [row for row in payload.splitlines() if row.strip()]
    return bool(rows) and all(_GEOMETRY_MATRIX_ROW_RE.fullmatch(row) for row in rows)


def _valid_geometry_cones(payload: str) -> bool:
    """Accept polymake's newline-delimited set-of-indices representation."""
    rows = [row for row in payload.splitlines() if row.strip()]
    return bool(rows) and all(_GEOMETRY_CONE_ROW_RE.fullmatch(row) for row in rows)


def validate_polymake_geometry_output(text: str) -> bool:
    """Validate the exact four payloads emitted by SubTropica's polymake script."""
    if not isinstance(text, str) or not text.strip():
        return False
    match = _GEOMETRY_PAYLOAD_RE.fullmatch(text)
    if not match:
        return False
    facets, vertices, cones, affine_hull = match.groups()
    return (
        _valid_geometry_matrix(facets)
        and _valid_geometry_matrix(vertices)
        and _valid_geometry_cones(cones)
        and (not affine_hull.strip() or _valid_geometry_matrix(affine_hull))
    )


def _is_geometry_script(script_text: str) -> bool:
    """Only apply geometry-output validation to SubTropica polytope/fan scripts."""
    return all(marker in script_text for marker in _GEOMETRY_SCRIPT_MARKERS)


def normalize_polymake_script_for_cache(script_text: str) -> tuple[str, str | None]:
    """Strip volatile output path from a SubTropica polymake script to compute a stable content hash.

    Returns (sha256_key, extracted_output_path).
    """
    m = _OUTPUT_OPEN_RE.search(script_text)
    output_path = m.group(1) if m else None
    normalized = _OUTPUT_OPEN_RE.sub('open(FH, ">", "__OUTPUT_PATH__")', script_text)
    normalized = "\n".join(line.strip() for line in normalized.splitlines() if line.strip() and not line.strip().startswith("#"))
    key = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return key, output_path


# ---------------------------------------------------------------------------
# Layer 1: Persistent Disk Tropical-Fan SQLite Cache
# ---------------------------------------------------------------------------


class TropicalFanCache:
    """Persistent disk cache mapping normalized polymake script hashes to exact output file payloads."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else (resolve_data_dir() / "tropical_cache.sqlite")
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
                CREATE TABLE IF NOT EXISTS tropical_fans (
                    script_hash TEXT PRIMARY KEY,
                    output_payload TEXT NOT NULL,
                    compute_ms REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.commit()

    def get(self, script_hash: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT output_payload FROM tropical_fans WHERE script_hash = ?", (script_hash,)).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE tropical_fans SET hit_count = hit_count + 1 WHERE script_hash = ?", (script_hash,))
            conn.commit()
            return str(row["output_payload"])

    def put(self, script_hash: str, output_payload: str, compute_ms: float) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO tropical_fans (script_hash, output_payload, compute_ms, created_at, hit_count)
                VALUES (?, ?, ?, ?, COALESCE((SELECT hit_count FROM tropical_fans WHERE script_hash = ?), 0))
                """,
                (script_hash, output_payload, float(compute_ms), now, script_hash),
            )
            conn.commit()

    def delete(self, script_hash: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM tropical_fans WHERE script_hash = ?", (script_hash,))
            conn.commit()

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS entries, COALESCE(SUM(hit_count), 0) AS total_hits, "
                "COALESCE(AVG(compute_ms), 0.0) AS avg_compute_ms FROM tropical_fans"
            ).fetchone()
        return {
            "db_path": normalize_posix_path(self.db_path),
            "entries": int(row["entries"]),
            "total_hits": int(row["total_hits"]),
            "avg_compute_ms": round(float(row["avg_compute_ms"]), 2),
        }


# ---------------------------------------------------------------------------
# Layer 2: Pre-Warmed Polymake Worker Process Pool
# ---------------------------------------------------------------------------


class _WarmPolymakeWorker:
    """Single pre-warmed polymake (or perl mock) subprocess serving repeated script() calls."""

    def __init__(
        self,
        worker_id: int,
        worker_script: Path,
        *,
        polymake_bin: str = "polymake",
        backend: Literal["polymake", "perl_mock"] = "polymake",
        max_jobs_before_recycle: int = 250,
    ) -> None:
        self.worker_id = worker_id
        self.worker_script = worker_script
        self.polymake_bin = polymake_bin
        self.backend = backend
        self.max_jobs_before_recycle = max_jobs_before_recycle
        self.jobs_handled = 0
        self.proc: subprocess.Popen[str] | None = None
        self._start()

    def _start(self) -> None:
        if self.backend == "polymake":
            cmd = [self.polymake_bin, "--script", str(self.worker_script)]
        else:
            perl_bin = shutil.which("perl") or "/usr/bin/perl"
            cmd = [perl_bin, str(self.worker_script)]

        env = dict(os.environ)
        env["LC_ALL"] = "C.UTF-8"
        env["LANG"] = "C.UTF-8"
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )
        assert self.proc.stdout is not None
        ready = self.proc.stdout.readline().strip()
        if ready != "READY":
            stderr_out = self.proc.stderr.read()[:500] if self.proc.stderr else ""
            self.close()
            raise RuntimeError(f"Warm {self.backend} worker #{self.worker_id} failed to start (got {ready!r}): {stderr_out}")
        self.jobs_handled = 0

    def run_script(self, script_path: Path) -> tuple[bool, str]:
        if self.proc is None or self.proc.poll() is not None or self.jobs_handled >= self.max_jobs_before_recycle:
            self.close()
            self._start()
        assert self.proc is not None and self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(f"{script_path}\n")
        self.proc.stdin.flush()
        resp = self.proc.stdout.readline().strip()
        self.jobs_handled += 1
        if resp == "OK":
            return True, ""
        if resp.startswith("ERR:"):
            return False, resp[4:]
        # Unexpected EOF or crash -> recycle worker
        self.close()
        return False, f"Worker exited unexpectedly (resp={resp!r})"

    def close(self) -> None:
        if self.proc is None:
            return
        try:
            if self.proc.poll() is None and self.proc.stdin is not None:
                self.proc.stdin.write("QUIT\n")
                self.proc.stdin.flush()
                self.proc.wait(timeout=3)
        except Exception:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                self.proc.kill()
        finally:
            self.proc = None


def _pool_cache_path(path: str | Path | None, backend: str) -> Path:
    # 旧缓存没有后端标识，不能证明其中的数据来自真实计算。
    base = Path(path) if path else resolve_data_dir() / "tropical_cache.sqlite"
    return base.with_name(f"{base.stem}.v{_CACHE_VERSION}.{backend}{base.suffix}")


class PolymakeWorkerPool:
    """Thread-safe pool of pre-warmed polymake workers with disk tropical-fan caching."""

    def __init__(
        self,
        *,
        workers: int = 2,
        polymake_bin: str | None = None,
        backend: Literal["auto", "polymake", "perl_mock"] = "auto",
        cache_db: str | Path | None = None,
        runtime_dir: str | Path | None = None,
    ) -> None:
        self.n_workers = max(1, int(workers))
        resolved_pm = polymake_bin or _find_polymake_bin()
        if backend != "perl_mock" and not resolved_pm:
            raise FileNotFoundError("polymake not found; perl_mock is for explicit tests only")
        self.backend: Literal["polymake", "perl_mock"] = "polymake" if backend == "auto" else backend
        self.polymake_bin = resolved_pm or "polymake"
        self.cache = TropicalFanCache(_pool_cache_path(cache_db, self.backend))

        self.runtime_dir = Path(runtime_dir) if runtime_dir else (resolve_data_dir() / "run")
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.worker_script = self.runtime_dir / f"warm_worker_{self.backend}.pl"
        self.worker_script.write_text(
            _POLYMAKE_WARM_WORKER_PL if self.backend == "polymake" else _PERL_MOCK_WORKER_PL,
            encoding="ascii",
        )

        self._pool: queue.Queue[_WarmPolymakeWorker] = queue.Queue()
        self._all_workers: list[_WarmPolymakeWorker] = []
        self._lock = threading.Lock()
        self._started = False
        self.stats_counters = {"requests": 0, "cache_hits": 0, "worker_runs": 0, "errors": 0}

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            # Spawn workers concurrently so startup latency is ~1x instead of N*x
            with ThreadPoolExecutor(max_workers=self.n_workers) as ex:
                futs = [
                    ex.submit(
                        _WarmPolymakeWorker,
                        i,
                        self.worker_script,
                        polymake_bin=self.polymake_bin,
                        backend=self.backend,
                    )
                    for i in range(self.n_workers)
                ]
                for f in futs:
                    w = f.result()
                    self._all_workers.append(w)
                    self._pool.put(w)
            self._started = True

    def eval_script(self, script_path: str | Path, *, use_cache: bool = True) -> dict[str, Any]:
        """Execute a SubTropica polymake script using cache-first + warm worker pool."""
        t0 = time.perf_counter()
        sp = Path(script_path).expanduser().resolve()
        if not sp.is_file():
            self.stats_counters["errors"] += 1
            return {"ok": False, "error": f"Script not found: {sp}", "cache_hit": False, "elapsed_ms": 0.0}

        script_text = sp.read_text(encoding="utf-8", errors="replace")
        script_hash, output_path_str = normalize_polymake_script_for_cache(script_text)
        is_geometry = _is_geometry_script(script_text)
        self.stats_counters["requests"] += 1

        # Geometry cache entries are trusted only after validating all four SubTropica payloads.
        if use_cache and output_path_str:
            cached = self.cache.get(script_hash)
            if cached is not None and (not is_geometry or validate_polymake_geometry_output(cached)):
                out_p = Path(output_path_str)
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(cached, encoding="utf-8")
                self.stats_counters["cache_hits"] += 1
                return {
                    "ok": True,
                    "cache_hit": True,
                    "script_hash": script_hash,
                    "output_path": output_path_str,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 3),
                }

            # Never let an invalid/legacy geometry payload suppress a real worker run.
            if cached is not None and is_geometry:
                self.cache.delete(script_hash)

        # 2. Layer-2 warm worker execution
        if not self._started:
            self.start()

        worker = self._pool.get()
        try:
            ok, err = worker.run_script(sp)
        finally:
            self._pool.put(worker)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.stats_counters["worker_runs"] += 1

        if not ok:
            self.stats_counters["errors"] += 1
            return {
                "ok": False,
                "cache_hit": False,
                "script_hash": script_hash,
                "error": err,
                "elapsed_ms": round(elapsed_ms, 3),
            }

        # Populate Layer-1 persistent cache on success
        if use_cache and output_path_str:
            out_p = Path(output_path_str)
            if out_p.is_file():
                payload = out_p.read_text(encoding="utf-8", errors="replace")
                if not is_geometry or validate_polymake_geometry_output(payload):
                    self.cache.put(script_hash, payload, elapsed_ms)
                elif is_geometry:
                    self.stats_counters["errors"] += 1
                    return {
                        "ok": False,
                        "cache_hit": False,
                        "script_hash": script_hash,
                        "output_path": output_path_str,
                        "error": "polymake geometry output failed SubTropica four-payload validation",
                        "elapsed_ms": round(elapsed_ms, 3),
                    }

        return {
            "ok": True,
            "cache_hit": False,
            "script_hash": script_hash,
            "output_path": output_path_str,
            "elapsed_ms": round(elapsed_ms, 3),
        }

    def batch_eval(self, script_paths: list[str], *, use_cache: bool = True) -> dict[str, Any]:
        """Fan out a batch of SubTropica polymake scripts across warm workers in one RPC call."""
        t0 = time.perf_counter()
        if not self._started:
            self.start()
        with ThreadPoolExecutor(max_workers=self.n_workers) as ex:
            results = list(ex.map(lambda p: self.eval_script(p, use_cache=use_cache), script_paths))
        total_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "ok": all(r["ok"] for r in results),
            "count": len(results),
            "cache_hits": sum(1 for r in results if r.get("cache_hit")),
            "results": results,
            "total_elapsed_ms": round(total_ms, 3),
        }

    def close(self) -> None:
        with self._lock:
            for w in self._all_workers:
                w.close()
            self._all_workers.clear()
            while not self._pool.empty():
                try:
                    self._pool.get_nowait()
                except queue.Empty:
                    break
            self._started = False


# ---------------------------------------------------------------------------
# Layer 3: Cross-OS Socket Server (Unix Domain Socket & Loopback TCP + Token)
# ---------------------------------------------------------------------------


def _make_handler(pool: PolymakeWorkerPool, auth_token: str | None):
    class _Handler(socketserver.StreamRequestHandler):
        def handle(self) -> None:
            raw = self.rfile.readline(1024 * 1024)
            if not raw:
                return
            try:
                req = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                self._reply({"ok": False, "error": f"Invalid JSON request: {exc}"})
                return

            if auth_token is not None and req.get("token") != auth_token:
                self._reply({"ok": False, "error": "Unauthorized daemon token"})
                return

            op = req.get("op")
            if op == "ping":
                self._reply(
                    {
                        "ok": True,
                        "backend": pool.backend,
                        "workers": pool.n_workers,
                        "stats": pool.stats_counters,
                        "cache": pool.cache.stats(),
                    }
                )
            elif op == "eval_script":
                res = pool.eval_script(req["script_path"], use_cache=bool(req.get("use_cache", True)))
                self._reply(res)
            elif op == "batch_eval":
                res = pool.batch_eval(req.get("script_paths", []), use_cache=bool(req.get("use_cache", True)))
                self._reply(res)
            else:
                self._reply({"ok": False, "error": f"Unknown op: {op!r}"})

        def _reply(self, payload: dict[str, Any]) -> None:
            self.wfile.write((json.dumps(payload) + "\n").encode("utf-8"))
            self.wfile.flush()

    return _Handler


class _ThreadingUnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


class _ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


class PolymakeDaemonServer:
    """Embeddable or standalone warm polymake daemon server over Unix socket or loopback TCP."""

    def __init__(
        self,
        *,
        transport: Literal["unix", "tcp"] = "unix",
        socket_path: str | Path | None = None,
        tcp_port: int = 0,
        workers: int = 2,
        polymake_bin: str | None = None,
        backend: Literal["auto", "polymake", "perl_mock"] = "auto",
        cache_db: str | Path | None = None,
        runtime_dir: str | Path | None = None,
    ) -> None:
        self.runtime_dir = Path(runtime_dir) if runtime_dir else (resolve_data_dir() / "run")
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.transport: Literal["unix", "tcp"] = "tcp" if os.name == "nt" else transport
        self.socket_path = Path(socket_path) if socket_path else (self.runtime_dir / "polymake.sock")
        self.tcp_port = tcp_port
        self.auth_token: str | None = secrets.token_hex(32) if self.transport == "tcp" else None
        self.pool = PolymakeWorkerPool(
            workers=workers,
            polymake_bin=polymake_bin,
            backend=backend,
            cache_db=cache_db,
            runtime_dir=self.runtime_dir,
        )
        self._server: socketserver.BaseServer | None = None
        self._thread: threading.Thread | None = None
        self.bound_port: int | None = None

    def start(self) -> dict[str, Any]:
        self.pool.start()
        handler = _make_handler(self.pool, self.auth_token)
        if self.transport == "unix":
            if self.socket_path.exists():
                self.socket_path.unlink()
            self._server = _ThreadingUnixServer(str(self.socket_path), handler)
            try:
                os.chmod(self.socket_path, 0o600)
            except OSError:
                pass
        else:
            self._server = _ThreadingTCPServer(("127.0.0.1", self.tcp_port), handler)
            self.bound_port = int(self._server.server_address[1])
            tok_file = self.runtime_dir / "polymake.token"
            tok_file.write_text(self.auth_token or "", encoding="ascii")
            try:
                os.chmod(tok_file, 0o600)
            except OSError:
                pass

        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self._thread.start()
        return self.endpoint_info()

    def endpoint_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "running": self._server is not None,
            "transport": self.transport,
            "backend": self.pool.backend,
            "cache_version": _CACHE_VERSION,
            "workers": self.pool.n_workers,
            "cache": self.pool.cache.stats(),
        }
        if self.transport == "unix":
            info["socket_path"] = normalize_posix_path(self.socket_path)
        else:
            info["host"] = "127.0.0.1"
            info["port"] = self.bound_port
            info["token"] = self.auth_token
        return info

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None
        self.pool.close()
        if self.transport == "unix" and self.socket_path.exists():
            try:
                self.socket_path.unlink()
            except OSError:
                pass


class PolymakeDaemonClient:
    """Thin client talking to a running PolymakeDaemonServer over Unix socket or loopback TCP."""

    def __init__(
        self,
        *,
        transport: Literal["unix", "tcp"] = "unix",
        socket_path: str | Path | None = None,
        host: str = "127.0.0.1",
        port: int | None = None,
        token: str | None = None,
        timeout_sec: float = 120.0,
    ) -> None:
        self.transport = transport
        self.socket_path = Path(socket_path) if socket_path else (resolve_data_dir() / "run" / "polymake.sock")
        self.host = host
        self.port = port
        self.token = token
        self.timeout_sec = timeout_sec

    def _call(self, payload: dict[str, Any]) -> dict[str, Any]:
        req = dict(payload)
        if self.token is not None:
            req["token"] = self.token
        raw_req = (json.dumps(req) + "\n").encode("utf-8")

        if self.transport == "unix":
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(self.timeout_sec)
            sock.connect(str(self.socket_path))
        else:
            if self.port is None:
                raise ValueError("TCP port is required for transport='tcp'")
            sock = socket.create_connection((self.host, self.port), timeout=self.timeout_sec)
            sock.settimeout(self.timeout_sec)

        with sock:
            sock.sendall(raw_req)
            chunks: list[bytes] = []
            while True:
                data = sock.recv(65536)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
        return json.loads(b"".join(chunks).decode("utf-8"))

    def ping(self) -> dict[str, Any]:
        return self._call({"op": "ping"})

    def eval_script(self, script_path: str | Path, *, use_cache: bool = True) -> dict[str, Any]:
        return self._call({"op": "eval_script", "script_path": str(script_path), "use_cache": use_cache})

    def batch_eval(self, script_paths: list[str], *, use_cache: bool = True) -> dict[str, Any]:
        return self._call({"op": "batch_eval", "script_paths": [str(p) for p in script_paths], "use_cache": use_cache})


# ---------------------------------------------------------------------------
# Drop-In Client Shim Generator & Daemon Lifecycle Manager
# ---------------------------------------------------------------------------


def _daemon_state_path(runtime_dir: Path | None = None) -> Path:
    rdir = runtime_dir or (resolve_data_dir() / "run")
    rdir.mkdir(parents=True, exist_ok=True)
    return rdir / "polymake_daemon.json"


def install_polymake_daemon_shim(
    shim_dir: Path | None = None,
    *,
    runtime_dir: Path | None = None,
    python_exe: str | None = None,
) -> dict[str, str]:
    """Generate a drop-in executable shim (`polymake-daemon-client` or `.cmd`) for $PolymakeCommand."""
    sdir = shim_dir or (resolve_data_dir() / "shims")
    sdir.mkdir(parents=True, exist_ok=True)
    py = python_exe or sys.executable
    mod_path = Path(__file__).resolve()
    state_file = _daemon_state_path(runtime_dir)

    if os.name == "nt":
        shim_path = sdir / "polymake-daemon.cmd"
        body = (
            "@echo off\r\n"
            "setlocal\r\n"
            "set PYTHONUTF8=1\r\n"
            f'"{py}" "{mod_path}" client --state-file "{state_file}" -- %*\r\n'
            "exit /b %ERRORLEVEL%\r\n"
        )
        shim_path.write_text(body, encoding="ascii")
    else:
        shim_path = sdir / "polymake-daemon-client"
        body = (
            "#!/usr/bin/env sh\n"
            f'exec "{py}" "{mod_path}" client --state-file "{state_file}" -- "$@"\n'
        )
        shim_path.write_text(body, encoding="utf-8")
        os.chmod(shim_path, 0o755)

    posix_shim = normalize_posix_path(shim_path)
    return {
        "shim_path": posix_shim,
        "configure_wl": f'ConfigureSubTropica[PolymakePath -> "{posix_shim}"];',
        "state_file": normalize_posix_path(state_file),
    }


def benchmark_cold_vs_warm(
    *,
    workers: int = 2,
    n_scripts: int = 4,
    backend: Literal["auto", "polymake", "perl_mock"] = "auto",
    runtime_dir: Path | None = None,
) -> dict[str, Any]:
    """Run a live cold-spawn vs warm-daemon (cache miss + cache hit) microbenchmark."""
    pm_bin = _find_polymake_bin()
    if backend != "perl_mock" and not pm_bin:
        raise FileNotFoundError("polymake not found; request perl_mock explicitly for a simulated benchmark")
    actual_backend: Literal["polymake", "perl_mock"] = "polymake" if backend == "auto" else backend

    with tempfile.TemporaryDirectory(prefix="feynall_pm_bench_") as td:
        td_p = Path(td)
        # Build N distinct real 2-loop/3-variable SubTropica-style polymake scripts
        poly_cases = [
            (["x_0", "x_1"], "1 + x_0 + x_1 + x_0*x_1", "x_0 + x_1 + x_0^2 + x_0*x_1"),
            (["x_0", "x_1", "x_2"], "x_0 + x_1 + x_2", "x_0*x_1 + x_1*x_2 + x_0*x_2 + x_2^2"),
            (["x_0", "x_1", "x_2"], "1 + x_0 + x_1 + x_2", "x_0*x_1 + x_0*x_2 + x_1^2 + x_2"),
            (["x_0", "x_1", "x_2", "x_3"], "x_0*x_1 + x_2*x_3 + x_0*x_2", "x_0*x_1*x_2 + x_1*x_2*x_3 + x_0^2*x_3"),
        ]

        def _write_case(prefix: str, idx: int) -> tuple[Path, Path]:
            vs, p1, p2 = poly_cases[idx % len(poly_cases)]
            dummy = "".join(f"+0*{v}" for v in vs)
            of = td_p / f"{prefix}_out_{idx}.pl"
            sf = td_p / f"{prefix}_script_{idx}.pl"
            sf.write_text(
                f'use application "polytope";\n'
                f'use application "fan";\n'
                f'local_var_names<Polynomial>(qw({" ".join(vs)}));\n'
                f"declare $projectQ=0;\n"
                f"declare $poly1 = new Polynomial('{p1}{dummy}');\n"
                f"declare $p1 = newton($poly1);\n"
                f"declare $p = $p1;\n"
                f"declare $poly2 = new Polynomial('{p2}{dummy}');\n"
                f"declare $p2 = newton($poly2);\n"
                f"$p = minkowski_sum($p, $p2);\n"
                f"declare $fn = normal_fan($p);\n"
                f"declare $fs = $p->FACETS;\n"
                f'open(FH, \'>\', "{of}");\n'
                f"print FH '{{'; print FH '\"'; print FH $fs; print FH '\",\"';\n"
                f"print FH $p->VERTICES; print FH '\",\"'; print FH $fn->MAXIMAL_CONES;\n"
                f"print FH '\",\"'; print FH $p->AFFINE_HULL; print FH '\"}}';\n"
                f"close(FH);\n",
                encoding="ascii",
            )
            return sf, of

        cold_pairs = [_write_case("cold", i) for i in range(n_scripts)]
        warm_pairs = [_write_case("warm", i) for i in range(n_scripts)]
        hit_pairs = [_write_case("hit", i) for i in range(n_scripts)]

        # 1. Measure cold sequential baseline (matching SubTropica.wl Run[$PolymakeCommand ...])
        cold_outputs: list[str] = []
        t0 = time.perf_counter()
        if actual_backend == "polymake":
            for sf, of in cold_pairs:
                r = subprocess.run([pm_bin or "polymake", "--script", str(sf)], capture_output=True, text=True, check=True)
                cold_outputs.append(of.read_text(encoding="utf-8"))
        else:
            perl_bin = shutil.which("perl") or "/usr/bin/perl"
            mock_exec = td_p / "cold_mock.pl"
            mock_exec.write_text(
                "use strict; use warnings;\n"
                "my $f = $ARGV[0];\n"
                "open(my $fh, '<', $f) or die \"cannot open $f: $!\";\n"
                "local $/; my $c = <$fh>; close($fh);\n"
                "if ($c =~ /open\\s*\\(\\s*\\w+\\s*,\\s*['\"]>['\"]\\s*,\\s*[\"']([^\"']+)[\"']\\s*\\)/) {\n"
                "    open(my $o, '>', $1) or die \"cannot write $1: $!\";\n"
                "    print $o '{\"0 1 0\\n\",\"1 0 0\\n\",\"{0}\\n\",\"\"}';\n"
                "    close($o);\n"
                "} else { die \"no output file declaration found in mock script\"; }\n",
                encoding="ascii",
            )
            for sf, of in cold_pairs:
                subprocess.run([perl_bin, str(mock_exec), str(sf)], check=True)
                cold_outputs.append(of.read_text(encoding="utf-8"))
        cold_total_ms = (time.perf_counter() - t0) * 1000.0

        # 2. Measure warm daemon pool (uncached batch_eval -> then cached batch_eval)
        srv = PolymakeDaemonServer(
            transport="unix" if os.name != "nt" else "tcp",
            socket_path=td_p / "bench.sock",
            workers=workers,
            backend=actual_backend,
            cache_db=td_p / "bench_cache.sqlite",
            runtime_dir=td_p / "run",
        )
        try:
            info = srv.start()
            client = PolymakeDaemonClient(
                transport=info["transport"],
                socket_path=info.get("socket_path"),
                port=info.get("port"),
                token=info.get("token"),
            )
            warm_res = client.batch_eval([str(sf) for sf, _ in warm_pairs], use_cache=True)
            hit_res = client.batch_eval([str(sf) for sf, _ in hit_pairs], use_cache=True)

            warm_outputs = [of.read_text(encoding="utf-8") for _, of in warm_pairs]
            hit_outputs = [of.read_text(encoding="utf-8") for _, of in hit_pairs]
            byte_identical_warm = warm_outputs == cold_outputs
            byte_identical_hit = hit_outputs == cold_outputs
        finally:
            srv.stop()

    warm_ms = float(warm_res["total_elapsed_ms"])
    hit_ms = float(hit_res["total_elapsed_ms"])
    return {
        "backend": actual_backend,
        "n_scripts": n_scripts,
        "workers": workers,
        "cold_total_ms": round(cold_total_ms, 2),
        "warm_miss_total_ms": round(warm_ms, 2),
        "warm_cache_hit_total_ms": round(hit_ms, 2),
        "speedup_warm_miss": round(cold_total_ms / max(warm_ms, 0.01), 2),
        "speedup_cache_hit": round(cold_total_ms / max(hit_ms, 0.01), 2),
        "byte_identical_warm": byte_identical_warm,
        "byte_identical_hit": byte_identical_hit,
    }


def _client_from_state(state: dict[str, Any]) -> PolymakeDaemonClient:
    return PolymakeDaemonClient(
        transport=state["transport"],
        socket_path=state.get("socket_path"),
        host=state.get("host", "127.0.0.1"),
        port=state.get("port"),
        token=state.get("token"),
    )


def _pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def manage_daemon(
    action: Literal["status", "start", "stop", "restart", "benchmark", "install_shim"],
    *,
    daemon: Literal["polymake"] = "polymake",
    workers: int = 2,
    transport: Literal["unix", "tcp"] = "unix",
    wsl_distro: str | None = None,
    backend: Literal["auto", "polymake", "perl_mock"] = "auto",
    runtime_dir: Path | None = None,
) -> dict[str, Any]:
    """Manage lifecycle of the persistent warm polymake daemon and its drop-in client shim."""
    if daemon != "polymake":
        raise ValueError(f"Unsupported daemon: {daemon!r}")

    rdir = runtime_dir or (resolve_data_dir() / "run")
    rdir.mkdir(parents=True, exist_ok=True)
    state_file = _daemon_state_path(rdir)

    if action == "install_shim":
        return install_polymake_daemon_shim(runtime_dir=rdir)

    if action == "benchmark":
        return benchmark_cold_vs_warm(workers=workers, backend=backend, runtime_dir=rdir)

    def _read_state() -> dict[str, Any] | None:
        if not state_file.is_file():
            return None
        try:
            return json.loads(state_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None

    def _stop_existing() -> dict[str, Any]:
        st = _read_state()
        if not st:
            return {"stopped": True, "was_running": False}
        pid = st.get("pid")
        was_running = _pid_alive(pid)
        if was_running and pid:
            try:
                os.kill(pid, signal.SIGTERM)
                deadline = time.monotonic() + 3.0
                while _pid_alive(pid) and time.monotonic() < deadline:
                    time.sleep(0.1)
            except OSError:
                pass
        if st.get("socket_path") and Path(st["socket_path"]).exists():
            try:
                Path(st["socket_path"]).unlink()
            except OSError:
                pass
        try:
            state_file.unlink()
        except OSError:
            pass
        return {"stopped": True, "was_running": was_running, "pid": pid}

    if action == "stop":
        return _stop_existing()

    if action == "status":
        st = _read_state()
        if not st or not _pid_alive(st.get("pid")):
            return {
                "daemon": "polymake",
                "running": False,
                "cache": TropicalFanCache(_pool_cache_path(rdir.parent / "tropical_cache.sqlite", "polymake")).stats(),
                "polymake_installed": _find_polymake_bin() is not None,
            }
        try:
            ping = _client_from_state(st).ping()
            return {"daemon": "polymake", "running": True, "pid": st.get("pid"), **st, "live": ping}
        except OSError as exc:
            return {"daemon": "polymake", "running": False, "stale_state": True, "error": str(exc)}

    if action in ("start", "restart") and backend != "perl_mock" and not _find_polymake_bin():
        raise FileNotFoundError("polymake not found; cannot start a production daemon")
    if action == "restart":
        _stop_existing()

    if action in ("start", "restart"):
        existing = _read_state()
        if existing and _pid_alive(existing.get("pid")):
            try:
                ping = _client_from_state(existing).ping()
                requested = "polymake" if backend == "auto" else backend
                if ping.get("backend") != requested or existing.get("cache_version") != _CACHE_VERSION:
                    raise RuntimeError("Incompatible polymake daemon; restart it before use")
                return {"daemon": "polymake", "running": True, "already_running": True, **existing, "live": ping}
            except OSError:
                _stop_existing()

        effective_transport = "tcp" if (os.name == "nt" or wsl_distro) else transport
        cmd = [
            sys.executable,
            str(Path(__file__).resolve()),
            "serve",
            "--transport",
            effective_transport,
            "--workers",
            str(max(1, int(workers))),
            "--backend",
            backend,
            "--runtime-dir",
            str(rdir),
            "--state-file",
            str(state_file),
        ]
        log_file = rdir / "polymake_daemon.log"
        lfh = log_file.open("ab")
        popen_kw: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": lfh,
            "stderr": lfh,
        }
        if os.name == "nt":
            popen_kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS  # type: ignore[attr-defined]
        else:
            popen_kw["start_new_session"] = True
        proc = subprocess.Popen(cmd, **popen_kw)
        lfh.close()

        # Wait up to 15s for warm workers to print READY and write state_file
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            st = _read_state()
            if st and st.get("pid") == proc.pid:
                try:
                    ping = _client_from_state(st).ping()
                    shim = install_polymake_daemon_shim(runtime_dir=rdir) if st["backend"] == "polymake" else None
                    return {"daemon": "polymake", "running": True, **st, "live": ping, "shim": shim}
                except OSError:
                    pass
            if proc.poll() is not None:
                err_tail = log_file.read_text(encoding="utf-8", errors="replace")[-500:]
                raise RuntimeError(f"polymake daemon exited early (rc={proc.returncode}): {err_tail}")
            time.sleep(0.15)
        raise TimeoutError("Timed out waiting for polymake daemon to become ready")

    raise ValueError(f"Unsupported daemon action: {action!r}")


def _cli_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FeynALL warm polymake daemon & drop-in client")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_srv = sub.add_parser("serve")
    p_srv.add_argument("--transport", choices=["unix", "tcp"], default="unix")
    p_srv.add_argument("--workers", type=int, default=2)
    p_srv.add_argument("--backend", choices=["auto", "polymake", "perl_mock"], default="auto")
    p_srv.add_argument("--runtime-dir", required=True)
    p_srv.add_argument("--state-file", required=True)

    p_cli = sub.add_parser("client")
    p_cli.add_argument("--state-file", required=True)
    p_cli.add_argument("polymake_args", nargs=argparse.REMAINDER)

    ns = parser.parse_args(argv)

    if ns.cmd == "serve":
        rdir = Path(ns.runtime_dir)
        srv = PolymakeDaemonServer(
            transport=ns.transport,
            workers=ns.workers,
            backend=ns.backend,
            cache_db=rdir.parent / "tropical_cache.sqlite",
            runtime_dir=rdir,
        )
        info = srv.start()
        info["pid"] = os.getpid()
        info["started_at"] = datetime.now(timezone.utc).isoformat()
        Path(ns.state_file).write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")

        stop_evt = threading.Event()

        def _handle_sig(_signum: int, _frame: Any) -> None:
            stop_evt.set()

        signal.signal(signal.SIGTERM, _handle_sig)
        signal.signal(signal.SIGINT, _handle_sig)
        try:
            while not stop_evt.is_set():
                stop_evt.wait(0.5)
        finally:
            srv.stop()
        return 0

    if ns.cmd == "client":
        raw_args = list(ns.polymake_args)
        if raw_args and raw_args[0] == "--":
            raw_args = raw_args[1:]
        # Expect `--script <path>` (standard SubTropica.wl invocation)
        script_arg: str | None = None
        for i, a in enumerate(raw_args):
            if a == "--script" and i + 1 < len(raw_args):
                script_arg = raw_args[i + 1]
                break
        if script_arg and Path(ns.state_file).is_file():
            try:
                st = json.loads(Path(ns.state_file).read_text(encoding="utf-8"))
                if st.get("backend") != "polymake" or st.get("cache_version") != _CACHE_VERSION:
                    raise RuntimeError("Refusing simulated or legacy polymake daemon")
                res = _client_from_state(st).eval_script(script_arg)
                if res.get("ok"):
                    return 0
            except Exception:
                pass
        # Transparent fallback to direct polymake binary if daemon isn't running or non-script args passed.
        # A failed cached script is retried directly; ordinary non-script invocations remain untouched.
        pm = _find_polymake_bin() or "polymake"
        return subprocess.run([pm, *raw_args], check=False).returncode

    return 2


if __name__ == "__main__":
    raise SystemExit(_cli_main())
