#!/usr/bin/env bash
# ==============================================================================
# FeynALL macOS Patched Source Builder for polymake 4.15
#
# Why this script exists (GitHub Issue #1):
#   - polymake is not in Homebrew core, and apaffenholz/homebrew-polymake is
#     disabled on macOS >= 26 (Tahoe / macOS 27).
#   - polymake 4.15 fails to compile with Apple Clang 21 / libc++ 21 at three
#     places (operations.h:1527, PuiseuxFraction.h:239, perl/wrappers.h:1380).
#   - Building with Homebrew GCC (g++-14/15/16) or Homebrew llvm@19 avoids all
#     three Clang 21 incompatibilities. For Homebrew GCC on macOS, this script
#     automatically patches support/configure.pl to rewrite Apple-only
#     `-iwithsysroot` / `-arch` flags in Perl's ccopts/ccflags and passes
#     `-Wno-error=incompatible-pointer-types` for bundled lrs under GCC 14+.
#
# Usage:
#   ./scripts/build_polymake_macos.sh --dry-run
#   ./scripts/build_polymake_macos.sh --prefix "$HOME/.local" --yes
#   ./scripts/build_polymake_macos.sh --compiler gcc --prefix "$HOME/.local"
#   ./scripts/build_polymake_macos.sh --compiler llvm@19 --prefix "$HOME/.local"
# ==============================================================================

set -euo pipefail

POLYMAKE_VERSION="4.15"
POLYMAKE_TAG="V${POLYMAKE_VERSION}"
POLYMAKE_TARBALL_URL="https://github.com/polymake/polymake/archive/refs/tags/${POLYMAKE_TAG}.tar.gz"

PREFIX="${HOME}/.local"
COMPILER_CHOICE="auto"  # auto | llvm@19 | gcc
SRC_BASE="${FEYNALL_SRC_DIR:-${HOME}/.feynall/src}"
DRY_RUN=0
ASSUME_YES=0
KEEP_BUILD=0
JOBS="$(sysctl -n hw.ncpu 2>/dev/null || nproc 2>/dev/null || echo 4)"

usage() {
  cat <<'EOF'
FeynALL macOS Patched Source Builder for polymake 4.15

Options:
  --prefix <dir>               Install prefix (default: ~/.local)
  --compiler <auto|gcc|llvm@19>
                               Compiler toolchain to use (default: auto; prefers
                               Homebrew llvm@19 if already installed, else Homebrew gcc)
  --jobs <N>                   Parallel ninja/make jobs (default: CPU count)
  --dry-run                    Inspect toolchain, SDK, and flags without building
  --keep-build                 Keep extracted source & build tree after install
  --yes, -y                    Non-interactive mode (auto-install missing brew deps)
  --help, -h                   Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --prefix)
      PREFIX="${2:-}"
      shift 2
      ;;
    --compiler)
      COMPILER_CHOICE="${2:-}"
      shift 2
      ;;
    --jobs|-j)
      JOBS="${2:-}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --keep-build)
      KEEP_BUILD=1
      shift
      ;;
    --yes|-y)
      ASSUME_YES=1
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

case "${COMPILER_CHOICE}" in
  auto|gcc|llvm@19) ;;
  *)
    echo "Invalid --compiler '${COMPILER_CHOICE}' (expected auto|gcc|llvm@19)" >&2
    exit 2
    ;;
esac

OS_RAW="$(uname -s)"
ARCH_RAW="$(uname -m)"
if [[ "${OS_RAW}" != "Darwin" ]]; then
  echo "INFO: build_polymake_macos.sh targets macOS (current OS=${OS_RAW})."
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[DRY-RUN] On Linux, install polymake via your package manager (apt/dnf/pacman)."
    exit 0
  fi
  echo "On Linux, install polymake directly with: sudo apt-get install -y polymake" >&2
  exit 1
fi

for p in /opt/homebrew/bin /opt/homebrew/sbin /usr/local/bin "${HOME}/.local/bin"; do
  [[ -d "${p}" ]] && [[ ":${PATH}:" != *":${p}:"* ]] && export PATH="${p}:${PATH}"
done

if ! command -v brew >/dev/null 2>&1; then
  echo "ERROR: Homebrew is required on macOS for gmp/mpfr/boost/flint/ninja and gcc or llvm@19." >&2
  exit 1
fi

BREW_PREFIX="$(brew --prefix)"
MACOS_SDK="$(xcrun --show-sdk-path 2>/dev/null || true)"
MACOS_VER="$(sw_vers -productVersion 2>/dev/null || echo unknown)"

find_brew_gcc() {
  local v
  for v in 17 16 15 14 13 12; do
    if [[ -x "${BREW_PREFIX}/bin/g++-${v}" && -x "${BREW_PREFIX}/bin/gcc-${v}" ]]; then
      echo "${v}"
      return 0
    fi
  done
  return 1
}

find_brew_llvm19() {
  local p
  p="$(brew --prefix llvm@19 2>/dev/null || true)"
  if [[ -n "${p}" && -x "${p}/bin/clang++" && -x "${p}/bin/clang" ]]; then
    echo "${p}"
    return 0
  fi
  return 1
}

SELECTED_MODE=""
LLVM19_PREFIX=""
GCC_VER=""

if [[ "${COMPILER_CHOICE}" == "llvm@19" ]]; then
  LLVM19_PREFIX="$(find_brew_llvm19 || true)"
  SELECTED_MODE="llvm@19"
elif [[ "${COMPILER_CHOICE}" == "gcc" ]]; then
  GCC_VER="$(find_brew_gcc || true)"
  SELECTED_MODE="gcc"
else
  # auto: prefer already-installed llvm@19, else already-installed Homebrew gcc, else default to gcc
  LLVM19_PREFIX="$(find_brew_llvm19 || true)"
  if [[ -n "${LLVM19_PREFIX}" ]]; then
    SELECTED_MODE="llvm@19"
  else
    GCC_VER="$(find_brew_gcc || true)"
    SELECTED_MODE="gcc"
  fi
fi

# polymake 4.15 supports Perl < 5.44; Homebrew Perl 5.44+ is rejected by ./configure.
# Prefer macOS system /usr/bin/perl (5.34) whenever PATH's perl is >= 5.44.
POLYMAKE_PERL="$(command -v perl)"
if ! "${POLYMAKE_PERL}" -e 'exit($] < 5.044 ? 0 : 1)' 2>/dev/null; then
  if [[ -x /usr/bin/perl ]] && /usr/bin/perl -e 'exit($] < 5.044 ? 0 : 1)' 2>/dev/null; then
    POLYMAKE_PERL="/usr/bin/perl"
  fi
fi
PERL_LOCAL_LIB="${HOME}/.feynall/perl5"
if [[ -d "${PERL_LOCAL_LIB}/lib/perl5" ]]; then
  export PERL5LIB="${PERL_LOCAL_LIB}/lib/perl5${PERL5LIB:+:${PERL5LIB}}"
fi

echo "========================================================================"
echo " FeynALL macOS polymake ${POLYMAKE_VERSION} Builder"
echo " macOS=${MACOS_VER} Arch=${ARCH_RAW} Brew=${BREW_PREFIX}"
echo " SDK=${MACOS_SDK:-<none>} Prefix=${PREFIX} Compiler=${SELECTED_MODE} Perl=${POLYMAKE_PERL}"
echo "========================================================================"

MISSING_BREW=()
for formula in ninja gmp mpfr boost flint; do
  if ! brew list --formula "${formula}" >/dev/null 2>&1; then
    MISSING_BREW+=("${formula}")
  fi
done
if [[ "${SELECTED_MODE}" == "llvm@19" && -z "${LLVM19_PREFIX}" ]]; then
  MISSING_BREW+=(llvm@19)
elif [[ "${SELECTED_MODE}" == "gcc" && -z "${GCC_VER}" ]]; then
  MISSING_BREW+=(gcc)
fi

MISSING_PERL=()
for mod in JSON XML::Writer XML::LibXML; do
  if ! "${POLYMAKE_PERL}" -M"${mod}" -e 1 >/dev/null 2>&1; then
    MISSING_PERL+=("${mod}")
  fi
done

if [[ ${#MISSING_BREW[@]} -gt 0 ]]; then
  echo "  [MISSING] Homebrew packages : ${MISSING_BREW[*]}"
else
  echo "  [FOUND  ] Homebrew packages : ninja gmp mpfr boost flint + ${SELECTED_MODE}"
fi
if [[ ${#MISSING_PERL[@]} -gt 0 ]]; then
  echo "  [MISSING] Perl modules      : ${MISSING_PERL[*]}"
else
  echo "  [FOUND  ] Perl modules      : JSON XML::Writer XML::LibXML"
fi

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DRY-RUN] Would download polymake ${POLYMAKE_TAG}, patch support/configure.pl for macOS GCC/Perl,"
  echo "          configure minimal SubTropica-ready polytope+fan+cdd+lrs+flint build, compile (-j${JOBS}),"
  echo "          and install into ${PREFIX}/bin/polymake + symlink ~/.feynall/bin/polymake."
  exit 0
fi

# Install missing Homebrew dependencies safely (never trigger cleanup of unrelated kegs!)
if [[ ${#MISSING_BREW[@]} -gt 0 ]]; then
  if [[ "${ASSUME_YES}" -ne 1 ]]; then
    read -r -p "Install missing Homebrew packages (${MISSING_BREW[*]})? [y/N] " reply
    case "${reply}" in
      y|Y|yes|YES) ;;
      *)
        echo "Aborted. Install manually with: HOMEBREW_NO_INSTALL_CLEANUP=1 brew install ${MISSING_BREW[*]}" >&2
        exit 1
        ;;
    esac
  fi
  for pkg in "${MISSING_BREW[@]}"; do
    echo "==> Installing Homebrew package: ${pkg}"
    HOMEBREW_NO_INSTALL_CLEANUP=1 HOMEBREW_NO_AUTO_UPDATE=1 brew install "${pkg}"
  done
  if [[ "${SELECTED_MODE}" == "llvm@19" ]]; then
    LLVM19_PREFIX="$(find_brew_llvm19)"
  else
    GCC_VER="$(find_brew_gcc)"
  fi
fi

# Install missing Perl modules locally via cpanminus targeting POLYMAKE_PERL.
# Avoid `brew install cpanminus` when possible because Homebrew pulls Perl 5.44+,
# which polymake 4.15 rejects; fatpacked cpanm runs cleanly under macOS /usr/bin/perl.
if [[ ${#MISSING_PERL[@]} -gt 0 ]]; then
  echo "==> Missing Perl modules required by polymake (${POLYMAKE_PERL}): ${MISSING_PERL[*]}"
  mkdir -p "${PERL_LOCAL_LIB}" "${SRC_BASE}"
  CPANM_SCRIPT="${SRC_BASE}/cpanm"
  if [[ ! -s "${CPANM_SCRIPT}" ]]; then
    echo "==> Fetching standalone cpanm for ${POLYMAKE_PERL}..."
    curl -fsSL "https://cpanmin.us" -o "${CPANM_SCRIPT}" || true
  fi
  if [[ -s "${CPANM_SCRIPT}" ]]; then
    echo "==> Installing Perl modules into ${PERL_LOCAL_LIB} via ${POLYMAKE_PERL}..."
    "${POLYMAKE_PERL}" "${CPANM_SCRIPT}" --local-lib="${PERL_LOCAL_LIB}" --notest "${MISSING_PERL[@]}"
    export PERL5LIB="${PERL_LOCAL_LIB}/lib/perl5${PERL5LIB:+:${PERL5LIB}}"
  elif command -v cpanm >/dev/null 2>&1; then
    echo "==> Installing Perl modules into ${PERL_LOCAL_LIB} via system cpanm..."
    "${POLYMAKE_PERL}" "$(command -v cpanm)" --local-lib="${PERL_LOCAL_LIB}" --notest "${MISSING_PERL[@]}"
    export PERL5LIB="${PERL_LOCAL_LIB}/lib/perl5${PERL5LIB:+:${PERL5LIB}}"
  else
    echo "ERROR: Please install Perl modules (${MISSING_PERL[*]}) for ${POLYMAKE_PERL} and retry." >&2
    exit 1
  fi
fi

# Download and extract polymake 4.15
mkdir -p "${SRC_BASE}"
TARBALL="${SRC_BASE}/polymake-${POLYMAKE_VERSION}.tar.gz"
SRC_DIR="${SRC_BASE}/polymake-${POLYMAKE_VERSION}"

if [[ ! -f "${SRC_DIR}/configure" ]]; then
  echo "==> Downloading polymake ${POLYMAKE_TAG} from GitHub..."
  curl -fsSL "${POLYMAKE_TARBALL_URL}" -o "${TARBALL}"
  rm -rf "${SRC_DIR}"
  mkdir -p "${SRC_DIR}"
  tar xzf "${TARBALL}" --strip-components=1 -C "${SRC_DIR}"
fi

# Patch support/configure.pl deterministically for Homebrew GCC on macOS (Issue #1 items 5d-5e)
echo "==> Applying macOS GCC/Perl compatibility patches to support/configure.pl..."
python3 - "${SRC_DIR}/support/configure.pl" <<'PYEOF'
import pathlib, sys

p = pathlib.Path(sys.argv[1])
text = p.read_text(encoding="utf-8")

marker = "# FEYNALL_MACOS_GCC_PATCH"
if marker not in text:
    # 1. Homebrew GCC defines __APPLE__ too, but rejects Apple's `-arch arm64` flag.
    old_arch = "$NeedsArchFlag=defined($1);"
    new_arch = f"{marker}\n      $NeedsArchFlag=0;"
    assert old_arch in text, "Expected $NeedsArchFlag=defined($1); in support/configure.pl"
    text = text.replace(old_arch, new_arch, 1)

    # 2. Sanitize Apple-Clang-only `-iwithsysroot`, `-arch`, and `-Wno-compound-token-split-by-macro`
    #    from ExtUtils::Embed::ccopts()/ldopts() when building with Homebrew GCC on Darwin.
    old_embed = (
        "   chomp(my $perlcflags = ExtUtils::Embed::ccopts());\n"
        "   chomp(my $perlldflags = ExtUtils::Embed::ldopts());"
    )
    new_embed = (
        "   chomp(my $perlcflags = ExtUtils::Embed::ccopts());\n"
        "   chomp(my $perlldflags = ExtUtils::Embed::ldopts());\n"
        "   my $feynall_macos_sdk = '';\n"
        "   if ($^O eq 'darwin' && defined($GCCversion)) {\n"
        "      chomp($feynall_macos_sdk = `xcrun --show-sdk-path 2>/dev/null`);\n"
        "      for ($perlcflags, $perlldflags) {\n"
        "         if ($feynall_macos_sdk ne '') {\n"
        "            s/-iwithsysroot\\s+(\\/\\S+)/-I$feynall_macos_sdk$1/g;\n"
        "         }\n"
        "         s/(?:^|\\s+)-arch\\s+\\S+//g;\n"
        "         s/(?:^|\\s+)-Wno-compound-token-split-by-macro//g;\n"
        "      }\n"
        "   }"
    )
    assert old_embed in text, "Expected ExtUtils::Embed block in support/configure.pl"
    text = text.replace(old_embed, new_embed, 1)

    # 3. Fix $includePerlCore and $Config::Config{ccflags} in generated build config for GCC on Darwin.
    old_core = '   my $includePerlCore = defined($XcodeVersion) && v_cmp($XcodeVersion, "10.0") >= 0 && $Config::Config{perlpath} eq "/usr/bin/perl" ? "-iwithsysroot " : "-I";'
    new_core = (
        '   my $feynall_sdk_conf = "";\n'
        '   if ($^O eq "darwin" && defined($GCCversion)) { chomp($feynall_sdk_conf = `xcrun --show-sdk-path 2>/dev/null`); }\n'
        '   my $includePerlCore = (defined($XcodeVersion) && defined($CLANGversion) && v_cmp($XcodeVersion, "10.0") >= 0 && $Config::Config{perlpath} eq "/usr/bin/perl")\n'
        '      ? "-iwithsysroot "\n'
        '      : (($^O eq "darwin" && defined($GCCversion) && $Config::Config{perlpath} eq "/usr/bin/perl" && $feynall_sdk_conf ne "") ? "-I$feynall_sdk_conf" : "-I");\n'
        '   my $feynall_ccflags = $Config::Config{ccflags};\n'
        '   if ($^O eq "darwin" && defined($GCCversion)) {\n'
        '      if ($feynall_sdk_conf ne "") { $feynall_ccflags =~ s/-iwithsysroot\\s+(\\/\\S+)/-I$feynall_sdk_conf$1/g; }\n'
        '      $feynall_ccflags =~ s/(?:^|\\s+)-arch\\s+\\S+//g;\n'
        '      $feynall_ccflags =~ s/(?:^|\\s+)-Wno-compound-token-split-by-macro//g;\n'
        '   }'
    )
    assert old_core in text, "Expected $includePerlCore line in support/configure.pl"
    text = text.replace(old_core, new_core, 1)

    old_glue = "CXXglueFLAGS=$includePerlCore$Config::Config{archlibexp}/CORE $Config::Config{ccflags} $perlextraflags -DPerlVersion=$PerlVersion $no_warn"
    new_glue = "CXXglueFLAGS=$includePerlCore$Config::Config{archlibexp}/CORE $feynall_ccflags $perlextraflags -DPerlVersion=$PerlVersion $no_warn"
    assert old_glue in text, "Expected CXXglueFLAGS line in support/configure.pl"
    text = text.replace(old_glue, new_glue, 1)

    p.write_text(text, encoding="utf-8")
    print("Patched support/configure.pl successfully.")
else:
    print("support/configure.pl already patched.")
PYEOF

# Configure minimal SubTropica-complete polymake (polytope + fan + cdd + lrs + flint)
CONFIGURE_ARGS=(
  --prefix="${PREFIX}"
  --with-brew="${BREW_PREFIX}"
  --with-gmp="${BREW_PREFIX}"
  --with-mpfr="${BREW_PREFIX}"
  --with-boost="${BREW_PREFIX}"
  --without-java
  --without-javaview
  --without-jreality
  --without-singular
  --without-scip
  --without-soplex
  --without-polydb
  --without-ppl
  --without-bliss
  --without-nauty
  --without-sympol
  --without-libnormaliz
)

pushd "${SRC_DIR}" >/dev/null
if [[ "${SELECTED_MODE}" == "llvm@19" ]]; then
  echo "==> Configuring polymake ${POLYMAKE_VERSION} with Homebrew llvm@19 (${LLVM19_PREFIX}) and ${POLYMAKE_PERL}..."
  ./configure "${CONFIGURE_ARGS[@]}" \
    PERL="${POLYMAKE_PERL}" \
    --with-toolchain="${LLVM19_PREFIX}" \
    CPPFLAGS="-I${BREW_PREFIX}/include" \
    LDFLAGS="-L${BREW_PREFIX}/lib"
else
  echo "==> Configuring polymake ${POLYMAKE_VERSION} with Homebrew GCC ${GCC_VER} and ${POLYMAKE_PERL}..."
  ./configure "${CONFIGURE_ARGS[@]}" \
    PERL="${POLYMAKE_PERL}" \
    CC="${BREW_PREFIX}/bin/gcc-${GCC_VER}" \
    CXX="${BREW_PREFIX}/bin/g++-${GCC_VER}" \
    CFLAGS="-Wno-error=incompatible-pointer-types -I${BREW_PREFIX}/include" \
    CXXFLAGS="-Wno-error=incompatible-pointer-types -I${BREW_PREFIX}/include" \
    LDFLAGS="-L${BREW_PREFIX}/lib"
fi

echo "==> Building polymake ${POLYMAKE_VERSION} with ninja (-j${JOBS})..."
ninja -C build/Opt -j "${JOBS}"
echo "==> Installing polymake into ${PREFIX}..."
ninja -C build/Opt install
popd >/dev/null

# Wrap/symlink in ~/.feynall/bin/polymake (preserving PERL5LIB if local cpanm libs were used)
mkdir -p "${HOME}/.feynall/bin"
if [[ -d "${HOME}/.feynall/perl5/lib/perl5" ]]; then
  cat > "${HOME}/.feynall/bin/polymake" <<EOF
#!/usr/bin/env bash
export PERL5LIB="${HOME}/.feynall/perl5/lib/perl5\${PERL5LIB:+:\${PERL5LIB}}"
exec "${PREFIX}/bin/polymake" "\$@"
EOF
  chmod +x "${HOME}/.feynall/bin/polymake"
else
  ln -sf "${PREFIX}/bin/polymake" "${HOME}/.feynall/bin/polymake"
fi

if [[ "${KEEP_BUILD}" -ne 1 ]]; then
  echo "==> Cleaning temporary polymake build tree (pass --keep-build to keep)..."
  rm -rf "${SRC_DIR}" "${TARBALL}"
fi

echo "==> Smoke-testing installed polymake..."
"${HOME}/.feynall/bin/polymake" --version
echo "========================================================================"
echo " polymake ${POLYMAKE_VERSION} installed successfully!"
echo " Binary: ${PREFIX}/bin/polymake (wrapper/symlink: ${HOME}/.feynall/bin/polymake)"
echo "========================================================================"
