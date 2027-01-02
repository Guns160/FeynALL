#!/usr/bin/env bash
# Shared by setup_deps.sh and the isolated SubTropica repair. When invoked
# directly, build only the specified source tree and leave user CLI links alone.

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

subtropica_version() {
  sed -nE 's/^\$SubTropicaVersion[[:space:]]*=[[:space:]]*"([0-9]+\.[0-9]+\.[0-9]+)".*/\1/p' "$1/SubTropica.wl"
}

# Staged repairs must never execute unverified code from a second download.
# Keep both FLINT's build tree and its static archive in the temporary stage.
build_staged_flint() (
  local dest="$1" source_root
  source_root="$(dirname "${dest}")/flint-source"
  mkdir -p "${source_root}" && cd "${source_root}" || return 1
  curl --proto '=https' --proto-redir '=https' --fail --location --silent --show-error \
    --retry 2 --max-time 300 -o flint.tar.gz \
    https://github.com/flintlib/flint/releases/download/v3.4.0/flint-3.4.0.tar.gz || return 1
  echo '9497679804dead926e3affeb8d4c58739d1c7684d60c2c12827550d28e454a33  flint.tar.gz' | shasum -a 256 -c - || return 1
  tar -xzf flint.tar.gz && cd flint-3.4.0 || return 1
  ./configure --prefix="${dest}" --enable-static --disable-shared --with-gmp="${BREW_PREFIX}" \
    --with-mpfr="${BREW_PREFIX}" CFLAGS="-O2 -fvisibility=hidden" || return 1
  make -j"${NCPU}" WANT_LTO=1 && make install WANT_LTO=1
)

build_hyperflint() {
  local publish_bin="${1:-}"
  local hf_dir="${ST_DIR}/HyperFLINT"
  local hf_build="${hf_dir}/build-release"
  local cmake_args=(-S "${hf_dir}" -B "${hf_build}" -DCMAKE_BUILD_TYPE=Release -DHF_BUILD_VARIANT=build-release)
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
        if [[ -f "${cand}" ]] && ! head -c 64 "${cand}" | grep -aq '^version https://git-lfs.github.com/spec/v1'; then
          static_flint="${cand}"
          break
        fi
      done
      if [[ -z "${static_flint}" && -n "${FEYNALL_HF_STAGE_DIR:-}" ]]; then
        build_staged_flint "${FEYNALL_HF_STAGE_DIR}/static" || return 1
        static_flint="${FEYNALL_HF_STAGE_DIR}/static/lib/libflint.a"
      elif [[ -z "${static_flint}" && -f "${hf_dir}/scripts/build_static_flint.sh" ]]; then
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

  mkdir -p "${hf_dir}/bin" || return 1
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
  # Like the paired library, keep just one copy after moving the checkout.
  ln -sfn "../build-release/${built_cli##*/}" "${hf_dir}/bin/hyperflint" || return 1
  if [[ -n "${publish_bin}" ]]; then
    mkdir -p "${publish_bin}" || return 1
    ln -sf "${hf_dir}/bin/hyperflint" "${publish_bin}/hyperflint" || return 1
  fi

  # Keep final binary + LibraryLink dylib in build-release/ (auto-discovered by SubTropica.wl),
  # removing only large intermediate object trees unless --keep-build is set.
  if [[ "${KEEP_BUILD}" != 1 ]]; then
    echo "==> Cleaning intermediate HyperFLINT build objects (preserving build-release/hyperflint & dylib)..."
    rm -rf "${hf_build}/CMakeFiles" "${hf_build}"/libhyperflint*.a "${hf_build}/_deps"
  fi
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  set -euo pipefail
  ST_DIR="${1:?usage: build_hyperflint.sh /path/to/SubTropica}"
  OS_RAW="$(uname -s)"
  ARCH_RAW="$(uname -m)"
  WOLFRAM_INC="$(find_wolfram_include_dir || true)"
  if [[ ! -f "${ST_DIR}/HyperFLINT/CMakeLists.txt" || -z "${WOLFRAM_INC}" ]]; then
    echo "HyperFLINT requires a SubTropica source checkout and WolframLibrary.h." >&2
    exit 1
  fi
  REBUILD_HYPERFLINT=1
  # A standalone CI build can run upstream CTests in the same build tree.
  KEEP_BUILD="${FEYNALL_KEEP_HYPERFLINT_BUILD:-0}"
  NCPU=2
  if [[ "${OS_RAW}" == "Darwin" ]]; then
    export PATH="${PATH}:/opt/homebrew/bin:/usr/local/bin"
    BREW_PREFIX="$(brew --prefix)"
    NCPU="$(sysctl -n hw.ncpu 2>/dev/null || echo 2)"
  elif command -v nproc >/dev/null 2>&1; then
    NCPU="$(nproc)"
  fi
  if [[ -n "${FEYNALL_HF_JOBS:-}" && "${FEYNALL_HF_JOBS}" =~ ^[1-9][0-9]*$ ]]; then
    NCPU="${FEYNALL_HF_JOBS}"
  fi
  build_hyperflint || exit 1
fi
