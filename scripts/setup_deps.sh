#!/usr/bin/env bash
# ==============================================================================
# FeynALL Smart Incremental Dependency Installer (macOS / Linux / WSL2)
#
# Zero Docker required! Detects everything already installed on the machine
# and ONLY installs missing components.
#
# Usage:
#   ./scripts/setup_deps.sh --dry-run                 # Inspect what is found vs missing
#   ./scripts/setup_deps.sh                           # Interactive incremental install (profile=full)
#   ./scripts/setup_deps.sh --profile minimal --yes   # Only uv + MCP server venv (~95 MB)
#   ./scripts/setup_deps.sh --profile analytic --yes  # Add polymake + Guns160/SubTropica + HyperFLINT
#   ./scripts/setup_deps.sh --profile full --yes      # Full 10x+ stack (+ Guns160/AMFlow desolver)
#   ./scripts/setup_deps.sh --with-wl                 # Also check/install Mathematica packages via wolframscript
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
MCP_DIR="${REPO_ROOT}/plugins/feynall/mcp_server"
ENGINES_DIR="${FEYNALL_ENGINES_DIR:-${HOME}/.feynall/engines}"

PROFILE="full"       # minimal | analytic | full
DRY_RUN=0
ASSUME_YES=0
WITH_WL=0
KEEP_BUILD=0
CHANNEL="feynall-fast" # feynall-fast | upstream

SUBTROPICA_REPO_FAST="https://github.com/Guns160/SubTropica.git"
SUBTROPICA_BRANCH_FAST="feat/feynall-10x-accel"
SUBTROPICA_REPO_UPSTREAM="https://github.com/SubTropica/SubTropica.git"

AMFLOW_REPO_FAST="https://github.com/Guns160/AMFlow.git"
AMFLOW_BRANCH_FAST="feat/feynall-10x-accel"
AMFLOW_REPO_UPSTREAM="https://gitlab.com/multiloop-pku/amflow.git"

usage() {
  cat <<'EOF'
FeynALL Incremental Dependency Installer (macOS / Linux / WSL2 — Zero Docker)

Options:
  --profile <minimal|analytic|full>
        minimal  : uv + feynall-mcp Python environment only (~95 MB)
        analytic : minimal + polymake + SubTropica (HyperFLINT)
        full     : analytic + AMFlow 2.0 C++ desolver deps & binary (default)
  --channel <feynall-fast|upstream>
        Which SubTropica/AMFlow source to install if missing (default: feynall-fast)
  --with-wl     Also invoke scripts/install_wl_packages.wl if wolframscript is found
  --dry-run     Detect installed vs missing components without modifying the system
  --yes, -y     Skip confirmation prompts
  --keep-build  Keep CMake/make intermediate build objects after compiling binaries
  --help, -h    Show this help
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
IS_WSL=0
if [[ "${OS_RAW}" == "Linux" ]] && grep -qiE "(microsoft|wsl)" /proc/version 2>/dev/null; then
  IS_WSL=1
fi

# Ensure Homebrew paths on macOS GUI shells
if [[ "${OS_RAW}" == "Darwin" ]]; then
  for p in /opt/homebrew/bin /opt/homebrew/sbin /usr/local/bin; do
    [[ -d "${p}" ]] && [[ ":${PATH}:" != *":${p}:"* ]] && export PATH="${p}:${PATH}"
  done
fi
for p in "${HOME}/.local/bin" "${HOME}/.cargo/bin"; do
  [[ -d "${p}" ]] && [[ ":${PATH}:" != *":${p}:"* ]] && export PATH="${p}:${PATH}"
done

PKG_MGR="none"
if [[ "${OS_RAW}" == "Darwin" ]] && command -v brew >/dev/null 2>&1; then
  PKG_MGR="brew"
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
# 2. Smart Probe Helpers (Detect Existing Installations First!)
# ------------------------------------------------------------------------------
has_cmd() { command -v "$1" >/dev/null 2>&1; }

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
  for cand in /usr/local/bin/wolframscript /usr/local/Wolfram/Wolfram/*/Executables/wolframscript /usr/local/Wolfram/Mathematica/*/Executables/wolframscript; do
    if [[ -x "${cand}" ]]; then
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
  # Homebrew kegs (e.g. flint, gmp, mpfr, libmpc, yaml-cpp, boost)
  if [[ "${PKG_MGR}" == "brew" ]]; then
    local bp
    bp="$(brew --prefix 2>/dev/null || true)"
    [[ -n "${bp}" && -f "${bp}/include/${hdr}" ]] && return 0
  fi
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

# ------------------------------------------------------------------------------
# 3. Inventory Check — Determine Exact Delta (What is Found vs Missing)
# ------------------------------------------------------------------------------
NEED_UV=0
NEED_MCP_SYNC=0
NEED_POLYMAKE=0
NEED_CMAKE=0
NEED_CXX=0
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
    printf "  [MISSING] polymake         (~350 MB) -> will install via %s\n" "${PKG_MGR}"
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
    if [[ -n "${HF_BIN}" ]]; then
      printf "  [FOUND  ] HyperFLINT bin   (%s)\n" "${HF_BIN}"
    else
      printf "  [MISSING] HyperFLINT bin   (~10 MB final) -> will compile C++17 engine\n"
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
    printf "  [MISSING] mpsolve          (~5 MB) -> will install\n"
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

TOTAL_MISSING=$((
  NEED_UV + NEED_MCP_SYNC + NEED_POLYMAKE + NEED_CMAKE + NEED_CXX +
  NEED_FLINT + NEED_GMP + NEED_MPFR + NEED_MPC + NEED_BOOST +
  NEED_YAMLCPP + NEED_MPSOLVE + NEED_SUBTROPICA_CLONE +
  NEED_HYPERFLINT_BUILD + NEED_AMFLOW_CLONE + NEED_DESOLVER_BUILD
))

echo "------------------------------------------------------------------------"
echo " Summary: ${TOTAL_MISSING} missing component(s) | Estimated incremental disk: ~${EST_MB} MB"
echo "------------------------------------------------------------------------"

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DRY-RUN] No changes were made. Re-run without --dry-run to install missing items."
  exit 0
fi

if [[ "${TOTAL_MISSING}" -eq 0 && "${WITH_WL}" -eq 0 ]]; then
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
# 4. Incremental Installation (ONLY Missing Components)
# ------------------------------------------------------------------------------

# 4a. uv
if [[ "${NEED_UV}" -eq 1 ]]; then
  echo "==> Installing uv..."
  if [[ "${PKG_MGR}" == "brew" ]]; then
    brew install uv
  else
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="${HOME}/.local/bin:${PATH}"
  fi
fi

# 4b. MCP Server Python env
if [[ "${NEED_MCP_SYNC}" -eq 1 ]]; then
  echo "==> Syncing feynall-mcp environment via uv..."
  uv sync --directory "${MCP_DIR}"
fi

# 4c. System packages (ONLY the missing ones!)
SYS_PKGS=()
if [[ "${PKG_MGR}" == "apt" ]]; then
  [[ "${NEED_CXX}" -eq 1 ]] && SYS_PKGS+=(build-essential)
  [[ "${NEED_CMAKE}" -eq 1 ]] && SYS_PKGS+=(cmake ninja-build)
  [[ "${NEED_POLYMAKE}" -eq 1 ]] && SYS_PKGS+=(polymake)
  [[ "${NEED_GMP}" -eq 1 ]] && SYS_PKGS+=(libgmp-dev)
  [[ "${NEED_MPFR}" -eq 1 ]] && SYS_PKGS+=(libmpfr-dev)
  [[ "${NEED_FLINT}" -eq 1 ]] && SYS_PKGS+=(libflint-dev)
  [[ "${NEED_MPC}" -eq 1 ]] && SYS_PKGS+=(libmpc-dev)
  [[ "${NEED_BOOST}" -eq 1 ]] && SYS_PKGS+=(libboost-dev)
  [[ "${NEED_YAMLCPP}" -eq 1 ]] && SYS_PKGS+=(libyaml-cpp-dev)
  [[ "${NEED_MPSOLVE}" -eq 1 ]] && SYS_PKGS+=(mpsolve)
  if [[ ${#SYS_PKGS[@]} -gt 0 ]]; then
    echo "==> Installing missing apt packages: ${SYS_PKGS[*]}"
    sudo apt-get update -qq
    sudo apt-get install -y "${SYS_PKGS[@]}"
  fi
elif [[ "${PKG_MGR}" == "brew" ]]; then
  [[ "${NEED_CMAKE}" -eq 1 ]] && SYS_PKGS+=(cmake ninja)
  [[ "${NEED_POLYMAKE}" -eq 1 ]] && SYS_PKGS+=(polymake)
  [[ "${NEED_GMP}" -eq 1 ]] && SYS_PKGS+=(gmp)
  [[ "${NEED_MPFR}" -eq 1 ]] && SYS_PKGS+=(mpfr)
  [[ "${NEED_FLINT}" -eq 1 ]] && SYS_PKGS+=(flint)
  [[ "${NEED_MPC}" -eq 1 ]] && SYS_PKGS+=(libmpc)
  [[ "${NEED_BOOST}" -eq 1 ]] && SYS_PKGS+=(boost)
  [[ "${NEED_YAMLCPP}" -eq 1 ]] && SYS_PKGS+=(yaml-cpp)
  [[ "${NEED_MPSOLVE}" -eq 1 ]] && SYS_PKGS+=(mpsolve)
  if [[ ${#SYS_PKGS[@]} -gt 0 ]]; then
    echo "==> Installing missing Homebrew packages: ${SYS_PKGS[*]}"
    brew install "${SYS_PKGS[@]}"
  fi
elif [[ "${PKG_MGR}" == "dnf" ]]; then
  [[ "${NEED_CXX}" -eq 1 ]] && SYS_PKGS+=(gcc-c++ make)
  [[ "${NEED_CMAKE}" -eq 1 ]] && SYS_PKGS+=(cmake ninja-build)
  [[ "${NEED_POLYMAKE}" -eq 1 ]] && SYS_PKGS+=(polymake)
  [[ "${NEED_GMP}" -eq 1 ]] && SYS_PKGS+=(gmp-devel)
  [[ "${NEED_MPFR}" -eq 1 ]] && SYS_PKGS+=(mpfr-devel)
  [[ "${NEED_FLINT}" -eq 1 ]] && SYS_PKGS+=(flint-devel)
  [[ "${NEED_MPC}" -eq 1 ]] && SYS_PKGS+=(libmpc-devel)
  [[ "${NEED_BOOST}" -eq 1 ]] && SYS_PKGS+=(boost-devel)
  [[ "${NEED_YAMLCPP}" -eq 1 ]] && SYS_PKGS+=(yaml-cpp-devel)
  [[ "${NEED_MPSOLVE}" -eq 1 ]] && SYS_PKGS+=(mpsolve)
  if [[ ${#SYS_PKGS[@]} -gt 0 ]]; then
    echo "==> Installing missing dnf packages: ${SYS_PKGS[*]}"
    sudo dnf install -y "${SYS_PKGS[@]}"
  fi
elif [[ "${PKG_MGR}" == "pacman" ]]; then
  [[ "${NEED_CXX}" -eq 1 ]] && SYS_PKGS+=(base-devel)
  [[ "${NEED_CMAKE}" -eq 1 ]] && SYS_PKGS+=(cmake ninja)
  [[ "${NEED_POLYMAKE}" -eq 1 ]] && SYS_PKGS+=(polymake)
  [[ "${NEED_GMP}" -eq 1 ]] && SYS_PKGS+=(gmp)
  [[ "${NEED_MPFR}" -eq 1 ]] && SYS_PKGS+=(mpfr)
  [[ "${NEED_FLINT}" -eq 1 ]] && SYS_PKGS+=(flint)
  [[ "${NEED_MPC}" -eq 1 ]] && SYS_PKGS+=(libmpc)
  [[ "${NEED_BOOST}" -eq 1 ]] && SYS_PKGS+=(boost)
  [[ "${NEED_YAMLCPP}" -eq 1 ]] && SYS_PKGS+=(yaml-cpp)
  [[ "${NEED_MPSOLVE}" -eq 1 ]] && SYS_PKGS+=(mpsolve)
  if [[ ${#SYS_PKGS[@]} -gt 0 ]]; then
    echo "==> Installing missing pacman packages: ${SYS_PKGS[*]}"
    sudo pacman -S --needed --noconfirm "${SYS_PKGS[@]}"
  fi
elif [[ $((NEED_POLYMAKE + NEED_CXX + NEED_CMAKE + NEED_GMP + NEED_MPFR + NEED_FLINT + NEED_MPC + NEED_BOOST + NEED_YAMLCPP + NEED_MPSOLVE)) -gt 0 ]]; then
  echo "WARNING: No supported system package manager detected. Please install missing native C++/polymake dependencies manually." >&2
fi

# 4d. SubTropica clone & HyperFLINT build
if [[ "${NEED_SUBTROPICA_CLONE}" -eq 1 ]]; then
  mkdir -p "$(dirname "${ST_DIR}")"
  if [[ "${CHANNEL}" == "feynall-fast" ]]; then
    echo "==> Cloning Guns160/SubTropica (${SUBTROPICA_BRANCH_FAST}) -> ${ST_DIR}"
    git clone --depth 1 --branch "${SUBTROPICA_BRANCH_FAST}" "${SUBTROPICA_REPO_FAST}" "${ST_DIR}"
  else
    echo "==> Cloning upstream SubTropica -> ${ST_DIR}"
    git clone --depth 1 "${SUBTROPICA_REPO_UPSTREAM}" "${ST_DIR}"
  fi
fi

if [[ "${NEED_HYPERFLINT_BUILD}" -eq 1 && -d "${ST_DIR}/HyperFLINT" ]]; then
  echo "==> Building HyperFLINT C++17 analytic engine (${NCPU} threads)..."
  cmake -S "${ST_DIR}/HyperFLINT" -B "${ST_DIR}/HyperFLINT/build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DHF_BUILD_TESTS=OFF
  cmake --build "${ST_DIR}/HyperFLINT/build" --target hyperflint -j "${NCPU}"
  mkdir -p "${ST_DIR}/HyperFLINT/bin" "${HOME}/.feynall/bin"
  cp "${ST_DIR}/HyperFLINT/build/hyperflint" "${ST_DIR}/HyperFLINT/bin/hyperflint"
  ln -sf "${ST_DIR}/HyperFLINT/bin/hyperflint" "${HOME}/.feynall/bin/hyperflint"
  if [[ "${KEEP_BUILD}" -ne 1 ]]; then
    echo "==> Cleaning intermediate HyperFLINT build objects (saving ~50 MB)..."
    rm -rf "${ST_DIR}/HyperFLINT/build"
  fi
fi

# 4e. AMFlow clone & desolver build
if [[ "${NEED_AMFLOW_CLONE}" -eq 1 ]]; then
  mkdir -p "$(dirname "${AMF_DIR}")"
  if [[ "${CHANNEL}" == "feynall-fast" ]]; then
    echo "==> Cloning Guns160/AMFlow (${AMFLOW_BRANCH_FAST}) -> ${AMF_DIR}"
    git clone --depth 1 --branch "${AMFLOW_BRANCH_FAST}" "${AMFLOW_REPO_FAST}" "${AMF_DIR}"
  else
    echo "==> Cloning upstream AMFlow -> ${AMF_DIR}"
    git clone --depth 1 "${AMFLOW_REPO_UPSTREAM}" "${AMF_DIR}"
  fi
fi

if [[ "${NEED_DESOLVER_BUILD}" -eq 1 && -d "${AMF_DIR}/diffeq_solver" ]]; then
  echo "==> Building AMFlow 2.0 C++ desolver (${NCPU} threads, OPENMP=yes)..."
  make -C "${AMF_DIR}/diffeq_solver" desolver OPENMP=yes -j "${NCPU}"
  mkdir -p "${HOME}/.feynall/bin"
  ln -sf "${AMF_DIR}/diffeq_solver/desolver" "${HOME}/.feynall/bin/desolver"
  if [[ "${KEEP_BUILD}" -ne 1 ]]; then
    rm -rf "${AMF_DIR}/diffeq_solver/obj"
  fi
fi

# 4f. Optional Wolfram Language packages (FeynCalc / FeynArts / FeynHelpers / FeynRules / SubTropica / AMFlow)
if [[ "${WITH_WL}" -eq 1 ]]; then
  if [[ -n "${WOLFRAM_BIN}" ]]; then
    echo "==> Checking/installing missing Mathematica packages via install_wl_packages.wl..."
    "${WOLFRAM_BIN}" -file "${SCRIPT_DIR}/install_wl_packages.wl"
  else
    echo "WARNING: --with-wl requested but wolframscript was not found locally; skipping WL package check."
  fi
fi

echo "========================================================================"
echo " FeynALL incremental setup complete!"
echo " Next: ask Antigravity / Codex / Claude to run 'env_doctor(mode=\"verify\")'"
echo "       and 'daemon_manage(action=\"start\", daemon=\"polymake\")'."
echo "========================================================================"
