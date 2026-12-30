#!/usr/bin/env bash
# Local-only Linux installation of pinned FiniteFlow + Blade for FeynALL.
# Keep the entire generated directory: RPATHs and Blade/install.m are bound to it.
set -euo pipefail

[[ $(uname -s) == Linux ]] || { printf '%s\n' 'Requires Linux.' >&2; exit 1; }
case "$(uname -m)" in
    x86_64)  wl_sysid="Linux-x86-64" ;;
    aarch64) wl_sysid="Linux-ARM64" ;;
    *) printf 'Unsupported Linux architecture: %s\n' "$(uname -m)" >&2; exit 1 ;;
esac

for cmd in gcc g++ cmake make git; do
    command -v "$cmd" >/dev/null 2>&1 || { printf 'Missing build tool: %s\n' "$cmd" >&2; exit 1; }
done

is_wolfram_root() {
    local d=$1
    [[ -n $d && -f "$d/SystemFiles/IncludeFiles/C/WolframLibrary.h" ]]
}

detect_wolfram_root() {
    local cand bin dir
    for cand in "${WOLFRAM_ROOT:-}" "${WOLFRAM_APP:-}" "${WOLFRAM_INSTALLATION_DIR:-}"; do
        if is_wolfram_root "$cand"; then
            printf '%s\n' "$cand"
            return 0
        fi
    done

    local -a bins=()
    [[ -n ${WOLFRAMSCRIPT_KERNELPATH:-} ]] && bins+=("$WOLFRAMSCRIPT_KERNELPATH")
    for cmd in WolframKernel MathKernel wolframscript; do
        if bin=$(command -v "$cmd" 2>/dev/null); then
            bins+=("$bin")
        fi
    done
    for bin in "${bins[@]}"; do
        [[ -e $bin ]] || continue
        dir=$(dirname "$(readlink -f "$bin")")
        while [[ $dir != / && $dir != . ]]; do
            if is_wolfram_root "$dir"; then
                printf '%s\n' "$dir"
                return 0
            fi
            dir=$(dirname "$dir")
        done
    done

    local -a globs=(
        "$HOME"/wolfram/WolframEngine/*
        "$HOME"/Wolfram/WolframEngine/*
        "$HOME"/Wolfram/Mathematica/*
        /usr/local/Wolfram/Mathematica/*
        /usr/local/Wolfram/WolframEngine/*
        /usr/local/Wolfram/Wolfram/*
        /opt/Wolfram/Mathematica/*
        /opt/Wolfram/WolframEngine/*
        /opt/Wolfram/Wolfram/*
    )
    local -a found=()
    for cand in "${globs[@]}"; do
        is_wolfram_root "$cand" && found+=("$cand")
    done
    if (( ${#found[@]} > 0 )); then
        printf '%s\n' "${found[@]}" | sort -Vr | head -n 1
        return 0
    fi
    return 1
}

wolfram_root=$(detect_wolfram_root) || {
    printf '%s\n' 'Could not locate Wolfram Engine / Mathematica (SystemFiles/IncludeFiles/C/WolframLibrary.h). Set WOLFRAM_ROOT.' >&2
    exit 1
}
sys=$wolfram_root/SystemFiles
ml=$sys/Links/MathLink/DeveloperKit/$wl_sysid/CompilerAdditions
for file in "$sys/IncludeFiles/C/WolframLibrary.h" "$ml/mathlink.h"; do
    [[ -f $file ]] || { printf 'Missing Wolfram header: %s\n' "$file" >&2; exit 1; }
done

ml_link=()
if [[ -f "$ml/libML64i4.so" ]]; then
    ml_link=(-L"$ml" -lML64i4)
    ml_rpath=":$ml"
elif [[ -f "$ml/libML64i4.a" ]]; then
    ml_link=("$ml/libML64i4.a" -luuid -lrt)
    ml_rpath=""
else
    printf 'Missing MathLink library in %s (expected libML64i4.so or libML64i4.a)\n' "$ml" >&2
    exit 1
fi

for hdr in gmp.h flint/flint.h mpfr.h; do
    printf '#include <%s>\n' "$hdr" | g++ -E -x c++ - >/dev/null 2>&1 || {
        printf 'Missing C/C++ header: %s (on Debian/Ubuntu: sudo apt-get install -y libgmp-dev libflint-dev libmpfr-dev)\n' "$hdr" >&2
        exit 1
    }
done
printf '#include <omp.h>\n' | g++ -fopenmp -E -x c++ - >/dev/null 2>&1 || {
    printf '%s\n' 'Missing OpenMP support in g++.' >&2
    exit 1
}

work=${FEYNALL_BLADE_BUILD_ROOT:-"$HOME/.feynall/engines/blade/linux"}
[[ $work = /* && $work != *\"* && $work != *$'\n'* && $work != *\;* ]] || {
    printf 'Invalid build path: %s\n' "$work" >&2
    exit 1
}
mkdir -p "$(dirname "$work")"
# Do not overwrite or remove an existing installation; dynamic RPATHs are fixed at build time.
mkdir "$work" || {
    printf 'Target exists: %s. Choose a new FEYNALL_BLADE_BUILD_ROOT or reuse the existing installation.\n' "$work" >&2
    exit 1
}
printf 'Isolated Linux build: %s (Wolfram: %s, arch: %s)\n' "$work" "$wolfram_root" "$wl_sysid"

prefix=$work/dep
blade=$work/blade
jobs=${FEYNALL_BUILD_JOBS:-$(nproc 2>/dev/null || echo 1)}

# Fetch public pinned sources only, without credentials or global Git settings.
fetch() {
    local dest=$1 url=$2 rev=$3
    (
        export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null GIT_TERMINAL_PROMPT=0
        git init -q "$dest"
        git -C "$dest" -c http.lowSpeedLimit=100 -c http.lowSpeedTime=30 fetch --depth=1 "$url" "$rev"
        [[ $(git -C "$dest" rev-parse FETCH_HEAD) == "$rev" ]]
        git -C "$dest" checkout -q --detach FETCH_HEAD
    )
}
fetch "$work/fflow" https://github.com/peraro/finiteflow.git 99e90a5b963e9a42998ad07d9db249f166153d61
fetch "$blade" https://gitee.com/multiloop-pku/blade.git acf7c6a537a3c2bf70cae0e2e976f539e11faf8a

# The upstream FindMathematica module may launch kernels and install into the
# user's Wolfram LibraryResources. Build the LibraryLink entry point directly instead.
# Disable FLINT in libfflow.so (-DFFLOW_USE_FLINT=OFF): fflowmlink.so is dlopen'd
# inside WolframKernel, which preloads its own libgmp.so.10 lacking internal GMP
# symbols (e.g. __gmpn_modexact_1_odd) required by distro FLINT 3 (libflint.so.18).
# FiniteFlow only uses FLINT for 64-bit modular inverse (built-in fallback in
# src/ffmod.c), while Blade's standalone C/C++ binaries still link system FLINT 3.
cmake -S "$work/fflow" -B "$work/ff-build" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DCMAKE_BUILD_TYPE=Release \
    -DFFLOW_MATHEMATICA=OFF \
    -DFFLOW_USE_FLINT=OFF \
    -DCMAKE_INSTALL_PREFIX="$prefix"
nice -n 10 cmake --build "$work/ff-build" --target install -j"$jobs"
ln -s "$work/fflow/mathlink" "$prefix/mathlink"

g++ -std=c++11 -O2 -fno-exceptions -shared -fPIC \
    -I"$ml" -I"$sys/IncludeFiles/C" -I"$prefix/include" \
    "$work/fflow/mathlink/fflowmlink.cc" \
    -L"$prefix/lib" -Wl,-rpath,"$prefix/lib${ml_rpath}" \
    -lfflow -lgmp "${ml_link[@]}" -lpthread -ldl -lm \
    -o "$prefix/fflowmlink.so"

# Blade installs bin/, lib/ and install.m inside its own checkout.
printf '%s\n' "DFFLOWMLINK_DIR=\"$prefix\"" "DCMAKE_PREFIX_PATH=\"$prefix\"" > "$blade/install.in.txt"
cmake -S "$blade" -B "$work/blade-build" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$prefix" \
    -DFFLOWMLINK_DIR="$prefix" \
    -DCMAKE_PREFIX_PATH="$prefix"
nice -n 10 cmake --build "$work/blade-build" --target install -j"$jobs"

for exe in redg1 fitrel recmod dynamicrr ssolve; do
    [[ -x $blade/bin/$exe ]] || { printf 'Missing Blade executable: %s\n' "$blade/bin/$exe" >&2; exit 1; }
done
for artifact in "$blade/install.m" "$blade/Blade.wl" "$prefix/fflowmlink.so" "$prefix/mathlink/FiniteFlow.m"; do
    [[ -s $artifact ]] || { printf 'Missing Blade/FiniteFlow artifact: %s\n' "$artifact" >&2; exit 1; }
done
printf 'Built (not yet numerically verified). Use blade_dir=%s or export FEYNALL_BLADE_DIR=%s\n' "$blade" "$blade"
