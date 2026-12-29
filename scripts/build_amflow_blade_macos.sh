#!/bin/bash
# Local-only Apple Silicon installation. Keep the entire generated directory.
set -euo pipefail
[[ $(uname -s) == Darwin && $(uname -m) == arm64 ]] || { printf '%s\n' 'Requires Apple Silicon macOS.' >&2; exit 1; }
opt=${HOMEBREW_PREFIX:-/opt/homebrew}/opt
sys=${WOLFRAM_APP:-/Applications/Mathematica.app}/Contents/SystemFiles
ml=$sys/Links/MathLink/DeveloperKit/MacOSX-ARM64/CompilerAdditions
omp=$opt/libomp
for file in "$ml/libMLi4.a" "$sys/IncludeFiles/C/WolframLibrary.h" "$opt/gmp/include/gmp.h" \
            "$opt/flint/include/flint/flint.h" "$opt/mpfr/include/mpfr.h" "$omp/lib/libomp.dylib"; do
    [[ -f $file ]] || { printf 'Missing dependency: %s\n' "$file" >&2; exit 1; }
done
command -v cmake >/dev/null
command -v git >/dev/null
work=${FEYNALL_BLADE_BUILD_ROOT:-"$HOME/.feynall/engines/blade/apple-silicon"}
[[ $work = /* && $work != *\"* && $work != *$'\n'* ]] || { printf 'Invalid build path: %s\n' "$work" >&2; exit 1; }
mkdir -p "$(dirname "$work")"
# 不覆盖或清理用户已有的安装；动态库的搜索路径在构建时固定。
mkdir "$work" || { printf 'Choose a new FEYNALL_BLADE_BUILD_ROOT or reuse the existing installation.\n' >&2; exit 1; }
printf 'Isolated build: %s\n' "$work"
prefix=$work/dep
blade=$work/blade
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

paths="$opt/gmp;$opt/flint;$opt/mpfr"
# The upstream FindMathematica module may launch kernels and install into the
# user's Library. Build the LibraryLink entry point directly instead.
cmake -S "$work/fflow" -B "$work/ff-build" -DFFLOW_MATHEMATICA=OFF \
    -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_PREFIX_PATH="$paths" \
    -DCMAKE_C_FLAGS="-I$opt/mpfr/include" -DCMAKE_CXX_FLAGS="-I$opt/mpfr/include"
nice -n 10 cmake --build "$work/ff-build" --target install -j1
ln -s "$work/fflow/mathlink" "$prefix/mathlink"
/usr/bin/clang++ -std=c++11 -O2 -dynamiclib -I"$ml" -I"$sys/IncludeFiles/C" \
    -I"$prefix/include" -I"$opt/gmp/include" -I"$opt/flint/include" -I"$opt/mpfr/include" \
    "$work/fflow/mathlink/fflowmlink.cc" -L"$prefix/lib" -Wl,-rpath,"$prefix/lib" -lfflow \
    -L"$opt/gmp/lib" -lgmp "$ml/libMLi4.a" -framework Foundation -o "$prefix/fflowmlink.dylib"

# Blade installs bin/, lib/ and install.m inside its own checkout.
printf '%s\n' "DFFLOWMLINK_DIR=\"$prefix\"" "DCMAKE_PREFIX_PATH=\"$prefix\"" \
    'DMacOS_C_COMPILER="/usr/bin/clang"' 'DMacOS_CXX_COMPILER="/usr/bin/clang++"' > "$blade/install.in.txt"
flags="-Xpreprocessor -fopenmp -I$omp/include"
cmake -S "$blade" -B "$work/blade-build" -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DCMAKE_INSTALL_PREFIX="$prefix" -DFFLOWMLINK_DIR="$prefix" -DCMAKE_PREFIX_PATH="$prefix;$paths;$omp" \
    -DOpenMP_C_FLAGS="$flags" -DOpenMP_CXX_FLAGS="$flags" -DOpenMP_C_LIB_NAMES=omp -DOpenMP_CXX_LIB_NAMES=omp \
    -DOpenMP_omp_LIBRARY="$omp/lib/libomp.dylib" -DCMAKE_EXE_LINKER_FLAGS="-L$omp/lib -lomp" \
    -DCMAKE_SHARED_LINKER_FLAGS="-L$omp/lib -lomp" -DCMAKE_BUILD_TYPE=Release
nice -n 10 cmake --build "$work/blade-build" --target install -j1
for exe in redg1 fitrel recmod dynamicrr ssolve; do [[ -x $blade/bin/$exe ]]; done
[[ -s $blade/install.m && -s $prefix/fflowmlink.dylib && -s $prefix/mathlink/FiniteFlow.m ]]
printf 'Built (not yet numerically verified). Use blade_dir=%s or export FEYNALL_BLADE_DIR=%s\n' "$blade" "$blade"
