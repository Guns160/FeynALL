#!/usr/bin/env bash
# ==============================================================================
# FeynALL Smart Incremental Dependency Installer (macOS / Linux / WSL2)
#
# Zero Docker required! Detects everything already installed on the machine
# and ONLY installs missing components. Individual component failures are
# collected and summarized at the end instead of aborting independent steps.
#
# Usage:
#   ./scripts/setup_deps.sh --dry-run                 # Inspect what is found vs missing
#   ./scripts/setup_deps.sh                           # Interactive incremental install (profile=full)
#   ./scripts/setup_deps.sh --profile minimal --yes   # Only uv + MCP server venv (~95 MB)
#   ./scripts/setup_deps.sh --profile analytic --yes  # Add polymake + Guns160/SubTropica + HyperFLINT
#   ./scripts/setup_deps.sh --profile full --yes      # Full 10x+ stack (+ Guns160/AMFlow desolver)
#   ./scripts/setup_deps.sh --with-wl                 # Also check/install Mathematica packages via wolframscript
#   ./scripts/setup_deps.sh --with-pysecdec           # Optional: pySecDec venv for the AMFlow-only cross-check
#   ./scripts/setup_deps.sh --with-nowolfram          # Optional: MIT amflow-cpp (amflow_cli) for Wolfram-free Stage 5
#   ./scripts/setup_deps.sh --build-polymake          # Force patched macOS source build of polymake 4.15
#   ./scripts/setup_deps.sh --profile minimal --with-extras   # uv + MCP venv + FORM/Fermat/GiNaC/LoopTools
#   ./scripts/setup_deps.sh --profile full --no-extras        # Full stack WITHOUT the optional extras
#
# Extras (on by default for --profile full, opt-in elsewhere; install-time only, never loaded by default):
#   FORM 5.x (form/tform), Fermat (fer64), GiNaC (ginsh), LoopTools (lt + MathLink when Wolfram is found).
#   Package-X: PaXEvaluate uses the OneLoop.m library bundled with FeynHelpers 2; the full Package-X (X/)
#   is installed by install_wl_packages.wl when --with-wl is given.
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
MCP_DIR="${REPO_ROOT}/plugins/feynall/mcp_server"
ENGINES_DIR="${FEYNALL_ENGINES_DIR:-${FEYNALL_ENGINES_ROOT:-${HOME}/.feynall/engines}}"
SRC_BASE="${FEYNALL_SRC_DIR:-${HOME}/.feynall/src}"

PROFILE="full"          # minimal | analytic | full
DRY_RUN=0
ASSUME_YES=0
WITH_WL=0
WITH_PYSECDEC=0
WITH_NOWOLFRAM=0
PYSECDEC_VENV="${FEYNALL_DATA_DIR:-${HOME}/.feynall}/venvs/pysecdec"
AMFLOW_CPP_REPO="${FEYNALL_AMFLOW_CPP_REPO:-https://github.com/chang18/amflow-cpp.git}"
AMFLOW_CPP_DIR="${ENGINES_DIR}/amflow-cpp"
BLADE_CLI_DIR="${ENGINES_DIR}/blade-cli"
KEEP_BUILD=0
BUILD_POLYMAKE=0
REBUILD_HYPERFLINT=0
CHANNEL="feynall-fast"  # feynall-fast | upstream

SUBTROPICA_REPO_FAST="https://github.com/Guns160/SubTropica.git"
SUBTROPICA_BRANCH_FAST="feynall"
SUBTROPICA_REPO_UPSTREAM="https://github.com/SubTropica/SubTropica.git"

AMFLOW_REPO_FAST="https://github.com/Guns160/AMFlow.git"
AMFLOW_BRANCH_FAST="feynall"
AMFLOW_REPO_UPSTREAM="https://gitlab.com/multiloop-pku/amflow.git"

MPSOLVE_REPO="https://github.com/robol/MPSolve.git"
MPSOLVE_TAG="3.2.1"

# Optional extras (FORM / Fermat / GiNaC / LoopTools / Package-X). -1 = auto (on for profile=full).
WITH_EXTRAS=-1
OPT_DIR="${FEYNALL_OPT_DIR:-${HOME}/.feynall/opt}"
FEYNALL_BIN="${HOME}/.feynall/bin"
FORM_VERSION="${FEYNALL_FORM_VERSION:-5.0.2}"
FORM_RELEASE_BASE="https://github.com/form-dev/form/releases/download"
FERMAT_BASE="https://home.bway.net/lewis/fermat64"
LOOPTOOLS_VERSION="${FEYNALL_LOOPTOOLS_VERSION:-2.16}"
LOOPTOOLS_BASE="https://feynarts.de/looptools"

usage() {
  cat <<'EOF'
FeynALL Incremental Dependency Installer (macOS / Linux / WSL2 — Zero Docker)

Options:
  --profile <minimal|analytic|full>
        minimal  : uv + feynall-mcp Python environment only (~95 MB)
        analytic : minimal + polymake + SubTropica (HyperFLINT CLI & LibraryLink)
        full     : analytic + AMFlow 2.0 C++ desolver deps & binary (default)
  --channel <feynall-fast|upstream>
        Which SubTropica/AMFlow source to install if missing (default: feynall-fast)
  --with-wl         Also invoke scripts/install_wl_packages.wl if wolframscript is found
  --with-pysecdec   Optional: create ~/.feynall/venvs/pysecdec with pySecDec (GPL-3.0, external) for the
                    auxiliary cross-check of AMFlow-only masters. Not part of any profile.
  --with-nowolfram  Optional: clone and build MIT amflow-cpp (chang18/amflow-cpp, -DAMFLOW_BUILD_DRIVER=ON)
                    into ~/.feynall/engines/amflow-cpp/bin/amflow_cli for Wolfram-free Stage 5 evaluation
                    (requires Kira + Fermat at runtime). Strictly opt-in; not part of any default profile.
  --with-extras     Also install the optional extras: FORM 5.x, Fermat (fer64), GiNaC (ginsh) and
                    LoopTools (CLI + MathLink when Wolfram is found) into ~/.feynall/{opt,bin}.
                    Default: on for --profile full, off for minimal/analytic. Package-X comes with
                    FeynHelpers 2 (OneLoop.m); --with-wl additionally installs the full Package-X.
  --no-extras       Skip the optional extras even for --profile full.
  --build-polymake  On macOS, build polymake 4.15 from patched source via build_polymake_macos.sh
  --rebuild-hyperflint
                    Rebuild HyperFLINT for the selected SubTropica version (analytic/full)
  --dry-run         Detect installed vs missing components without modifying the system
  --yes, -y         Skip confirmation prompts
  --keep-build      Keep CMake/make intermediate build objects after compiling binaries
  --help, -h        Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile)
      PROFILE="${2:-}"
      shift 2
      ;;
    --channel)
      CHANNEL="${2:-}"
      shift 2
      ;;
    --with-wl)
      WITH_WL=1
      shift
      ;;
    --with-pysecdec)
      WITH_PYSECDEC=1
      shift
      ;;
    --with-nowolfram)
      WITH_NOWOLFRAM=1
      shift
      ;;
    --build-polymake)
      BUILD_POLYMAKE=1
      shift
      ;;
    --rebuild-hyperflint)
      REBUILD_HYPERFLINT=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --yes|-y)
      ASSUME_YES=1
      shift
      ;;
    --keep-build)
      KEEP_BUILD=1
      shift
      ;;
    --with-extras)
      WITH_EXTRAS=1
      shift
      ;;
    --no-extras)
      WITH_EXTRAS=0
      shift
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

case "${PROFILE}" in
  minimal|analytic|full) ;;
  *)
    echo "Invalid --profile '${PROFILE}' (expected minimal|analytic|full)" >&2
    exit 2
    ;;
esac

if [[ "${PROFILE}" == "minimal" && "${REBUILD_HYPERFLINT}" -eq 1 ]]; then
  echo "--rebuild-hyperflint requires --profile analytic or full" >&2
  exit 2
fi

# Optional extras (FORM / Fermat / GiNaC ginsh / LoopTools [+ Package-X via WL]):
# on by default for the full profile, opt-in elsewhere. Install-time only --
# nothing is loaded by FeynALL at runtime unless explicitly requested.
if [[ "${WITH_EXTRAS}" -eq -1 ]]; then
  if [[ "${PROFILE}" == "full" ]]; then WITH_EXTRAS=1; else WITH_EXTRAS=0; fi
fi

case "${CHANNEL}" in
  feynall-fast|upstream) ;;
  *)
    echo "Invalid --channel '${CHANNEL}' (expected feynall-fast|upstream)" >&2
    exit 2
    ;;
esac

# ------------------------------------------------------------------------------
# 1. OS / Arch / Package-Manager Detection
# ------------------------------------------------------------------------------
OS_RAW="$(uname -s)"
ARCH_RAW="$(uname -m)"
DARWIN_MAJOR=0
IS_WSL=0
if [[ "${OS_RAW}" == "Darwin" ]]; then
  DARWIN_MAJOR="$(uname -r | cut -d. -f1)"
elif [[ "${OS_RAW}" == "Linux" ]] && grep -qiE "(microsoft|wsl)" /proc/version 2>/dev/null; then
  IS_WSL=1
fi

# Ensure Homebrew & user-local paths on macOS/Linux GUI shells
if [[ "${OS_RAW}" == "Darwin" ]]; then
  for p in /opt/homebrew/bin /opt/homebrew/sbin /usr/local/bin; do
    [[ -d "${p}" ]] && [[ ":${PATH}:" != *":${p}:"* ]] && export PATH="${p}:${PATH}"
  done
fi
for p in "${HOME}/.feynall/bin" "${HOME}/.local/bin" "${HOME}/.cargo/bin"; do
  [[ -d "${p}" ]] && [[ ":${PATH}:" != *":${p}:"* ]] && export PATH="${p}:${PATH}"
done

PKG_MGR="none"
BREW_PREFIX=""
if [[ "${OS_RAW}" == "Darwin" ]] && command -v brew >/dev/null 2>&1; then
  PKG_MGR="brew"
  BREW_PREFIX="$(brew --prefix 2>/dev/null || true)"
  if [[ -z "${BREW_PREFIX}" ]]; then
    [[ "${ARCH_RAW}" == "arm64" ]] && BREW_PREFIX="/opt/homebrew" || BREW_PREFIX="/usr/local"
  fi
elif command -v apt-get >/dev/null 2>&1; then
  PKG_MGR="apt"
elif command -v dnf >/dev/null 2>&1; then
  PKG_MGR="dnf"
elif command -v pacman >/dev/null 2>&1; then
  PKG_MGR="pacman"
fi

NCPU=2
if command -v nproc >/dev/null 2>&1; then
  NCPU="$(nproc)"
elif [[ "${OS_RAW}" == "Darwin" ]]; then
  NCPU="$(sysctl -n hw.ncpu 2>/dev/null || echo 2)"
fi

# ------------------------------------------------------------------------------
# 2. Smart Probe & Fault-Tolerant Reporting Helpers
# ------------------------------------------------------------------------------
SUCCEEDED_STEPS=()
SKIPPED_STEPS=()
FAILED_STEPS=()

record_ok()   { SUCCEEDED_STEPS+=("$1"); }
record_skip() { SKIPPED_STEPS+=("$1"); }
record_fail() { FAILED_STEPS+=("$1"); echo "ERROR: $1" >&2; }

has_cmd() { command -v "$1" >/dev/null 2>&1; }

brew_safe_install() {
  local pkg="$1" policy="${2:-required}"
  if brew list --formula "${pkg}" >/dev/null 2>&1; then
    return 0
  fi
  if ! HOMEBREW_NO_AUTO_UPDATE=1 brew info --formula "${pkg}" >/dev/null 2>&1; then
    record_skip "Homebrew formula '${pkg}' is unavailable in configured taps"
    return 1
  fi
  echo "==> Installing Homebrew package: ${pkg} (with cleanup/auto-update disabled)..."
  if HOMEBREW_NO_INSTALL_CLEANUP=1 HOMEBREW_NO_AUTO_UPDATE=1 brew install "${pkg}"; then
    record_ok "brew:${pkg}"
    return 0
  else
    if [[ "${policy}" == optional ]]; then
      record_skip "brew install ${pkg} failed (optional)"
    else
      record_fail "brew install ${pkg} failed (check Xcode CLT / macOS compatibility)"
    fi
    return 1
  fi
}

find_wolframscript() {
  if [[ -n "${FEYNALL_WOLFRAMSCRIPT:-}" && -x "${FEYNALL_WOLFRAMSCRIPT}" ]]; then
    echo "${FEYNALL_WOLFRAMSCRIPT}"
    return 0
  fi
  if has_cmd wolframscript; then
    command -v wolframscript
    return 0
  fi
  if [[ "${OS_RAW}" == "Darwin" ]]; then
    for cand in \
      "/Applications/Wolfram.app/Contents/MacOS/wolframscript" \
      "/Applications/Mathematica.app/Contents/MacOS/wolframscript" \
      "${HOME}/Applications/Wolfram.app/Contents/MacOS/wolframscript" \
      "${HOME}/Applications/Mathematica.app/Contents/MacOS/wolframscript"; do
      if [[ -x "${cand}" ]]; then
        echo "${cand}"
        return 0
      fi
    done
  fi
  for cand in \
    /usr/local/bin/wolframscript \
    /usr/local/Wolfram/Wolfram/*/Executables/wolframscript \
    /usr/local/Wolfram/Mathematica/*/Executables/wolframscript \
    /usr/local/Wolfram/WolframEngine/*/Executables/wolframscript; do
    if [[ -x "${cand}" ]]; then
      echo "${cand}"
      return 0
    fi
  done
  return 1
}

find_wolfram_include_dir() {
  if [[ -n "${WOLFRAM_LIBRARY_INCLUDE_DIR:-}" && -f "${WOLFRAM_LIBRARY_INCLUDE_DIR}/WolframLibrary.h" ]]; then
    echo "${WOLFRAM_LIBRARY_INCLUDE_DIR}"
    return 0
  fi
  local cand
  for cand in \
    "/Applications/Wolfram.app/Contents/SystemFiles/IncludeFiles/C" \
    "/Applications/Mathematica.app/Contents/SystemFiles/IncludeFiles/C" \
    "${HOME}/Applications/Wolfram.app/Contents/SystemFiles/IncludeFiles/C" \
    "${HOME}/Applications/Mathematica.app/Contents/SystemFiles/IncludeFiles/C" \
    /usr/local/Wolfram/Wolfram/*/SystemFiles/IncludeFiles/C \
    /usr/local/Wolfram/Mathematica/*/SystemFiles/IncludeFiles/C \
    /usr/local/Wolfram/WolframEngine/*/SystemFiles/IncludeFiles/C \
    /opt/Wolfram/WolframEngine/*/SystemFiles/IncludeFiles/C; do
    if [[ -f "${cand}/WolframLibrary.h" ]]; then
      echo "${cand}"
      return 0
    fi
  done
  return 1
}

has_header() {
  local hdr="$1"
  for dir in /usr/include /usr/local/include /opt/homebrew/include "/usr/include/${ARCH_RAW}-linux-gnu"; do
    [[ -f "${dir}/${hdr}" ]] && return 0
  done
  if [[ -n "${BREW_PREFIX}" ]]; then
    [[ -f "${BREW_PREFIX}/include/${hdr}" ]] && return 0
    # Check keg-only formulae such as libomp
    local opt_dir
    for opt_dir in "${BREW_PREFIX}"/opt/*/include; do
      [[ -f "${opt_dir}/${hdr}" ]] && return 0
    done
  fi
  return 1
}

has_brew_libomp() {
  local lp
  lp="$(brew --prefix libomp 2>/dev/null || true)"
  [[ -n "${lp}" && -f "${lp}/include/omp.h" && -f "${lp}/lib/libomp.dylib" ]] && return 0
  [[ -f "${BREW_PREFIX}/opt/libomp/include/omp.h" && -f "${BREW_PREFIX}/opt/libomp/lib/libomp.dylib" ]] && return 0
  return 1
}

has_mimalloc() {
  if [[ "${PKG_MGR}" == "brew" ]]; then
    brew list --formula mimalloc >/dev/null 2>&1 && return 0
    [[ -f "${BREW_PREFIX}/include/mimalloc.h" ]] && return 0
    return 1
  fi
  has_header mimalloc.h && return 0
  local mdir
  for mdir in /usr/include/mimalloc* /usr/local/include/mimalloc*; do
    [[ -f "${mdir}/mimalloc.h" ]] && return 0
  done
  return 1
}

has_macos_polymake_compiler() {
  local p v
  p="$(brew --prefix llvm@19 2>/dev/null || true)"
  [[ -n "${p}" && -x "${p}/bin/clang++" ]] && return 0
  for v in 17 16 15 14 13 12; do
    [[ -x "${BREW_PREFIX}/bin/g++-${v}" ]] && return 0
  done
  return 1
}

find_subtropica_dir() {
  for d in \
    "${ENGINES_DIR}/subtropica/${CHANNEL}" \
    "${REPO_ROOT}/../SubTropica" \
    "${HOME}/SubTropica"; do
    if [[ -f "${d}/SubTropica.wl" ]]; then
      echo "${d}"
      return 0
    fi
  done
  return 1
}

find_hyperflint_bin() {
  local st_dir="$1"
  for b in \
    "${st_dir}/HyperFLINT/build-release/hyperflint" \
    "${st_dir}/HyperFLINT/bin/hyperflint" \
    "${st_dir}/HyperFLINT/build/hyperflint" \
    "${HOME}/.feynall/bin/hyperflint"; do
    if [[ -x "${b}" ]]; then
      echo "${b}"
      return 0
    fi
  done
  return 1
}

subtropica_version() {
  sed -nE 's/^\$SubTropicaVersion[[:space:]]*=[[:space:]]*"([0-9]+\.[0-9]+\.[0-9]+)".*/\1/p' "$1/SubTropica.wl"
}

find_amflow_dir() {
  for d in \
    "${ENGINES_DIR}/amflow/${CHANNEL}" \
    "${REPO_ROOT}/../AMFlow" \
    "${HOME}/AMFlow"; do
    if [[ -f "${d}/AMFlow.m" ]]; then
      echo "${d}"
      return 0
    fi
  done
  return 1
}

find_desolver_bin() {
  local amf_dir="$1"
  for b in \
    "${amf_dir}/diffeq_solver/desolver" \
    "${HOME}/.feynall/bin/desolver"; do
    if [[ -x "${b}" ]]; then
      echo "${b}"
      return 0
    fi
  done
  return 1
}

find_amflow_cpp_cli() {
  if [[ -n "${FEYNALL_AMFLOW_CLI:-}" && -x "${FEYNALL_AMFLOW_CLI}" ]]; then
    echo "${FEYNALL_AMFLOW_CLI}"
    return 0
  fi
  local b
  for b in \
    "${AMFLOW_CPP_DIR}/bin/amflow_cli" \
    "${FEYNALL_BIN}/amflow_cli" \
    "${HOME}/.local/bin/amflow_cli"; do
    if [[ -x "${b}" ]]; then
      echo "${b}"
      return 0
    fi
  done
  if has_cmd amflow_cli; then
    command -v amflow_cli
    return 0
  fi
  return 1
}

find_blade_cli_bin() {
  if [[ -n "${FEYNALL_BLADE_CLI:-}" && -x "${FEYNALL_BLADE_CLI}" ]]; then
    echo "${FEYNALL_BLADE_CLI}"
    return 0
  fi
  local b platform_dir=""
  local -a bins=("${BLADE_CLI_DIR}/bin" "${ENGINES_DIR}/blade/bin")
  if [[ -n "${FEYNALL_BLADE_DIR:-}" ]]; then
    bins+=("${FEYNALL_BLADE_DIR}/bin")
  fi
  if [[ "${OS_RAW}" == "Darwin" && "${ARCH_RAW}" == "arm64" ]]; then
    platform_dir="apple-silicon"
  elif [[ "${OS_RAW}" == "Linux" ]]; then
    platform_dir="linux"
  fi
  if [[ -n "${platform_dir}" ]]; then
    bins+=("${ENGINES_DIR}/blade/${platform_dir}/blade/bin" "${ENGINES_DIR}/blade/${platform_dir}/bin")
  fi
  for b in "${bins[@]}" "${FEYNALL_BIN}" "${HOME}/.local/bin"; do
    b="${b}/fflowcli"
    if [[ -x "${b}" ]]; then
      echo "${b}"
      return 0
    fi
  done
  if has_cmd fflowcli; then
    command -v fflowcli
    return 0
  fi
  return 1
}

# --- Optional extras helpers (FORM / Fermat / ginsh / LoopTools) -------------
find_form_bin() {
  if has_cmd form; then command -v form; return 0; fi
  [[ -x "${FEYNALL_BIN}/form" ]] && { echo "${FEYNALL_BIN}/form"; return 0; }
  return 1
}

run_extra_probe() {
  if has_cmd timeout; then
    timeout -k 1 5 "$@"
  elif has_cmd perl; then
    # macOS has no GNU timeout.
    perl -e 'alarm 5; exec @ARGV or die $!' "$@"
  else
    return 1
  fi
}

form_major_version() {
  run_extra_probe "$1" -v </dev/null 2>&1 |
    sed -nE '1s/^.*FORM[[:space:]]+([0-9]{1,3})\.[0-9]+.*/\1/p'
}

working_ginsh() {
  has_cmd ginsh && printf '1+1;\nquit;\n' | run_extra_probe ginsh 2>/dev/null |
    grep -E '^[[:space:]]*2[[:space:]]*$' >/dev/null
}

find_fermat_bin() {
  if [[ -n "${FERMATPATH:-}" && -x "${FERMATPATH}" ]]; then echo "${FERMATPATH}"; return 0; fi
  if has_cmd fer64; then command -v fer64; return 0; fi
  [[ -x "${FEYNALL_BIN}/fer64" ]] && { echo "${FEYNALL_BIN}/fer64"; return 0; }
  return 1
}

# Other programs (including localtunnel) also install an "lt" command.
# At unit masses and momentum the finite part of bb0 is 2 - pi/sqrt(3).
is_looptools_lt() {
  local exe="$1"
  [[ -f "${exe}" && -x "${exe}" ]] || return 1
  run_extra_probe "${exe}" 1 1 1 </dev/null 2>/dev/null |
    LC_ALL=C awk 'tolower($0) ~ /^[[:space:]]*bb0[[:space:]]*=/ {
      sub(/^[^=]*=[[:space:]]*[(]?[[:space:]]*/, "")
      error = ($0 + 0) - 0.1862006358
      if (error > -1e-5 && error < 1e-5) found = 1
    } END { exit !found }'
}

find_looptools_lt() {
  local b prev=""
  for b in "${FEYNALL_BIN}/lt" "${OPT_DIR}/looptools/bin/lt" "$(command -v lt || true)"; do
    [[ -n "${b}" && ! "${b}" -ef "${prev}" ]] || continue
    if is_looptools_lt "${b}"; then echo "${b}"; return 0; fi
    [[ -f "${b}" ]] && prev="${b}"
  done
  return 1
}

form_platform_suffix() {
  case "${OS_RAW}-${ARCH_RAW}" in
    Linux-x86_64)            echo "x86_64-linux" ;;
    Linux-aarch64|Linux-arm64) echo "arm64-linux" ;;
    Darwin-arm64)            echo "arm64-osx" ;;
    Darwin-x86_64)           echo "x86_64-osx" ;;
    *) return 1 ;;
  esac
}

fermat_archive_for_platform() {
  # Official Fermat 64-bit builds by R. H. Lewis (no Linux/arm64 build exists).
  case "${OS_RAW}-${ARCH_RAW}" in
    Linux-x86_64)  echo "Ferl7.tar.gz" ;;
    Darwin-arm64)  echo "Ferm7a.tar.gz" ;;
    Darwin-x86_64) echo "Ferm7i.tar.gz" ;;
    *) return 1 ;;
  esac
}

# ------------------------------------------------------------------------------
# 3. Inventory Check — Determine Exact Delta (What is Found vs Missing)
# ------------------------------------------------------------------------------
NEED_UV=0
NEED_MCP_SYNC=0
NEED_POLYMAKE=0
NEED_CMAKE=0
NEED_CXX=0
NEED_PKGCONF=0
NEED_LIBOMP=0
NEED_MIMALLOC=0
NEED_FLINT=0
NEED_GMP=0
NEED_MPFR=0
NEED_MPC=0
NEED_BOOST=0
NEED_YAMLCPP=0
NEED_MPSOLVE=0
NEED_SUBTROPICA_CLONE=0
NEED_HYPERFLINT_BUILD=0
NEED_AMFLOW_CLONE=0
NEED_DESOLVER_BUILD=0
NEED_FORM=0
NEED_FERMAT=0
NEED_GINSH=0
NEED_LOOPTOOLS=0
NEED_GFORTRAN=0
NEED_LT_BUILD_TOOLS=0
NEED_LT_MATHLINK=0

EST_MB=0

echo "========================================================================"
echo " FeynALL Smart Incremental Dependency Check (Zero Docker)"
echo " OS=${OS_RAW} Arch=${ARCH_RAW} WSL=${IS_WSL} PkgMgr=${PKG_MGR} Profile=${PROFILE} Channel=${CHANNEL}"
echo "========================================================================"

# Core: uv
if has_cmd uv; then
  printf "  [FOUND  ] uv               (%s)\n" "$(command -v uv)"
else
  printf "  [MISSING] uv               (~30 MB) -> will install\n"
  NEED_UV=1
  EST_MB=$((EST_MB + 30))
fi

# Core: MCP server venv
if [[ -d "${MCP_DIR}/.venv" ]] && [[ -x "${MCP_DIR}/.venv/bin/feynall-mcp" ]]; then
  printf "  [FOUND  ] feynall-mcp venv (%s/.venv)\n" "${MCP_DIR}"
else
  printf "  [MISSING] feynall-mcp venv (~60 MB) -> will sync via uv\n"
  NEED_MCP_SYNC=1
  EST_MB=$((EST_MB + 60))
fi

# Informational: Mathematica / Wolfram Engine
WOLFRAM_BIN="$(find_wolframscript || true)"
WOLFRAM_INC="$(find_wolfram_include_dir || true)"
if [[ -n "${WOLFRAM_BIN}" ]]; then
  printf "  [FOUND  ] wolframscript    (%s)\n" "${WOLFRAM_BIN}"
else
  printf "  [INFO   ] wolframscript    not found locally (OK if using remote SSH/Slurm or Wolfram Cloud MCP)\n"
fi

# Analytic tier: polymake + SubTropica + HyperFLINT
ST_DIR=""
if [[ "${PROFILE}" == "analytic" || "${PROFILE}" == "full" ]]; then
  if has_cmd polymake; then
    printf "  [FOUND  ] polymake         (%s)\n" "$(command -v polymake)"
  else
    if [[ "${OS_RAW}" == "Darwin" ]]; then
      if [[ "${DARWIN_MAJOR}" -ge 25 ]]; then
        printf "  [MISSING] polymake         (macOS 26+/27: not in Homebrew; patched source build via build_polymake_macos.sh)\n"
      else
        printf "  [MISSING] polymake         (~350 MB) -> tap or patched source build\n"
      fi
    else
      printf "  [MISSING] polymake         (~350 MB) -> will install via %s\n" "${PKG_MGR}"
    fi
    NEED_POLYMAKE=1
    EST_MB=$((EST_MB + 350))
  fi

  if has_cmd g++ || has_cmd clang++; then
    printf "  [FOUND  ] C++17 compiler   (%s)\n" "$(command -v g++ || command -v clang++)"
  else
    printf "  [MISSING] C++17 compiler   (~150 MB) -> will install\n"
    NEED_CXX=1
    EST_MB=$((EST_MB + 150))
  fi

  if has_cmd cmake; then
    printf "  [FOUND  ] cmake            (%s)\n" "$(command -v cmake)"
  else
    printf "  [MISSING] cmake            (~45 MB) -> will install\n"
    NEED_CMAKE=1
    EST_MB=$((EST_MB + 45))
  fi

  if ! has_cmd pkg-config && ! has_cmd pkgconf; then
    printf "  [MISSING] pkg-config       (~2 MB) -> will install\n"
    NEED_PKGCONF=1
    EST_MB=$((EST_MB + 2))
  fi

  if [[ "${OS_RAW}" == "Darwin" ]]; then
    if has_brew_libomp; then
      printf "  [FOUND  ] libomp           (%s)\n" "$(brew --prefix libomp 2>/dev/null || echo "${BREW_PREFIX}/opt/libomp")"
    else
      printf "  [MISSING] libomp           (~5 MB) -> will install via brew (OpenMP for Apple Clang)\n"
      NEED_LIBOMP=1
      EST_MB=$((EST_MB + 5))
    fi
  fi

  if has_mimalloc; then
    printf "  [FOUND  ] mimalloc\n"
  else
    printf "  [MISSING] mimalloc         (~3 MB) -> will install (recommended allocator for HyperFLINT/AMFlow)\n"
    NEED_MIMALLOC=1
    EST_MB=$((EST_MB + 3))
  fi

  if has_header gmp.h; then
    printf "  [FOUND  ] gmp headers\n"
  else
    printf "  [MISSING] gmp-dev          (~5 MB) -> will install\n"
    NEED_GMP=1
    EST_MB=$((EST_MB + 5))
  fi

  if has_header mpfr.h; then
    printf "  [FOUND  ] mpfr headers\n"
  else
    printf "  [MISSING] mpfr-dev         (~5 MB) -> will install\n"
    NEED_MPFR=1
    EST_MB=$((EST_MB + 5))
  fi

  if has_header flint/flint.h; then
    printf "  [FOUND  ] flint headers\n"
  else
    printf "  [MISSING] flint-dev        (~25 MB) -> will install\n"
    NEED_FLINT=1
    EST_MB=$((EST_MB + 25))
  fi

  ST_DIR="$(find_subtropica_dir || true)"
  if [[ -n "${ST_DIR}" ]]; then
    printf "  [FOUND  ] SubTropica repo  (%s)\n" "${ST_DIR}"
    HF_BIN="$(find_hyperflint_bin "${ST_DIR}" || true)"
    HF_EXPECTED="$(subtropica_version "${ST_DIR}")"
    HF_CACHE="${ST_DIR}/HyperFLINT/build-release/CMakeCache.txt"
    HF_CACHED=""
    if [[ -f "${HF_CACHE}" ]]; then
      HF_CACHED="$(sed -n 's/^HF_VERSION:STRING=//p' "${HF_CACHE}")"
    fi
    if [[ "${REBUILD_HYPERFLINT}" -eq 1 || ( -n "${HF_EXPECTED}" && -n "${HF_CACHED}" && "${HF_CACHED}" != "${HF_EXPECTED}" ) ]]; then
      printf "  [REBUILD] HyperFLINT for SubTropica %s (cached version %s)\n" "${HF_EXPECTED:-unknown}" "${HF_CACHED:-unknown}"
      NEED_HYPERFLINT_BUILD=1
    elif [[ -n "${HF_BIN}" ]]; then
      printf "  [FOUND  ] HyperFLINT bin   (%s)\n" "${HF_BIN}"
    else
      printf "  [MISSING] HyperFLINT bin   (~10 MB final) -> will compile hyperflint-cli%s\n" \
        "$([[ -n "${WOLFRAM_INC}" ]] && echo " + hyperflint_librarylink" || echo "")"
      NEED_HYPERFLINT_BUILD=1
      EST_MB=$((EST_MB + 10))
    fi
  else
    ST_DIR="${ENGINES_DIR}/subtropica/${CHANNEL}"
    printf "  [MISSING] SubTropica repo  (~90 MB) -> will clone %s into %s\n" "${CHANNEL}" "${ST_DIR}"
    NEED_SUBTROPICA_CLONE=1
    NEED_HYPERFLINT_BUILD=1
    EST_MB=$((EST_MB + 100))
  fi
fi

# Full tier: AMFlow 2.0 + C++ diffeq_solver (desolver)
AMF_DIR=""
if [[ "${PROFILE}" == "full" ]]; then
  if has_header mpc.h; then
    printf "  [FOUND  ] mpc headers\n"
  else
    printf "  [MISSING] mpc-dev          (~3 MB) -> will install\n"
    NEED_MPC=1
    EST_MB=$((EST_MB + 3))
  fi

  if has_header boost/multiprecision/mpc.hpp; then
    printf "  [FOUND  ] boost headers\n"
  else
    printf "  [MISSING] boost-dev        (~160 MB) -> will install\n"
    NEED_BOOST=1
    EST_MB=$((EST_MB + 160))
  fi

  if has_header yaml-cpp/yaml.h; then
    printf "  [FOUND  ] yaml-cpp headers\n"
  else
    printf "  [MISSING] yaml-cpp-dev     (~5 MB) -> will install\n"
    NEED_YAMLCPP=1
    EST_MB=$((EST_MB + 5))
  fi

  if has_cmd mpsolve; then
    printf "  [FOUND  ] mpsolve          (%s)\n" "$(command -v mpsolve)"
  else
    if [[ "${OS_RAW}" == "Darwin" ]]; then
      printf "  [MISSING] mpsolve          (~5 MB) -> will build from source (robol/MPSolve %s -> ~/.local/bin/mpsolve)\n" "${MPSOLVE_TAG}"
    else
      printf "  [MISSING] mpsolve          (~5 MB) -> will install\n"
    fi
    NEED_MPSOLVE=1
    EST_MB=$((EST_MB + 5))
  fi

  AMF_DIR="$(find_amflow_dir || true)"
  if [[ -n "${AMF_DIR}" ]]; then
    printf "  [FOUND  ] AMFlow repo      (%s)\n" "${AMF_DIR}"
    DS_BIN="$(find_desolver_bin "${AMF_DIR}" || true)"
    if [[ -n "${DS_BIN}" ]]; then
      printf "  [FOUND  ] AMFlow desolver  (%s)\n" "${DS_BIN}"
    else
      printf "  [MISSING] AMFlow desolver  (~2 MB final) -> will compile OpenMP C++ solver\n"
      NEED_DESOLVER_BUILD=1
      EST_MB=$((EST_MB + 2))
    fi
  else
    AMF_DIR="${ENGINES_DIR}/amflow/${CHANNEL}"
    printf "  [MISSING] AMFlow repo      (~15 MB) -> will clone %s into %s\n" "${CHANNEL}" "${AMF_DIR}"
    NEED_AMFLOW_CLONE=1
    NEED_DESOLVER_BUILD=1
    EST_MB=$((EST_MB + 17))
  fi

  # Optional IBP status (informational)
  if has_cmd kira; then
    printf "  [FOUND  ] kira             (%s)\n" "$(command -v kira)"
  else
    printf "  [INFO   ] kira             not in PATH (optional — install Kira 3 / FIRE7 / Blade if running local IBP)\n"
  fi
fi

# Optional extras: FORM 5 / Fermat / GiNaC ginsh / LoopTools (+ Package-X note)
if [[ "${WITH_EXTRAS}" -eq 1 ]]; then
  echo "  --- optional extras (--with-extras; install-time only, never auto-loaded) ---"
  FORM_BIN="$(find_form_bin || true)"
  if [[ -n "${FORM_BIN}" ]]; then
    if ! FORM_MAJOR="$(form_major_version "${FORM_BIN}")" || [[ -z "${FORM_MAJOR}" || "${FORM_MAJOR}" -lt 5 ]]; then
      printf "  [MISSING] FORM >= 5        (found FORM %s at %s; HyperFORM needs 5.x) -> will add FORM %s to %s\n" \
        "${FORM_MAJOR:-unverified}" "${FORM_BIN}" "${FORM_VERSION}" "${FEYNALL_BIN}"
      NEED_FORM=1
      EST_MB=$((EST_MB + 10))
    else
      printf "  [FOUND  ] FORM             (%s)\n" "${FORM_BIN}"
    fi
  elif form_platform_suffix >/dev/null; then
    printf "  [MISSING] FORM %s       (~10 MB) -> official static binary -> %s\n" "${FORM_VERSION}" "${FEYNALL_BIN}"
    NEED_FORM=1
    EST_MB=$((EST_MB + 10))
  else
    printf "  [INFO   ] FORM             no official binary for %s/%s (build from github.com/form-dev/form)\n" "${OS_RAW}" "${ARCH_RAW}"
  fi

  FER_BIN="$(find_fermat_bin || true)"
  if [[ -n "${FER_BIN}" ]]; then
    printf "  [FOUND  ] Fermat (fer64)   (%s)\n" "${FER_BIN}"
  elif fermat_archive_for_platform >/dev/null; then
    printf "  [MISSING] Fermat (fer64)   (~15 MB) -> official binary (R. H. Lewis) -> %s\n" "${FEYNALL_BIN}"
    NEED_FERMAT=1
    EST_MB=$((EST_MB + 15))
  else
    printf "  [INFO   ] Fermat           no official build for %s/%s (Kira falls back to FireFly)\n" "${OS_RAW}" "${ARCH_RAW}"
  fi

  if working_ginsh; then
    printf "  [FOUND  ] GiNaC ginsh      (%s)\n" "$(command -v ginsh)"
  else
    printf "  [MISSING] GiNaC ginsh      (~10 MB) -> will install via %s (SubTropica STVerify)\n" "${PKG_MGR}"
    NEED_GINSH=1
    EST_MB=$((EST_MB + 10))
  fi

  LT_BIN="$(find_looptools_lt || true)"
  if has_cmd "${MCC:-mcc}" && ! has_cmd LoopTools &&
     [[ ! -x "${OPT_DIR}/looptools/bin/LoopTools" && ! -x "${FEYNALL_LOOPTOOLS_MLINK:-}" ]]; then
    NEED_LT_MATHLINK=1
  fi
  if [[ -n "${LT_BIN}" && "${NEED_LT_MATHLINK}" -eq 0 ]]; then
    printf "  [FOUND  ] LoopTools (lt)   (%s)\n" "${LT_BIN}"
  else
    if [[ -n "${LT_BIN}" ]]; then
      echo "  [INFO   ] LoopTools CLI found, but MathLink is missing and mcc is now available."
    fi
    printf "  [MISSING] LoopTools %s   (~20 MB) -> will build into %s/looptools%s\n" "${LOOPTOOLS_VERSION}" "${OPT_DIR}" \
      "$([[ "${NEED_LT_MATHLINK}" -eq 1 ]] && echo " (+ MathLink exe)" || echo "")"
    NEED_LOOPTOOLS=1
    EST_MB=$((EST_MB + 20))
    if ! has_cmd "${FC:-gfortran}"; then
      printf "  [MISSING] gfortran         (~40 MB) -> will install (LoopTools build)\n"
      NEED_GFORTRAN=1
      EST_MB=$((EST_MB + 40))
    fi
    if [[ "${NEED_CXX}" -eq 0 ]] && { ! has_cmd make || ! has_cmd "${CC:-cc}"; }; then
      printf "  [MISSING] make/cc          (~150 MB) -> will install (LoopTools build)\n"
      NEED_LT_BUILD_TOOLS=1
      EST_MB=$((EST_MB + 150))
    fi
  fi

  printf "  [INFO   ] Package-X        OneLoop.m ships inside FeynHelpers (PaXEvaluate); full X 2.1.1 via --with-wl\n"
fi

TOTAL_MISSING=$((
  NEED_UV + NEED_MCP_SYNC + NEED_POLYMAKE + NEED_CMAKE + NEED_CXX +
  NEED_PKGCONF + NEED_LIBOMP + NEED_MIMALLOC +
  NEED_FLINT + NEED_GMP + NEED_MPFR + NEED_MPC + NEED_BOOST +
  NEED_YAMLCPP + NEED_MPSOLVE + NEED_SUBTROPICA_CLONE +
  NEED_HYPERFLINT_BUILD + NEED_AMFLOW_CLONE + NEED_DESOLVER_BUILD +
  NEED_FORM + NEED_FERMAT + NEED_GINSH + NEED_LOOPTOOLS + NEED_GFORTRAN + NEED_LT_BUILD_TOOLS
))

echo "------------------------------------------------------------------------"
echo " Summary: ${TOTAL_MISSING} missing component(s) | Estimated incremental disk: ~${EST_MB} MB"
echo "------------------------------------------------------------------------"

if [[ "${DRY_RUN}" -eq 1 ]]; then
  if [[ "${WITH_PYSECDEC}" -eq 1 ]]; then
    if [[ -x "${PYSECDEC_VENV}/bin/python" ]] && "${PYSECDEC_VENV}/bin/python" -c "import pySecDec" >/dev/null 2>&1; then
      echo "[DRY-RUN] pySecDec: found in ${PYSECDEC_VENV}"
    else
      echo "[DRY-RUN] pySecDec: missing (would create ${PYSECDEC_VENV} and 'uv pip install pySecDec')"
    fi
  fi
  if [[ "${WITH_NOWOLFRAM}" -eq 1 ]]; then
    AMFLOW_CPP_BIN="$(find_amflow_cpp_cli || true)"
    if [[ -n "${AMFLOW_CPP_BIN}" ]]; then
      echo "[DRY-RUN] amflow-cpp (amflow_cli): found at ${AMFLOW_CPP_BIN}"
    else
      echo "[DRY-RUN] amflow-cpp (amflow_cli): missing at ${AMFLOW_CPP_DIR}/bin/amflow_cli (would clone ${AMFLOW_CPP_REPO} and CMake build with -DAMFLOW_BUILD_DRIVER=ON)"
    fi
    BLADE_CLI_BIN="$(find_blade_cli_bin || true)"
    if [[ -n "${BLADE_CLI_BIN}" ]]; then
      echo "[DRY-RUN] blade-cli (fflowcli): found at ${BLADE_CLI_BIN}"
    else
      echo "[DRY-RUN] blade-cli (fflowcli): missing at ${BLADE_CLI_DIR}/bin/fflowcli (optional external MIT BootLoops-ai/blade CLI)"
    fi
    KIRA_STATUS="missing"
    has_cmd kira && KIRA_STATUS="found at $(command -v kira)"
    FERMAT_STATUS="missing"
    FER_PROBE="$(find_fermat_bin || true)"
    [[ -n "${FER_PROBE}" ]] && FERMAT_STATUS="found at ${FER_PROBE}"
    echo "[DRY-RUN] nowolfram runtime requirement: Kira (${KIRA_STATUS}) + Fermat fer64 (${FERMAT_STATUS}) are required by amflow_cli at runtime."
  fi
  if [[ "${WITH_WL}" -eq 1 && -n "${WOLFRAM_BIN}" ]]; then
    echo "[DRY-RUN] Previewing Wolfram Language package status..."
    FEYNALL_WL_EXTRAS="${WITH_EXTRAS}" FEYNALL_WL_DRY_RUN=1 "${WOLFRAM_BIN}" -file "${SCRIPT_DIR}/install_wl_packages.wl" dry-run || true
  fi
  if [[ "${WITH_EXTRAS}" -eq 1 ]]; then
    echo "[DRY-RUN] Extras enabled: FORM/Fermat -> ${OPT_DIR} (symlinked into ${FEYNALL_BIN}), LoopTools built from source, ginsh via ${PKG_MGR}."
  else
    echo "[DRY-RUN] Extras (FORM/Fermat/ginsh/LoopTools) skipped; add --with-extras to include them."
  fi
  echo "[DRY-RUN] No changes were made. Re-run without --dry-run to install missing items."
  exit 0
fi

if [[ "${TOTAL_MISSING}" -eq 0 && "${WITH_WL}" -eq 0 && "${WITH_PYSECDEC}" -eq 0 && "${WITH_NOWOLFRAM}" -eq 0 ]]; then
  echo "All requested components for profile '${PROFILE}' are already installed. Nothing to do!"
  exit 0
fi

if [[ "${ASSUME_YES}" -ne 1 && "${TOTAL_MISSING}" -gt 0 ]]; then
  read -r -p "Install ${TOTAL_MISSING} missing component(s) (~${EST_MB} MB)? [y/N] " reply
  case "${reply}" in
    y|Y|yes|YES) ;;
    *)
      echo "Aborted by user."
      exit 0
      ;;
  esac
fi

# ------------------------------------------------------------------------------
# 4. Incremental Installation (ONLY Missing Components, Fault-Tolerant)
# ------------------------------------------------------------------------------

# 4a. uv
if [[ "${NEED_UV}" -eq 1 ]]; then
  echo "==> Installing uv..."
  if [[ "${PKG_MGR}" == "brew" ]]; then
    brew_safe_install uv || true
  else
    if curl -LsSf https://astral.sh/uv/install.sh | sh; then
      export PATH="${HOME}/.local/bin:${PATH}"
      record_ok "uv"
    else
      record_fail "uv installation failed"
    fi
  fi
fi

# 4b. MCP Server Python env
if [[ "${NEED_MCP_SYNC}" -eq 1 ]]; then
  echo "==> Syncing feynall-mcp environment via uv..."
  if has_cmd uv; then
    if uv sync --directory "${MCP_DIR}"; then
      record_ok "feynall-mcp venv"
    else
      record_fail "uv sync for feynall-mcp failed"
    fi
  else
    record_skip "feynall-mcp venv (uv is unavailable after installation step)"
  fi
fi

# 4c. System packages (ONLY the missing ones! Never pass unavailable brew formulae)
SYS_PKGS=()
EXTRA_PKGS=()
if [[ "${PKG_MGR}" == "apt" ]]; then
  [[ "${NEED_CXX}" -eq 1 ]] && SYS_PKGS+=(build-essential)
  [[ "${NEED_CMAKE}" -eq 1 ]] && SYS_PKGS+=(cmake ninja-build)
  [[ "${NEED_PKGCONF}" -eq 1 ]] && SYS_PKGS+=(pkg-config)
  [[ "${NEED_POLYMAKE}" -eq 1 ]] && SYS_PKGS+=(polymake)
  [[ "${NEED_MIMALLOC}" -eq 1 ]] && SYS_PKGS+=(libmimalloc-dev)
  [[ "${NEED_GMP}" -eq 1 ]] && SYS_PKGS+=(libgmp-dev)
  [[ "${NEED_MPFR}" -eq 1 ]] && SYS_PKGS+=(libmpfr-dev)
  [[ "${NEED_FLINT}" -eq 1 ]] && SYS_PKGS+=(libflint-dev)
  [[ "${NEED_MPC}" -eq 1 ]] && SYS_PKGS+=(libmpc-dev)
  [[ "${NEED_BOOST}" -eq 1 ]] && SYS_PKGS+=(libboost-dev)
  [[ "${NEED_YAMLCPP}" -eq 1 ]] && SYS_PKGS+=(libyaml-cpp-dev)
  [[ "${NEED_MPSOLVE}" -eq 1 ]] && SYS_PKGS+=(mpsolve)
  [[ "${NEED_GINSH}" -eq 1 ]] && EXTRA_PKGS+=(ginac-tools)
  [[ "${NEED_GFORTRAN}" -eq 1 ]] && EXTRA_PKGS+=(gfortran)
  [[ "${NEED_LT_BUILD_TOOLS}" -eq 1 ]] && EXTRA_PKGS+=(build-essential)
  if [[ ${#SYS_PKGS[@]} -gt 0 ]]; then
    echo "==> Installing missing apt packages: ${SYS_PKGS[*]}"
    if sudo apt-get update -qq && sudo apt-get install -y "${SYS_PKGS[@]}"; then
      record_ok "apt:${SYS_PKGS[*]}"
    else
      record_fail "apt-get install (${SYS_PKGS[*]}) failed"
    fi
  fi
elif [[ "${PKG_MGR}" == "brew" ]]; then
  # NOTE: polymake and mpsolve are NOT in Homebrew core (404) — handled separately below.
  if [[ "${NEED_CXX}" -eq 1 ]]; then
    record_skip "C++17 compiler (install Xcode Command Line Tools via 'xcode-select --install')"
  fi
  [[ "${NEED_CMAKE}" -eq 1 ]] && SYS_PKGS+=(cmake ninja)
  [[ "${NEED_PKGCONF}" -eq 1 ]] && SYS_PKGS+=(pkgconf)
  [[ "${NEED_LIBOMP}" -eq 1 ]] && SYS_PKGS+=(libomp)
  [[ "${NEED_MIMALLOC}" -eq 1 ]] && SYS_PKGS+=(mimalloc)
  [[ "${NEED_GMP}" -eq 1 ]] && SYS_PKGS+=(gmp)
  [[ "${NEED_MPFR}" -eq 1 ]] && SYS_PKGS+=(mpfr)
  [[ "${NEED_FLINT}" -eq 1 ]] && SYS_PKGS+=(flint)
  [[ "${NEED_MPC}" -eq 1 ]] && SYS_PKGS+=(libmpc)
  [[ "${NEED_BOOST}" -eq 1 ]] && SYS_PKGS+=(boost)
  [[ "${NEED_YAMLCPP}" -eq 1 ]] && SYS_PKGS+=(yaml-cpp)
  [[ "${NEED_GINSH}" -eq 1 ]] && EXTRA_PKGS+=(ginac)
  [[ "${NEED_GFORTRAN}" -eq 1 ]] && EXTRA_PKGS+=(gcc)
  [[ "${NEED_LT_BUILD_TOOLS}" -eq 1 ]] && record_skip "LoopTools build tools (install Xcode Command Line Tools)"
  if [[ "${NEED_MPSOLVE}" -eq 1 ]]; then
    has_cmd autoconf || SYS_PKGS+=(autoconf)
    has_cmd automake || SYS_PKGS+=(automake)
    has_cmd glibtoolize || has_cmd libtoolize || SYS_PKGS+=(libtool)
  fi
  if [[ ${#SYS_PKGS[@]} -gt 0 ]]; then
    for pkg in "${SYS_PKGS[@]}"; do
      brew_safe_install "${pkg}" || true
    done
  fi
elif [[ "${PKG_MGR}" == "dnf" ]]; then
  [[ "${NEED_CXX}" -eq 1 ]] && SYS_PKGS+=(gcc-c++ make)
  [[ "${NEED_CMAKE}" -eq 1 ]] && SYS_PKGS+=(cmake ninja-build)
  [[ "${NEED_PKGCONF}" -eq 1 ]] && SYS_PKGS+=(pkgconf-pkg-config)
  [[ "${NEED_POLYMAKE}" -eq 1 ]] && SYS_PKGS+=(polymake)
  [[ "${NEED_MIMALLOC}" -eq 1 ]] && SYS_PKGS+=(mimalloc-devel)
  [[ "${NEED_GMP}" -eq 1 ]] && SYS_PKGS+=(gmp-devel)
  [[ "${NEED_MPFR}" -eq 1 ]] && SYS_PKGS+=(mpfr-devel)
  [[ "${NEED_FLINT}" -eq 1 ]] && SYS_PKGS+=(flint-devel)
  [[ "${NEED_MPC}" -eq 1 ]] && SYS_PKGS+=(libmpc-devel)
  [[ "${NEED_BOOST}" -eq 1 ]] && SYS_PKGS+=(boost-devel)
  [[ "${NEED_YAMLCPP}" -eq 1 ]] && SYS_PKGS+=(yaml-cpp-devel)
  [[ "${NEED_MPSOLVE}" -eq 1 ]] && SYS_PKGS+=(mpsolve)
  [[ "${NEED_GINSH}" -eq 1 ]] && EXTRA_PKGS+=(ginac-utils)
  [[ "${NEED_GFORTRAN}" -eq 1 ]] && EXTRA_PKGS+=(gcc-gfortran)
  [[ "${NEED_LT_BUILD_TOOLS}" -eq 1 ]] && EXTRA_PKGS+=(gcc make)
  if [[ ${#SYS_PKGS[@]} -gt 0 ]]; then
    echo "==> Installing missing dnf packages: ${SYS_PKGS[*]}"
    if sudo dnf install -y "${SYS_PKGS[@]}"; then
      record_ok "dnf:${SYS_PKGS[*]}"
    else
      record_fail "dnf install (${SYS_PKGS[*]}) failed"
    fi
  fi
elif [[ "${PKG_MGR}" == "pacman" ]]; then
  [[ "${NEED_CXX}" -eq 1 ]] && SYS_PKGS+=(base-devel)
  [[ "${NEED_CMAKE}" -eq 1 ]] && SYS_PKGS+=(cmake ninja)
  [[ "${NEED_PKGCONF}" -eq 1 ]] && SYS_PKGS+=(pkgconf)
  [[ "${NEED_POLYMAKE}" -eq 1 ]] && SYS_PKGS+=(polymake)
  [[ "${NEED_MIMALLOC}" -eq 1 ]] && SYS_PKGS+=(mimalloc)
  [[ "${NEED_GMP}" -eq 1 ]] && SYS_PKGS+=(gmp)
  [[ "${NEED_MPFR}" -eq 1 ]] && SYS_PKGS+=(mpfr)
  [[ "${NEED_FLINT}" -eq 1 ]] && SYS_PKGS+=(flint)
  [[ "${NEED_MPC}" -eq 1 ]] && SYS_PKGS+=(libmpc)
  [[ "${NEED_BOOST}" -eq 1 ]] && SYS_PKGS+=(boost)
  [[ "${NEED_YAMLCPP}" -eq 1 ]] && SYS_PKGS+=(yaml-cpp)
  [[ "${NEED_MPSOLVE}" -eq 1 ]] && SYS_PKGS+=(mpsolve)
  [[ "${NEED_GINSH}" -eq 1 ]] && EXTRA_PKGS+=(ginac)
  [[ "${NEED_GFORTRAN}" -eq 1 ]] && EXTRA_PKGS+=(gcc-fortran)
  [[ "${NEED_LT_BUILD_TOOLS}" -eq 1 ]] && EXTRA_PKGS+=(base-devel)
  if [[ ${#SYS_PKGS[@]} -gt 0 ]]; then
    echo "==> Installing missing pacman packages: ${SYS_PKGS[*]}"
    if sudo pacman -S --needed --noconfirm "${SYS_PKGS[@]}"; then
      record_ok "pacman:${SYS_PKGS[*]}"
    else
      record_fail "pacman install (${SYS_PKGS[*]}) failed"
    fi
  fi
elif [[ $((NEED_POLYMAKE + NEED_CXX + NEED_CMAKE + NEED_GMP + NEED_MPFR + NEED_FLINT + NEED_MPC + NEED_BOOST + NEED_YAMLCPP + NEED_MPSOLVE + NEED_GINSH + NEED_GFORTRAN + NEED_LT_BUILD_TOOLS)) -gt 0 ]]; then
  record_skip "No supported system package manager detected; install native C++/polymake dependencies manually"
fi

# Never let a missing optional package cancel a required transaction or
# prevent an independent extra from being installed.
if [[ ${#EXTRA_PKGS[@]} -gt 0 ]]; then
  if [[ "${PKG_MGR}" == apt && ${#SYS_PKGS[@]} -eq 0 ]]; then
    sudo apt-get update -qq || record_skip "apt-get update for optional packages failed"
  fi
  for pkg in "${EXTRA_PKGS[@]}"; do
    case "${PKG_MGR}" in
      brew) brew_safe_install "${pkg}" optional || true; continue ;;
      apt)    install_cmd=(sudo apt-get install -y) ;;
      dnf)    install_cmd=(sudo dnf install -y) ;;
      pacman) install_cmd=(sudo pacman -S --needed --noconfirm) ;;
    esac
    if "${install_cmd[@]}" "${pkg}"; then
      record_ok "${PKG_MGR}:${pkg}"
    else
      record_skip "${PKG_MGR} install ${pkg} failed (optional)"
    fi
  done
fi

# 4c-2. macOS MPSolve source build fallback (robol/MPSolve -> ~/.local/bin/mpsolve)
build_mpsolve_macos() {
  local mp_src="${SRC_BASE}/MPSolve-${MPSOLVE_TAG}"
  mkdir -p "${SRC_BASE}" "${HOME}/.local/bin" "${HOME}/.feynall/bin" || return 1
  if [[ ! -d "${mp_src}" ]]; then
    echo "==> Cloning robol/MPSolve (${MPSOLVE_TAG}) -> ${mp_src}..."
    git clone --depth 1 --branch "${MPSOLVE_TAG}" "${MPSOLVE_REPO}" "${mp_src}" || return 1
  fi
  (
    cd "${mp_src}" || exit 1
    if [[ ! -x ./configure ]]; then
      if [[ -x ./autogen.sh ]]; then
        ./autogen.sh || exit 1
      else
        autoreconf -fi || exit 1
      fi
    fi
    # MPSolve 3.2.1 include/mps/types.h defines C fallback macros for isnan/isinf
    # when not defined as macros; under C++ / libc++ 21 <cmath>, std::isinf gets
    # macro-expanded and fails to compile. Guard those C fallback macros for C++.
    python3 - "${mp_src}/include/mps/types.h" <<'PYEOF'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
text = p.read_text(encoding="utf-8")
old_isnan = "#ifndef isnan\n"
old_isinf = "#ifndef isinf\n"
if "#if !defined(__cplusplus) && !defined(isnan)" not in text:
    text = text.replace(old_isnan, "#if !defined(__cplusplus) && !defined(isnan)\n", 1)
    text = text.replace(old_isinf, "#if !defined(__cplusplus) && !defined(isinf)\n", 1)
    p.write_text(text, encoding="utf-8")
PYEOF
    # MPSolve 3.2.1 defines `enum { false = 0, true = 1 } mps_boolean;` in include/mps/types.h,
    # which fails under Apple Clang 21 / C23 where `false`/`true` are keywords unless -std=gnu11 is set.
    # configure.ac also honors GMP_CFLAGS / GMP_LDFLAGS (not --with-gmp).
    CFLAGS="-std=gnu11 -O2 -Wno-implicit-function-declaration -Wno-incompatible-function-pointer-types" \
    CXXFLAGS="-std=c++14 -O2" \
    CPPFLAGS="-I${BREW_PREFIX}/include" \
    LDFLAGS="-L${BREW_PREFIX}/lib" \
    GMP_CFLAGS="-I${BREW_PREFIX}/include" \
    GMP_LDFLAGS="-L${BREW_PREFIX}/lib" \
    ./configure --prefix="${HOME}/.local" --disable-examples --disable-ui --disable-documentation || exit 1
    make -j "${NCPU}" || exit 1
    make install || exit 1
  ) || return 1
  [[ -x "${HOME}/.local/bin/mpsolve" ]] || return 1
  ln -sf "${HOME}/.local/bin/mpsolve" "${HOME}/.feynall/bin/mpsolve" || return 1
  export PATH="${HOME}/.feynall/bin:${HOME}/.local/bin:${PATH}"
  if [[ "${KEEP_BUILD}" -ne 1 ]]; then
    rm -rf "${mp_src}"
  fi
}

if [[ "${NEED_MPSOLVE}" -eq 1 && "${OS_RAW}" == "Darwin" ]] && ! has_cmd mpsolve; then
  echo "==> Building MPSolve ${MPSOLVE_TAG} from source into ~/.local/bin/mpsolve..."
  if build_mpsolve_macos; then
    record_ok "mpsolve (${HOME}/.local/bin/mpsolve)"
  else
    record_fail "MPSolve macOS source build failed (ensure autoconf/automake/libtool/gmp/mpfr/libmpc are installed)"
  fi
fi

# 4d. SubTropica clone & HyperFLINT build (hyperflint-cli + optional hyperflint_librarylink)
if [[ "${NEED_SUBTROPICA_CLONE}" -eq 1 ]]; then
  mkdir -p "$(dirname "${ST_DIR}")"
  if [[ "${CHANNEL}" == "feynall-fast" ]]; then
    echo "==> Cloning Guns160/SubTropica (${SUBTROPICA_BRANCH_FAST}) -> ${ST_DIR}"
    if git clone --depth 1 --branch "${SUBTROPICA_BRANCH_FAST}" "${SUBTROPICA_REPO_FAST}" "${ST_DIR}"; then
      record_ok "SubTropica clone (${CHANNEL})"
    else
      record_fail "Failed to clone ${SUBTROPICA_REPO_FAST}"
    fi
  else
    echo "==> Cloning upstream SubTropica -> ${ST_DIR}"
    if git clone --depth 1 "${SUBTROPICA_REPO_UPSTREAM}" "${ST_DIR}"; then
      record_ok "SubTropica clone (upstream)"
    else
      record_fail "Failed to clone ${SUBTROPICA_REPO_UPSTREAM}"
    fi
  fi
fi

build_hyperflint() {
  local hf_dir="${ST_DIR}/HyperFLINT"
  local hf_build="${hf_dir}/build-release"
  local cmake_args=(-S "${hf_dir}" -B "${hf_build}" -DCMAKE_BUILD_TYPE=Release -DHF_BUILD_TESTS=OFF)
  local targets=(hyperflint-cli)
  local hf_version hf_library=libhyperflint_librarylink.so
  hf_version="$(subtropica_version "${ST_DIR}")" || return 1
  # A reused CMake cache otherwise retains the previous checkout's ABI stamp.
  if [[ -n "${hf_version}" ]]; then
    cmake_args+=("-DHF_VERSION:STRING=${hf_version}")
  fi

  if [[ "${OS_RAW}" == "Darwin" ]]; then
    hf_library=libhyperflint_librarylink.dylib
    local libomp_prefix mimalloc_prefix prefix_paths gmp_static mpfr_static
    libomp_prefix="$(brew --prefix libomp 2>/dev/null || echo "${BREW_PREFIX}/opt/libomp")"
    mimalloc_prefix="$(brew --prefix mimalloc 2>/dev/null || echo "${BREW_PREFIX}/opt/mimalloc")"
    prefix_paths="${BREW_PREFIX}"
    if [[ -n "${mimalloc_prefix}" && -d "${mimalloc_prefix}" && "${mimalloc_prefix}" != "${BREW_PREFIX}" ]]; then
      prefix_paths="${mimalloc_prefix};${prefix_paths}"
    fi
    if [[ -n "${prefix_paths}" ]]; then
      cmake_args+=("-DCMAKE_PREFIX_PATH=${prefix_paths}")
    fi
    if [[ -f "${libomp_prefix}/include/omp.h" && -f "${libomp_prefix}/lib/libomp.dylib" ]]; then
      cmake_args+=(
        "-DOpenMP_CXX_FLAGS=-Xpreprocessor -fopenmp -I${libomp_prefix}/include"
        "-DOpenMP_CXX_LIB_NAMES=omp"
        "-DOpenMP_omp_LIBRARY=${libomp_prefix}/lib/libomp.dylib"
      )
    fi

    if [[ -n "${WOLFRAM_INC}" ]]; then
      cmake_args+=("-DWOLFRAM_LIBRARY_INCLUDE_DIR=${WOLFRAM_INC}")
      # Ensure static FLINT archive exists for macOS LibraryLink ABI isolation
      local flint_arch_dir="${hf_dir}/third_party/macos-${ARCH_RAW}"
      local static_flint=""
      for cand in \
        "${flint_arch_dir}/libflint.a" \
        "${flint_arch_dir}/lib/libflint.a" \
        "${hf_dir}/flint-static/lib/libflint.a"; do
        if [[ -f "${cand}" ]]; then
          static_flint="${cand}"
          break
        fi
      done
      if [[ -z "${static_flint}" && -f "${hf_dir}/scripts/build_static_flint.sh" ]]; then
        echo "==> Building static libflint.a for HyperFLINT LibraryLink (${flint_arch_dir})..."
        if bash "${hf_dir}/scripts/build_static_flint.sh" "${flint_arch_dir}" "${BREW_PREFIX}"; then
          if [[ -f "${flint_arch_dir}/lib/libflint.a" ]]; then
            static_flint="${flint_arch_dir}/lib/libflint.a"
          elif [[ -f "${flint_arch_dir}/libflint.a" ]]; then
            static_flint="${flint_arch_dir}/libflint.a"
          fi
        else
          echo "WARNING: static FLINT build failed; building HyperFLINT CLI without LibraryLink static deps." >&2
        fi
      fi
      if [[ -n "${static_flint}" && -f "${static_flint}" ]]; then
        gmp_static="${BREW_PREFIX}/lib/libgmp.a"
        [[ -f "${gmp_static}" ]] || gmp_static="$(brew --prefix gmp 2>/dev/null || echo "${BREW_PREFIX}/opt/gmp")/lib/libgmp.a"
        mpfr_static="${BREW_PREFIX}/lib/libmpfr.a"
        [[ -f "${mpfr_static}" ]] || mpfr_static="$(brew --prefix mpfr 2>/dev/null || echo "${BREW_PREFIX}/opt/mpfr")/lib/libmpfr.a"
        cmake_args+=(
          "-DHF_LIBRARYLINK=ON" "-DHF_LIBRARYLINK_STATIC_DEPS=ON"
          "-DHF_FLINT_STATIC_ARCHIVE=${static_flint}"
          "-DHF_GMP_STATIC_ARCHIVE=${gmp_static}"
          "-DHF_MPFR_STATIC_ARCHIVE=${mpfr_static}"
        )
        targets+=(hyperflint_librarylink)
      else
        echo "WARNING: static libflint.a not found; disabling LibraryLink target and building hyperflint-cli only." >&2
        cmake_args+=("-DHF_LIBRARYLINK=OFF")
      fi
    else
      cmake_args+=("-DHF_LIBRARYLINK=OFF")
    fi
  elif [[ -n "${WOLFRAM_INC}" ]]; then
    cmake_args+=("-DWOLFRAM_LIBRARY_INCLUDE_DIR=${WOLFRAM_INC}" "-DHF_LIBRARYLINK=ON" "-DHF_LIBRARYLINK_STATIC_DEPS=OFF")
    targets+=(hyperflint_librarylink)
  fi

  local build_args=(--build "${hf_build}" --target "${targets[@]}" -j "${NCPU}")
  if [[ "${REBUILD_HYPERFLINT}" -eq 1 ]]; then
    if [[ "${#targets[@]}" -eq 1 ]]; then
      echo "LibraryLink rebuild requires WolframLibrary.h and, on macOS, the static FLINT dependencies." >&2
      return 1
    fi
    build_args+=(--clean-first)
  fi
  cmake "${cmake_args[@]}" || return 1
  cmake "${build_args[@]}" || return 1

  if [[ "${OS_RAW}" == "Darwin" && -f "${hf_build}/libhyperflint_librarylink.dylib" && -f "${hf_dir}/scripts/build_librarylink_dylib.sh" ]]; then
    echo "==> Verifying macOS HyperFLINT LibraryLink ABI/OpenMP symbol gate..."
    bash "${hf_dir}/scripts/build_librarylink_dylib.sh" --gate-only "${hf_build}/libhyperflint_librarylink.dylib" || return 1
  fi

  mkdir -p "${hf_dir}/bin" "${HOME}/.feynall/bin" || return 1
  local built_cli=""
  if [[ -x "${hf_build}/hyperflint" ]]; then
    built_cli="${hf_build}/hyperflint"
  elif [[ -x "${hf_build}/hyperflint-cli" ]]; then
    built_cli="${hf_build}/hyperflint-cli"
  else
    return 1
  fi
  # The bundled package looks beside bin/hyperflint. Refresh the paired
  # library only after the build and the macOS symbol gate have succeeded.
  if [[ "${#targets[@]}" -gt 1 ]]; then
    [[ -s "${hf_build}/${hf_library}" ]] || return 1
    ln -sfn "../build-release/${hf_library}" "${hf_dir}/bin/${hf_library}" || return 1
  fi
  cp "${built_cli}" "${hf_dir}/bin/hyperflint" || return 1
  ln -sf "${hf_dir}/bin/hyperflint" "${HOME}/.feynall/bin/hyperflint" || return 1

  # Keep final binary + LibraryLink dylib in build-release/ (auto-discovered by SubTropica.wl),
  # removing only large intermediate object trees unless --keep-build is set.
  if [[ "${KEEP_BUILD}" -ne 1 ]]; then
    echo "==> Cleaning intermediate HyperFLINT build objects (preserving build-release/hyperflint & dylib)..."
    rm -rf "${hf_build}/CMakeFiles" "${hf_build}"/libhyperflint*.a "${hf_build}/_deps"
  fi
}

if [[ "${NEED_HYPERFLINT_BUILD}" -eq 1 ]]; then
  if [[ -d "${ST_DIR}/HyperFLINT" ]]; then
    echo "==> Building HyperFLINT C++17 analytic engine (${NCPU} threads)..."
    if build_hyperflint; then
      record_ok "HyperFLINT (${ST_DIR}/HyperFLINT/build-release/hyperflint)"
    else
      record_fail "HyperFLINT C++17 build failed"
    fi
  else
    record_skip "HyperFLINT build (${ST_DIR}/HyperFLINT directory not present)"
  fi
fi

# 4e. AMFlow clone & desolver build
if [[ "${NEED_AMFLOW_CLONE}" -eq 1 ]]; then
  mkdir -p "$(dirname "${AMF_DIR}")"
  if [[ "${CHANNEL}" == "feynall-fast" ]]; then
    echo "==> Cloning Guns160/AMFlow (${AMFLOW_BRANCH_FAST}) -> ${AMF_DIR}"
    if git clone --depth 1 --branch "${AMFLOW_BRANCH_FAST}" "${AMFLOW_REPO_FAST}" "${AMF_DIR}"; then
      record_ok "AMFlow clone (${CHANNEL})"
    else
      record_fail "Failed to clone ${AMFLOW_REPO_FAST}"
    fi
  else
    echo "==> Cloning upstream AMFlow -> ${AMF_DIR}"
    if git clone --depth 1 "${AMFLOW_REPO_UPSTREAM}" "${AMF_DIR}"; then
      record_ok "AMFlow clone (upstream)"
    else
      record_fail "Failed to clone ${AMFLOW_REPO_UPSTREAM}"
    fi
  fi
fi

build_amflow_desolver() {
  local ds_dir="${AMF_DIR}/diffeq_solver"
  if [[ "${OS_RAW}" == "Darwin" ]]; then
    local libomp_prefix mimalloc_prefix mpsolve_bin cxx_cmd ldflags_cmd
    libomp_prefix="$(brew --prefix libomp 2>/dev/null || echo "${BREW_PREFIX}/opt/libomp")"
    mimalloc_prefix="$(brew --prefix mimalloc 2>/dev/null || echo "${BREW_PREFIX}/opt/mimalloc")"
    mpsolve_bin="$(command -v mpsolve 2>/dev/null || echo "${HOME}/.local/bin/mpsolve")"
    [[ -x "${mpsolve_bin}" ]] || mpsolve_bin=""

    if [[ -f "${libomp_prefix}/include/omp.h" && -f "${libomp_prefix}/lib/libomp.dylib" ]]; then
      cxx_cmd="clang++ -Xpreprocessor -fopenmp -I${libomp_prefix}/include -DOPENMP"
      ldflags_cmd="-L${BREW_PREFIX}/lib -lmpc -lmpfr -lgmp -lyaml-cpp -lm -L${libomp_prefix}/lib -lomp -Wl,-rpath,${libomp_prefix}/lib -Wl,-rpath,${BREW_PREFIX}/lib"
    else
      cxx_cmd="clang++"
      ldflags_cmd="-L${BREW_PREFIX}/lib -lmpc -lmpfr -lgmp -lyaml-cpp -lm -Wl,-rpath,${BREW_PREFIX}/lib"
    fi
    if [[ -f "${BREW_PREFIX}/lib/libmimalloc.dylib" ]]; then
      ldflags_cmd="-L${BREW_PREFIX}/lib -lmimalloc ${ldflags_cmd}"
    elif [[ -n "${mimalloc_prefix}" && -f "${mimalloc_prefix}/lib/libmimalloc.dylib" ]]; then
      ldflags_cmd="-L${mimalloc_prefix}/lib -lmimalloc -Wl,-rpath,${mimalloc_prefix}/lib ${ldflags_cmd}"
    fi

    # Works identically for both Guns160/AMFlow and upstream AMFlow (bypasses -fopenmp on Apple Clang
    # and overrides Linux paths in tracked diffeq_solver/config).
    make -C "${ds_dir}" desolver -j "${NCPU}" \
      OPENMP=no \
      USE_MIMALLOC=no \
      CXX="${cxx_cmd}" \
      AMFLOW_GMP_INCLUDE="${BREW_PREFIX}/include" \
      AMFLOW_GMP_LIB="${BREW_PREFIX}/lib" \
      AMFLOW_MPFR_INCLUDE="${BREW_PREFIX}/include" \
      AMFLOW_MPFR_LIB="${BREW_PREFIX}/lib" \
      AMFLOW_MPC_INCLUDE="${BREW_PREFIX}/include" \
      AMFLOW_MPC_LIB="${BREW_PREFIX}/lib" \
      AMFLOW_YAML_CPP_INCLUDE="${BREW_PREFIX}/include" \
      AMFLOW_YAML_CPP_LIB="${BREW_PREFIX}/lib" \
      AMFLOW_BOOST_INCLUDE="${BREW_PREFIX}/include" \
      MPSOLVE="${mpsolve_bin}" \
      DESOLVER_LDFLAGS="${ldflags_cmd}" || return 1
  else
    make -C "${ds_dir}" desolver OPENMP=yes -j "${NCPU}" || return 1
  fi

  [[ -x "${ds_dir}/desolver" ]] || return 1
  mkdir -p "${HOME}/.feynall/bin" || return 1
  ln -sf "${ds_dir}/desolver" "${HOME}/.feynall/bin/desolver" || return 1
  if [[ "${KEEP_BUILD}" -ne 1 ]]; then
    rm -rf "${ds_dir}/obj"
  fi
}

if [[ "${NEED_DESOLVER_BUILD}" -eq 1 ]]; then
  if [[ -d "${AMF_DIR}/diffeq_solver" ]]; then
    echo "==> Building AMFlow 2.0 C++ desolver (${NCPU} threads)..."
    if build_amflow_desolver; then
      record_ok "AMFlow desolver (${AMF_DIR}/diffeq_solver/desolver)"
    else
      record_fail "AMFlow desolver build failed"
    fi
  else
    record_skip "AMFlow desolver build (${AMF_DIR}/diffeq_solver directory not present)"
  fi
fi

# 4f. macOS polymake handling (never abort the rest of the installer!)
if [[ "${NEED_POLYMAKE}" -eq 1 && "${OS_RAW}" == "Darwin" ]] && ! has_cmd polymake; then
  if [[ "${PKG_MGR}" == "brew" && "${DARWIN_MAJOR}" -lt 25 && "${BUILD_POLYMAKE}" -ne 1 ]]; then
    echo "==> Trying apaffenholz/polymake Homebrew tap (macOS <= 15)..."
    if HOMEBREW_NO_INSTALL_CLEANUP=1 HOMEBREW_NO_AUTO_UPDATE=1 brew install apaffenholz/polymake/polymake; then
      record_ok "polymake (apaffenholz/polymake tap)"
    else
      echo "WARNING: apaffenholz/polymake tap failed; falling back to patched source builder if available..." >&2
    fi
  fi

  if ! has_cmd polymake; then
    if [[ "${BUILD_POLYMAKE}" -eq 1 ]] || has_macos_polymake_compiler; then
      echo "==> Building polymake 4.15 on macOS via scripts/build_polymake_macos.sh..."
      PM_ARGS=(--prefix "${HOME}/.local")
      [[ "${ASSUME_YES}" -eq 1 ]] && PM_ARGS+=(--yes)
      [[ "${KEEP_BUILD}" -eq 1 ]] && PM_ARGS+=(--keep-build)
      if bash "${SCRIPT_DIR}/build_polymake_macos.sh" "${PM_ARGS[@]}"; then
        record_ok "polymake (${HOME}/.local/bin/polymake)"
      else
        record_fail "polymake macOS source build failed (re-run './scripts/build_polymake_macos.sh' for full log)"
      fi
    else
      record_skip "polymake (macOS 26+/27 Apple Clang 21 cannot compile polymake 4.15; run './scripts/build_polymake_macos.sh --yes' to install via Homebrew GCC/llvm@19, or use a Linux SSH/Slurm profile)"
    fi
  fi
fi

# 4f-2. Optional extras: FORM 5 / Fermat / LoopTools (ginsh + gfortran came via 4c).
# Failures are reported as [SKIP] (never fatal): the extras are optional.
# Everything lands in ${OPT_DIR} with symlinks in ${FEYNALL_BIN}; nothing is
# sourced or preloaded by FeynALL, so runtime start-up cost is unchanged.
install_form_binary() {
  local plat tmp dest
  plat="$(form_platform_suffix)" || return 1
  dest="${OPT_DIR}/form-${FORM_VERSION}"
  tmp="$(mktemp -d)" || return 1
  mkdir -p "${OPT_DIR}" "${FEYNALL_BIN}" || return 1
  if ! curl -fsSL "${FORM_RELEASE_BASE}/v${FORM_VERSION}/form-${FORM_VERSION}-${plat}.tar.gz" -o "${tmp}/form.tar.gz" \
     || ! tar -xzf "${tmp}/form.tar.gz" -C "${tmp}"; then
    rm -rf "${tmp}"; return 1
  fi
  rm -rf "${dest}" && mv "${tmp}/form-${FORM_VERSION}-${plat}" "${dest}" || { rm -rf "${tmp}"; return 1; }
  rm -rf "${tmp}"
  [[ -x "${dest}/form" ]] || return 1
  local major
  major="$(form_major_version "${dest}/form")" || return 1
  [[ -n "${major}" && "${major}" -ge 5 ]] || return 1
  ln -sf "${dest}/form" "${FEYNALL_BIN}/form" || return 1
  [[ -x "${dest}/tform" ]] && ln -sf "${dest}/tform" "${FEYNALL_BIN}/tform"
  return 0
}

install_fermat_binary() {
  local archive tmp dest fer
  archive="$(fermat_archive_for_platform)" || return 1
  dest="${OPT_DIR}/fermat"
  tmp="$(mktemp -d)" || return 1
  mkdir -p "${OPT_DIR}" "${FEYNALL_BIN}" || return 1
  if ! curl -fsSL "${FERMAT_BASE}/${archive}" -o "${tmp}/${archive}" || ! tar -xzf "${tmp}/${archive}" -C "${tmp}"; then
    rm -rf "${tmp}"; return 1
  fi
  rm -f "${tmp}/${archive}"
  rm -rf "${dest}" && mv "${tmp}" "${dest}" || { rm -rf "${tmp}"; return 1; }
  fer="$(find "${dest}" -maxdepth 3 -type f -name fer64 | head -n 1)"
  [[ -n "${fer}" ]] || return 1
  chmod +x "${fer}"
  ln -sf "${fer}" "${FEYNALL_BIN}/fer64"
  return 0
}

build_looptools() (
  local prefix="${OPT_DIR}/looptools" work
  mkdir -p "${SRC_BASE}" "${OPT_DIR}" "${FEYNALL_BIN}" || return 1
  # A checkout in SRC_BASE (including a previous --keep-build) belongs to
  # the user. Extract, build and clean up only inside our unique directory.
  work="$(mktemp -d "${SRC_BASE}/looptools-build.XXXXXXXX")" || return 1
  if [[ "${KEEP_BUILD}" -eq 1 ]]; then
    echo "    Keeping LoopTools build in ${work}"
  else
    trap 'rm -rf -- "${work}"' EXIT
  fi
  curl -fsSL "${LOOPTOOLS_BASE}/LoopTools-${LOOPTOOLS_VERSION}.tar.gz" | tar -xz -C "${work}" || return 1
  (
    cd "${work}/LoopTools-${LOOPTOOLS_VERSION}" || exit 1
    # LoopTools' configure auto-detects mcc (MathLink) and builds the
    # LoopTools MathLink executable when a Wolfram installation is present.
    FC="${FC:-gfortran}" ./configure --prefix="${prefix}" >/dev/null || exit 1
    make -j "${NCPU}" >/dev/null || exit 1
    make install >/dev/null || exit 1
  ) || return 1
  is_looptools_lt "${prefix}/bin/lt" || return 1
  ln -sf "${prefix}/bin/lt" "${FEYNALL_BIN}/lt" || return 1
  if [[ -x "${prefix}/bin/LoopTools" ]]; then
    ln -sf "${prefix}/bin/LoopTools" "${FEYNALL_BIN}/LoopTools" || return 1
  fi
  return 0
)

if [[ "${NEED_FORM}" -eq 1 ]]; then
  echo "==> Installing FORM ${FORM_VERSION} (official static binary)..."
  if install_form_binary; then
    record_ok "FORM ${FORM_VERSION} (${FEYNALL_BIN}/form, tform)"
  else
    record_skip "FORM ${FORM_VERSION} (optional) download/install failed -- see github.com/form-dev/form/releases"
  fi
fi

if [[ "${NEED_FERMAT}" -eq 1 ]]; then
  echo "==> Installing Fermat (fer64, R. H. Lewis)..."
  if install_fermat_binary; then
    record_ok "Fermat (${FEYNALL_BIN}/fer64; export FERMATPATH to override)"
  else
    record_skip "Fermat (optional) download/install failed -- see ${FERMAT_BASE}/ or set FERMATPATH"
  fi
fi

if [[ "${NEED_GINSH}" -eq 1 ]]; then
  if working_ginsh; then
    record_ok "GiNaC ginsh ($(command -v ginsh))"
  else
    record_skip "GiNaC ginsh (install the GiNaC CLI package manually; only needed for SubTropica STVerify)"
  fi
fi

if [[ "${NEED_LOOPTOOLS}" -eq 1 ]]; then
  if has_cmd gfortran || [[ -n "${FC:-}" ]]; then
    echo "==> Building LoopTools ${LOOPTOOLS_VERSION} (${NCPU} threads)..."
    if build_looptools; then
      record_ok "LoopTools ${LOOPTOOLS_VERSION} (${OPT_DIR}/looptools; lt$([[ -x "${OPT_DIR}/looptools/bin/LoopTools" ]] && echo " + MathLink exe"))"
      if [[ "${NEED_LT_MATHLINK}" -eq 1 && ! -x "${FEYNALL_BIN}/LoopTools" ]]; then
        record_skip "LoopTools MathLink executable was not built (check mcc)"
      fi
    else
      record_skip "LoopTools ${LOOPTOOLS_VERSION} (optional) build failed -- needs gfortran + make; re-run with --keep-build to inspect"
    fi
  else
    record_skip "LoopTools (gfortran not available; install it and re-run with --with-extras)"
  fi
fi

# 4g. Optional Wolfram Language packages (FeynCalc / FeynArts / FeynHelpers / FeynRules / SubTropica / AMFlow)
if [[ "${WITH_WL}" -eq 1 ]]; then
  if [[ -n "${WOLFRAM_BIN}" ]]; then
    echo "==> Checking/installing missing Mathematica packages via install_wl_packages.wl..."
    if FEYNALL_WL_EXTRAS="${WITH_EXTRAS}" "${WOLFRAM_BIN}" -file "${SCRIPT_DIR}/install_wl_packages.wl"; then
      record_ok "Wolfram Language packages"
    else
      record_fail "install_wl_packages.wl reported one or more failed package installs (see output above)"
    fi
  else
    record_skip "Wolfram Language packages (--with-wl requested, but wolframscript not found locally)"
  fi
fi

# 4h. Optional pySecDec (auxiliary cross-check of AMFlow-only masters only)
if [[ "${WITH_PYSECDEC}" -eq 1 ]]; then
  if [[ -x "${PYSECDEC_VENV}/bin/python" ]] && "${PYSECDEC_VENV}/bin/python" -c "import pySecDec" >/dev/null 2>&1; then
    record_ok "pySecDec (already present in ${PYSECDEC_VENV})"
  elif ! command -v uv >/dev/null 2>&1; then
    record_fail "pySecDec needs uv (install uv first or run the minimal profile)"
  else
    echo "==> Installing pySecDec into ${PYSECDEC_VENV} (optional auxiliary cross-check)..."
    if uv venv --python 3.12 "${PYSECDEC_VENV}" && VIRTUAL_ENV="${PYSECDEC_VENV}" uv pip install pySecDec; then
      record_ok "pySecDec (${PYSECDEC_VENV}; set FEYNALL_PYSECDEC_PYTHON to override)"
    else
      record_fail "pySecDec installation failed (needs Python 3.12 wheels or a C++ toolchain)"
    fi
  fi
  FOUND_GNU_MAKE=""
  for mk_cand in gmake /opt/homebrew/opt/make/libexec/gnubin/make /usr/local/opt/make/libexec/gnubin/make make; do
    if command -v "${mk_cand}" >/dev/null 2>&1; then
      MK_VER="$("${mk_cand}" --version 2>/dev/null | head -n1 | sed -nE 's/.*GNU Make ([0-9]+).*/\1/p')"
      if [[ -n "${MK_VER}" && "${MK_VER}" -ge 4 ]]; then
        FOUND_GNU_MAKE="${mk_cand}"
        break
      fi
    fi
  done
  if [[ -z "${FOUND_GNU_MAKE}" ]]; then
    record_skip "pySecDec needs GNU make >= 4 to build integration libraries (macOS: brew install make)"
  fi
  if ! command -v c++ >/dev/null 2>&1 && ! command -v g++ >/dev/null 2>&1 && ! command -v clang++ >/dev/null 2>&1; then
    record_skip "pySecDec needs a C++ compiler (g++ or clang++)"
  fi
fi

# 4i. Optional Wolfram-free Stage 5 backend (MIT chang18/amflow-cpp; strictly opt-in)
build_amflow_cpp() {
  local src_dir="${SRC_BASE}/amflow-cpp"
  local build_dir install_prefix="${AMFLOW_CPP_DIR}"
  mkdir -p "${SRC_BASE}" "${install_prefix}/bin" "${FEYNALL_BIN}" || return 1
  if [[ ! -e "${src_dir}/.git" ]]; then
    if [[ -e "${src_dir}" || -L "${src_dir}" ]]; then
      echo "Refusing to replace existing source directory ${src_dir}. Set FEYNALL_SRC_DIR to another location." >&2
      return 1
    fi
    echo "==> Cloning MIT amflow-cpp (${AMFLOW_CPP_REPO}) -> ${src_dir}..."
    git clone --depth 1 "${AMFLOW_CPP_REPO}" "${src_dir}" || return 1
  fi
  # Only clean directories created by this invocation. Leave developers' own builds alone.
  build_dir="$(mktemp -d "${SRC_BASE}/.feynall-amflow-build.XXXXXXXX")" || return 1
  local cmake_args=(
    -S "${src_dir}"
    -B "${build_dir}"
    -DCMAKE_BUILD_TYPE=Release
    -DCMAKE_INSTALL_PREFIX="${build_dir}/stage"
    -DAMFLOW_BUILD_DRIVER=ON
    -DAMFLOW_BUILD_TESTS=OFF
    -DAMFLOW_INSTALL=ON
  )
  if [[ "${OS_RAW}" == "Darwin" && -n "${BREW_PREFIX}" ]]; then
    cmake_args+=("-DCMAKE_PREFIX_PATH=${BREW_PREFIX}")
  fi
  cmake "${cmake_args[@]}" || return 1
  cmake --build "${build_dir}" --target amflow_cli -j "${NCPU}" || return 1
  cmake --install "${build_dir}" || return 1
  local built_cli="${build_dir}/stage/bin/amflow_cli"
  [[ -f "${built_cli}" && -x "${built_cli}" ]] || return 1
  mv -f "${built_cli}" "${install_prefix}/bin/amflow_cli" || return 1
  ln -sf "${install_prefix}/bin/amflow_cli" "${FEYNALL_BIN}/amflow_cli" || return 1
  if [[ "${KEEP_BUILD}" -ne 1 ]]; then
    rm -rf "${build_dir}"
  fi
  return 0
}

if [[ "${WITH_NOWOLFRAM}" -eq 1 ]]; then
  AMFLOW_CPP_BIN="$(find_amflow_cpp_cli || true)"
  if [[ -n "${AMFLOW_CPP_BIN}" ]]; then
    record_ok "amflow-cpp (already present at ${AMFLOW_CPP_BIN})"
  elif ! has_cmd git; then
    record_fail "amflow-cpp requires git to clone ${AMFLOW_CPP_REPO}"
  elif ! has_cmd cmake; then
    record_fail "amflow-cpp requires cmake (install cmake + C++17 compiler, or run with --profile full)"
  elif ! has_cmd g++ && ! has_cmd clang++ && ! has_cmd c++; then
    record_fail "amflow-cpp requires a C++ compiler (g++ or clang++)"
  else
    echo "==> Building MIT amflow-cpp (amflow_cli) into ${AMFLOW_CPP_DIR}/bin/amflow_cli (${NCPU} threads)..."
    if build_amflow_cpp; then
      record_ok "amflow-cpp (${AMFLOW_CPP_DIR}/bin/amflow_cli; set FEYNALL_AMFLOW_CLI to override)"
    else
      record_fail "amflow-cpp build failed (ensure CMake, C++17, pkg-config, FLINT >= 3, GMP, MPFR and nlohmann-json are available)"
    fi
  fi
  if ! has_cmd kira && [[ ! -x "${FEYNALL_KIRA_EXECUTABLE:-}" ]]; then
    record_skip "amflow-cpp runtime requires Kira (install Kira 2.x/3.x in PATH or set FEYNALL_KIRA_EXECUTABLE)"
  fi
  if ! find_fermat_bin >/dev/null 2>&1; then
    record_skip "Kira 3.1 needs Fermat fer64 (run with --with-extras or set FERMATPATH)"
  fi
  BLADE_CLI_BIN="$(find_blade_cli_bin || true)"
  if [[ -z "${BLADE_CLI_BIN}" ]]; then
    record_skip "optional no-Wolfram Blade CLI (fflowcli) not found at ${BLADE_CLI_DIR}/bin/fflowcli (install external MIT BootLoops-ai/blade if desired)"
  fi
fi

# ------------------------------------------------------------------------------
# 5. Final Fault-Tolerant Summary
# ------------------------------------------------------------------------------
echo "========================================================================"
echo " FeynALL Incremental Setup Summary"
echo "========================================================================"
if [[ ${#SUCCEEDED_STEPS[@]} -gt 0 ]]; then
  echo "  Installed / Built (${#SUCCEEDED_STEPS[@]}):"
  for item in "${SUCCEEDED_STEPS[@]}"; do
    echo "    [OK  ] ${item}"
  done
fi
if [[ ${#SKIPPED_STEPS[@]} -gt 0 ]]; then
  echo "  Skipped / Manual Action (${#SKIPPED_STEPS[@]}):"
  for item in "${SKIPPED_STEPS[@]}"; do
    echo "    [SKIP] ${item}"
  done
fi
if [[ ${#FAILED_STEPS[@]} -gt 0 ]]; then
  echo "  Failed (${#FAILED_STEPS[@]}):"
  for item in "${FAILED_STEPS[@]}"; do
    echo "    [FAIL] ${item}"
  done
fi
echo "------------------------------------------------------------------------"
echo " Next: ask Antigravity / Codex / Claude to run 'env_doctor(mode=\"verify\")'"
echo "       and 'daemon_manage(action=\"start\", daemon=\"polymake\")'."
echo "========================================================================"

if [[ ${#FAILED_STEPS[@]} -gt 0 ]]; then
  exit 1
fi
