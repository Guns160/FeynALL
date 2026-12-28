"""FeynALL Phase 2 Acceleration Layer (100% MIT-licensed).

Provides:
- pak_canon: Exact Symanzik (U, F) builder, Lee scaleless-zero detection, Alexey Pak
  canonicalization, persistent MI SQLite cache, and read-only local SubTropica library index.
- polymake_daemon: Persistent warm polymake worker pool + disk tropical-fan cache + drop-in shims.
- parallel_orchestrator: Cross-diagram Pak deduplication, multi-MI parallel fan-out,
  speculative Stage 5a/5b overlap, and 1.0x-vs-Phase-2 wall-clock telemetry.
- upstream_forks: Clean license-isolated switcher between upstream and Guns160 fast forks.
"""

from __future__ import annotations

from feynall_mcp.accel.pak_canon import (
    MICacheStore,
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
    manage_daemon,
)
from feynall_mcp.accel.upstream_forks import (
    configure_accel,
    get_accel_status,
    install_fork,
    resolve_engine_paths,
    switch_fork,
)

__all__ = [
    "MICacheStore",
    "SubTropicaLibraryIndex",
    "canonicalize_family_integrals",
    "compute_symanzik_uf",
    "detect_scaleless_lee",
    "pak_canonicalize_uf",
    "TelemetryStore",
    "plan_master_integral_execution",
    "run_parallel_fanout",
    "PolymakeDaemonClient",
    "PolymakeDaemonServer",
    "TropicalFanCache",
    "manage_daemon",
    "configure_accel",
    "get_accel_status",
    "install_fork",
    "resolve_engine_paths",
    "switch_fork",
]
