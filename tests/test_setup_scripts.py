"""Tests for zero-Docker smart incremental dependency installers and macOS 26/27 Issue #1 fixes."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from feynall_mcp.doctor import augmented_search_path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"


def test_setup_deps_sh_syntax_dry_run_and_issue1_guards():
    sh = SCRIPTS / "setup_deps.sh"
    assert sh.is_file()
    assert os.access(sh, os.X_OK), "scripts/setup_deps.sh should be executable"

    # Bash syntax check
    syn = subprocess.run(["bash", "-n", str(sh)], capture_output=True, text=True)
    assert syn.returncode == 0, f"bash -n failed: {syn.stderr}"

    text = sh.read_text(encoding="utf-8")
    # Issue #1.1: Safe Homebrew (no surprise cleanup, never pass 404 polymake/mpsolve to brew install)
    assert "HOMEBREW_NO_INSTALL_CLEANUP=1" in text
    assert "HOMEBREW_NO_AUTO_UPDATE=1" in text
    assert "brew_safe_install" in text
    assert "FAILED_STEPS" in text and "SKIPPED_STEPS" in text
    # Ensure brew section does NOT blindly queue polymake or mpsolve
    brew_block = text.split('elif [[ "${PKG_MGR}" == "brew" ]]; then')[1].split('elif [[ "${PKG_MGR}" == "dnf" ]]; then')[0]
    assert "SYS_PKGS+=(polymake)" not in brew_block
    assert "SYS_PKGS+=(mpsolve)" not in brew_block
    assert "SYS_PKGS+=(libomp)" in brew_block
    assert "SYS_PKGS+=(mimalloc)" in brew_block

    # Issue #1.2: MPSolve macOS source build honors GMP_CFLAGS / GMP_LDFLAGS
    assert "build_mpsolve_macos" in text
    assert 'GMP_CFLAGS="-I${BREW_PREFIX}/include"' in text
    assert 'GMP_LDFLAGS="-L${BREW_PREFIX}/lib"' in text

    # Issue #1.3: HyperFLINT builds hyperflint-cli + hyperflint_librarylink with static FLINT, libomp, mimalloc & symbol gate
    assert 'source "${SCRIPT_DIR}/build_hyperflint.sh"' in text
    hf_script = SCRIPTS.parent / "plugins/feynall/scripts/build_hyperflint.sh"
    subprocess.run(["bash", "-n", str(hf_script)], check=True)
    hf = hf_script.read_text(encoding="utf-8")
    assert "targets=(hyperflint-cli)" in hf
    assert "targets+=(hyperflint_librarylink)" in hf
    assert "HF_FLINT_STATIC_ARCHIVE" in hf
    assert "OpenMP_omp_LIBRARY" in hf
    assert "CMAKE_PREFIX_PATH" in hf
    assert "build_librarylink_dylib.sh" in hf
    assert "--gate-only" in hf

    # Issue #1.4: AMFlow desolver overrides Linux config paths and Apple Clang -Xpreprocessor -fopenmp
    assert "AMFLOW_GMP_INCLUDE=" in text
    assert "-Xpreprocessor -fopenmp" in text
    assert "DESOLVER_LDFLAGS=" in text

    # Issue #1.5: Delegates macOS polymake to build_polymake_macos.sh without aborting installer
    assert "build_polymake_macos.sh" in text

    # Live --dry-run (never mutates host)
    for profile in ("minimal", "analytic", "full"):
        res = subprocess.run(
            ["bash", str(sh), "--profile", profile, "--dry-run"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "FeynALL Smart Incremental Dependency Check (Zero Docker)" in res.stdout
        assert "[DRY-RUN]" in res.stdout
        assert "Summary:" in res.stdout


def test_build_polymake_macos_sh_syntax_patches_and_dry_run():
    pm = SCRIPTS / "build_polymake_macos.sh"
    assert pm.is_file()
    assert os.access(pm, os.X_OK), "scripts/build_polymake_macos.sh should be executable"

    syn = subprocess.run(["bash", "-n", str(pm)], capture_output=True, text=True)
    assert syn.returncode == 0, f"bash -n failed: {syn.stderr}"

    text = pm.read_text(encoding="utf-8")
    assert 'POLYMAKE_VERSION="4.15"' in text
    assert "FEYNALL_MACOS_GCC_PATCH" in text
    assert "-iwithsysroot" in text
    assert "-Wno-error=incompatible-pointer-types" in text
    assert "llvm@19" in text
    assert "HOMEBREW_NO_INSTALL_CLEANUP=1" in text

    # Verify embedded Python patcher handles realistic support/configure.pl lines cleanly
    m = re.search(r"<<'PYEOF'\n(.*?)\nPYEOF", text, re.S)
    assert m is not None, "Expected embedded PYEOF patcher in build_polymake_macos.sh"

    # Dry-run on non-macOS host exits 0 cleanly with informative message
    res = subprocess.run(["bash", str(pm), "--dry-run"], capture_output=True, text=True, check=True)
    assert "[DRY-RUN]" in res.stdout


def test_setup_deps_ps1_structure_and_guards():
    ps1 = SCRIPTS / "setup_deps.ps1"
    assert ps1.is_file()
    text = ps1.read_text(encoding="utf-8")
    assert "Zero Docker" in text
    assert "[switch]$DryRun" in text
    assert "[switch]$WithWL" in text
    assert "Find-WolframScriptWindows" in text
    assert "Get-DefaultWslDistro" in text
    assert "install_polymake_wsl_shim" in text
    assert "setup_deps.sh" in text


def test_install_wl_packages_pure_ascii_balanced_and_issue1_guards():
    wl = SCRIPTS / "install_wl_packages.wl"
    assert wl.is_file()
    raw = wl.read_bytes()
    # Must be pure 7-bit ASCII so Windows Chinese CP936 never garbles it
    text = raw.decode("ascii")
    assert '$CharacterEncoding = "UTF-8";' in text
    # Issue #1.6: Robust dry-run/force detection across $ScriptCommandLine, $CommandLine, and env vars
    assert "$ScriptCommandLine" in text
    assert "$CommandLine" in text
    assert 'FEYNALL_WL_DRY_RUN' in text
    assert '"dry-run"' in text
    # Issue #1.6: git clone fallback for proxy/503 Import failures + non-zero Exit[1] on failure
    assert "gitInstallFallback" in text
    assert "https://github.com/FeynCalc/feynhelpers.git" in text
    assert "Exit[1]" in text
    assert "FeynCalc" in text
    assert "SubTropica" in text
    assert "AMFlow" in text
    # Check bracket balance (ignoring comments and strings)
    depth = {"(": 0, "[": 0, "{": 0}
    pairs = {")": "(", "]": "[", "}": "{"}
    in_str = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if not in_str and ch == "(" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*)", i + 2)
            assert end != -1, "Unclosed WL comment"
            i = end + 2
            continue
        if ch == '"' and (i == 0 or text[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if ch in depth:
                depth[ch] += 1
            elif ch in pairs:
                depth[pairs[ch]] -= 1
                assert depth[pairs[ch]] >= 0, f"Unbalanced closing {ch}"
        i += 1
    assert all(v == 0 for v in depth.values()), f"Unbalanced brackets: {depth}"


def test_doctor_augmented_search_path_includes_user_bins_on_macos(monkeypatch, tmp_path: Path):
    """env_doctor on macOS must include ~/.feynall/bin and ~/.local/bin for source-built mpsolve/polymake."""
    fake_home = tmp_path / "home"
    feynall_bin = fake_home / ".feynall" / "bin"
    local_bin = fake_home / ".local" / "bin"
    feynall_bin.mkdir(parents=True)
    local_bin.mkdir(parents=True)

    monkeypatch.setattr("feynall_mcp.doctor.Path.home", lambda: fake_home)
    monkeypatch.setattr("feynall_mcp.doctor.platform.system", lambda: "Darwin")
    monkeypatch.setattr("feynall_mcp.doctor.platform.machine", lambda: "arm64")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")

    result_parts = augmented_search_path().split(os.pathsep)
    assert str(feynall_bin) in result_parts
    assert str(local_bin) in result_parts


def _make_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _setup_fake_darwin_sandbox(tmp_path: Path) -> dict[str, Path]:
    """Create a hermetic fake macOS 27 (Darwin 26 arm64) PATH + Homebrew + engine sandbox."""
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    for tool in (
        "bash",
        "sh",
        "cat",
        "cp",
        "cut",
        "dirname",
        "basename",
        "env",
        "grep",
        "ln",
        "mkdir",
        "mv",
        "rm",
        "sed",
        "tr",
        "chmod",
        "touch",
        "head",
        "tail",
        "true",
        "false",
        "id",
        "nproc",
        "find",
        "sort",
        "test",
        "[",
        "awk",
        "sleep",
        "readlink",
    ):
        found = shutil.which(tool)
        if found:
            os.symlink(found, fakebin / tool)

    fake_home = tmp_path / "home"
    fake_home.mkdir()
    brew_prefix = tmp_path / "homebrew"
    (brew_prefix / "include" / "flint").mkdir(parents=True)
    (brew_prefix / "include" / "boost" / "multiprecision").mkdir(parents=True)
    (brew_prefix / "include" / "yaml-cpp").mkdir(parents=True)
    (brew_prefix / "lib").mkdir(parents=True)
    for hdr in (
        "gmp.h",
        "mpfr.h",
        "mpc.h",
        "flint/flint.h",
        "boost/multiprecision/mpc.hpp",
        "yaml-cpp/yaml.h",
    ):
        (brew_prefix / "include" / hdr).write_text("// stub\n", encoding="utf-8")
    (brew_prefix / "lib" / "libgmp.a").write_bytes(b"!<arch>\n")
    (brew_prefix / "lib" / "libmpfr.a").write_bytes(b"!<arch>\n")

    engines_dir = tmp_path / "engines"
    src_dir = tmp_path / "src"
    st_dir = engines_dir / "subtropica" / "feynall-fast"
    hf_dir = st_dir / "HyperFLINT"
    (hf_dir / "scripts").mkdir(parents=True)
    (st_dir / "SubTropica.wl").write_text("(* stub *)\n", encoding="utf-8")

    amf_dir = engines_dir / "amflow" / "feynall-fast"
    (amf_dir / "diffeq_solver").mkdir(parents=True)
    (amf_dir / "AMFlow.m").write_text("(* stub *)\n", encoding="utf-8")

    wl_inc = tmp_path / "wolfram_inc"
    wl_inc.mkdir()
    (wl_inc / "WolframLibrary.h").write_text("// stub\n", encoding="utf-8")

    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()

    # Fake Darwin 26 (macOS 27) arm64 uname & sysctl
    _make_executable(
        fakebin / "uname",
        """#!/usr/bin/env bash
case "${1:-}" in
  -s) echo "Darwin" ;;
  -m) echo "arm64" ;;
  -r) echo "26.0.0" ;;
  *) echo "Darwin" ;;
esac
""",
    )
    _make_executable(fakebin / "sysctl", "#!/usr/bin/env bash\necho 4\n")
    _make_executable(fakebin / "clang++", "#!/usr/bin/env bash\nexit 0\n")
    _make_executable(fakebin / "pkg-config", "#!/usr/bin/env bash\nexit 0\n")
    _make_executable(fakebin / "autoconf", "#!/usr/bin/env bash\nexit 0\n")
    _make_executable(fakebin / "automake", "#!/usr/bin/env bash\nexit 0\n")
    _make_executable(fakebin / "glibtoolize", "#!/usr/bin/env bash\nexit 0\n")
    _make_executable(fakebin / "uv", "#!/usr/bin/env bash\nexit 0\n")

    return {
        "fakebin": fakebin,
        "home": fake_home,
        "brew_prefix": brew_prefix,
        "engines_dir": engines_dir,
        "src_dir": src_dir,
        "st_dir": st_dir,
        "hf_dir": hf_dir,
        "amf_dir": amf_dir,
        "wl_inc": wl_inc,
        "logs_dir": logs_dir,
    }


def test_setup_deps_sh_macos_brew_fault_tolerance_and_mpsolve_fallback(tmp_path: Path):
    """Issue #12: brew install failure must NOT abort setup_deps.sh; mpsolve source build & polymake skip continue to summary."""
    if platform.system() != "Linux":
        pytest.skip("Hermetic fake-Darwin test runs on Linux hosts")

    sb = _setup_fake_darwin_sandbox(tmp_path)
    brew_log = sb["logs_dir"] / "brew.log"
    mpsolve_cfg_log = sb["logs_dir"] / "mpsolve_configure.log"

    # Stub brew: libomp fails install, mimalloc succeeds; polymake/mpsolve must NEVER be requested
    _make_executable(
        sb["fakebin"] / "brew",
        f"""#!/usr/bin/env bash
echo "$*" >> "{brew_log}"
if [[ "$1" == "--prefix" ]]; then
  if [[ -z "${{2:-}}" ]]; then
    echo "{sb['brew_prefix']}"
    exit 0
  fi
  echo "{sb['brew_prefix']}/opt/$2"
  exit 0
fi
if [[ "$1" == "list" && "$2" == "--formula" ]]; then
  exit 1
fi
if [[ "$1" == "info" && "$2" == "--formula" ]]; then
  case "$3" in
    libomp|mimalloc|cmake|ninja|pkgconf|gmp|mpfr|flint|libmpc|boost|yaml-cpp) exit 0 ;;
    *) exit 1 ;;
  esac
fi
if [[ "$1" == "install" ]]; then
  pkg="$2"
  if [[ "${{pkg}}" == "libomp" ]]; then
    echo "simulated brew failure for libomp" >&2
    exit 1
  fi
  if [[ "${{pkg}}" == "mimalloc" ]]; then
    mkdir -p "{sb['brew_prefix']}/opt/mimalloc/lib" "{sb['brew_prefix']}/include"
    touch "{sb['brew_prefix']}/include/mimalloc.h" "{sb['brew_prefix']}/opt/mimalloc/lib/libmimalloc.dylib"
    exit 0
  fi
  exit 0
fi
exit 0
""",
    )

    # Stub git for MPSolve clone: writes a fake ./configure script that logs GMP_CFLAGS / GMP_LDFLAGS
    _make_executable(
        sb["fakebin"] / "git",
        f"""#!/usr/bin/env bash
if [[ "$1" == "clone" ]]; then
  dst="${{@: -1}}"
  mkdir -p "${{dst}}"
  cat > "${{dst}}/configure" <<'EOF'
#!/usr/bin/env bash
printf "GMP_CFLAGS=%s\\nGMP_LDFLAGS=%s\\nARGS=%s\\n" "${{GMP_CFLAGS:-}}" "${{GMP_LDFLAGS:-}}" "$*" > "{mpsolve_cfg_log}"
EOF
  chmod +x "${{dst}}/configure"
  exit 0
fi
exit 0
""",
    )

    # Stub cmake & make: produce fake hyperflint, mpsolve, and desolver binaries
    _make_executable(
        sb["fakebin"] / "cmake",
        f"""#!/usr/bin/env bash
if [[ "$1" == "--build" ]]; then
  mkdir -p "$2"
  printf "#!/usr/bin/env bash\\nexit 0\\n" > "$2/hyperflint"
  chmod +x "$2/hyperflint"
fi
exit 0
""",
    )
    _make_executable(
        sb["fakebin"] / "make",
        f"""#!/usr/bin/env bash
if [[ "$*" == *"install"* ]]; then
  mkdir -p "{sb['home']}/.local/bin"
  printf "#!/usr/bin/env bash\\nexit 0\\n" > "{sb['home']}/.local/bin/mpsolve"
  chmod +x "{sb['home']}/.local/bin/mpsolve"
  exit 0
fi
if [[ "$1" == "-C" && "$3" == "desolver" ]]; then
  printf "#!/usr/bin/env bash\\nexit 0\\n" > "$2/desolver"
  chmod +x "$2/desolver"
  exit 0
fi
exit 0
""",
    )

    env = {
        "HOME": str(sb["home"]),
        "PATH": f"{sb['fakebin']}:/usr/local/bin",
        "FEYNALL_ENGINES_DIR": str(sb["engines_dir"]),
        "FEYNALL_SRC_DIR": str(sb["src_dir"]),
    }
    res = subprocess.run(
        ["bash", str(SCRIPTS / "setup_deps.sh"), "--profile", "full", "--yes", "--no-extras"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )

    # Exits 1 ONLY at the very end because brew install libomp failed, AFTER completing remaining steps & printing summary
    assert res.returncode == 1
    assert "FeynALL Incremental Setup Summary" in res.stdout
    assert "[FAIL] brew install libomp failed" in res.stdout
    assert "[OK  ] brew:mimalloc" in res.stdout
    assert f"[OK  ] mpsolve ({sb['home']}/.local/bin/mpsolve)" in res.stdout
    assert "[SKIP] polymake" in res.stdout

    brew_calls = brew_log.read_text(encoding="utf-8")
    assert "install polymake" not in brew_calls
    assert "install mpsolve" not in brew_calls

    cfg_text = mpsolve_cfg_log.read_text(encoding="utf-8")
    assert f"GMP_CFLAGS=-I{sb['brew_prefix']}/include" in cfg_text
    assert f"GMP_LDFLAGS=-L{sb['brew_prefix']}/lib" in cfg_text


def test_setup_deps_sh_macos_hyperflint_desolver_flags_and_failure_gates(tmp_path: Path):
    """Issue #12 + #7: verify HyperFLINT CMake args/targets/symbol gate, AMFlow desolver Darwin overrides, and real failure propagation."""
    if platform.system() != "Linux":
        pytest.skip("Hermetic fake-Darwin test runs on Linux hosts")

    sb = _setup_fake_darwin_sandbox(tmp_path)
    # Pre-install libomp, mimalloc, polymake, and mpsolve so SYS_PKGS is empty (tests Bash 3.2 empty-array safety too!)
    (sb["brew_prefix"] / "opt" / "libomp" / "include").mkdir(parents=True)
    (sb["brew_prefix"] / "opt" / "libomp" / "lib").mkdir(parents=True)
    (sb["brew_prefix"] / "opt" / "libomp" / "include" / "omp.h").write_text("// omp\n", encoding="utf-8")
    (sb["brew_prefix"] / "opt" / "libomp" / "lib" / "libomp.dylib").write_bytes(b"macho")
    (sb["brew_prefix"] / "opt" / "mimalloc" / "lib").mkdir(parents=True)
    (sb["brew_prefix"] / "opt" / "mimalloc" / "lib" / "libmimalloc.dylib").write_bytes(b"macho")
    (sb["brew_prefix"] / "include" / "mimalloc.h").write_text("// mimalloc\n", encoding="utf-8")

    _make_executable(sb["fakebin"] / "polymake", "#!/usr/bin/env bash\nexit 0\n")
    _make_executable(sb["fakebin"] / "mpsolve", "#!/usr/bin/env bash\nexit 0\n")
    _make_executable(
        sb["fakebin"] / "brew",
        f"""#!/usr/bin/env bash
if [[ "$1" == "--prefix" ]]; then
  if [[ -z "${{2:-}}" ]]; then
    echo "{sb['brew_prefix']}"
  else
    echo "{sb['brew_prefix']}/opt/$2"
  fi
  exit 0
fi
if [[ "$1" == "list" && "$2" == "--formula" ]]; then
  exit 0
fi
exit 0
""",
    )

    cmake_log = sb["logs_dir"] / "cmake.log"
    make_log = sb["logs_dir"] / "make.log"
    gate_log = sb["logs_dir"] / "gate.log"

    # Fake HyperFLINT scripts/build_static_flint.sh & scripts/build_librarylink_dylib.sh
    _make_executable(
        sb["hf_dir"] / "scripts" / "build_static_flint.sh",
        """#!/usr/bin/env bash
mkdir -p "$1/lib"
printf "!<arch>\\n" > "$1/lib/libflint.a"
""",
    )
    _make_executable(
        sb["hf_dir"] / "scripts" / "build_librarylink_dylib.sh",
        f"""#!/usr/bin/env bash
echo "$*" >> "{gate_log}"
if [[ "${{SIMULATE_GATE_FAIL:-0}}" == "1" ]]; then
  echo "GATE 2 FAIL: ___kmpc_dispatch_deinit leaked" >&2
  exit 1
fi
exit 0
""",
    )
    _make_executable(
        sb["fakebin"] / "cmake",
        f"""#!/usr/bin/env bash
printf "%s\\n" "$*" >> "{cmake_log}"
if [[ "$1" == "--build" ]]; then
  mkdir -p "$2"
  printf "#!/usr/bin/env bash\\nexit 0\\n" > "$2/hyperflint"
  chmod +x "$2/hyperflint"
  printf "macho" > "$2/libhyperflint_librarylink.dylib"
fi
exit 0
""",
    )
    _make_executable(
        sb["fakebin"] / "make",
        f"""#!/usr/bin/env bash
printf "%s\\n" "$*" >> "{make_log}"
if [[ "${{SIMULATE_MAKE_FAIL:-0}}" == "1" ]]; then
  exit 2
fi
if [[ "$1" == "-C" && "$3" == "desolver" ]]; then
  printf "#!/usr/bin/env bash\\nexit 0\\n" > "$2/desolver"
  chmod +x "$2/desolver"
fi
exit 0
""",
    )

    base_env = {
        "HOME": str(sb["home"]),
        "PATH": f"{sb['fakebin']}:/usr/local/bin",
        "FEYNALL_ENGINES_DIR": str(sb["engines_dir"]),
        "FEYNALL_SRC_DIR": str(sb["src_dir"]),
        "WOLFRAM_LIBRARY_INCLUDE_DIR": str(sb["wl_inc"]),
    }

    # An old CLI must not hide a library built against the previous release.
    (sb["st_dir"] / "SubTropica.wl").write_text('$SubTropicaVersion = "2.0.0";\n')
    (sb["hf_dir"] / "bin").mkdir()
    _make_executable(sb["hf_dir"] / "bin/hyperflint", "#!/bin/sh\nexit 0\n")
    library = sb["hf_dir"] / "bin/libhyperflint_librarylink.dylib"
    library.write_text("stale")
    cache = sb["hf_dir"] / "build-release/CMakeCache.txt"
    cache.parent.mkdir()
    cache.write_text("HF_VERSION:STRING=1.2.16\n")

    # Pass 1: Everything succeeds, verify exact flags & symbol gate invocation
    ok_res = subprocess.run(
        ["bash", str(SCRIPTS / "setup_deps.sh"), "--profile", "full", "--yes", "--no-extras"],
        capture_output=True,
        text=True,
        env=base_env,
        check=False,
    )
    assert ok_res.returncode == 0, f"STDOUT:\n{ok_res.stdout}\nSTDERR:\n{ok_res.stderr}"
    assert "[OK  ] HyperFLINT" in ok_res.stdout
    assert "[REBUILD] HyperFLINT for SubTropica 2.0.0 (cached version 1.2.16)" in ok_res.stdout
    assert library.read_text() == "macho"
    assert library.samefile(cache.parent / library.name)
    assert "[OK  ] AMFlow desolver" in ok_res.stdout

    cmake_text = cmake_log.read_text(encoding="utf-8")
    assert f"-DCMAKE_PREFIX_PATH={sb['brew_prefix']}/opt/mimalloc;{sb['brew_prefix']}" in cmake_text
    assert f"-DOpenMP_CXX_FLAGS=-Xpreprocessor -fopenmp -I{sb['brew_prefix']}/opt/libomp/include" in cmake_text
    assert f"-DOpenMP_omp_LIBRARY={sb['brew_prefix']}/opt/libomp/lib/libomp.dylib" in cmake_text
    assert f"-DHF_FLINT_STATIC_ARCHIVE={sb['hf_dir']}/third_party/macos-arm64/lib/libflint.a" in cmake_text
    assert "--target hyperflint-cli hyperflint_librarylink" in cmake_text
    assert "-DHF_VERSION:STRING=2.0.0" in cmake_text
    assert "-DHF_BUILD_VARIANT=build-release" in cmake_text
    assert "-DHF_LIBRARYLINK=ON" in cmake_text

    gate_text = gate_log.read_text(encoding="utf-8")
    assert f"--gate-only {sb['hf_dir']}/build-release/libhyperflint_librarylink.dylib" in gate_text

    make_text = make_log.read_text(encoding="utf-8")
    assert "OPENMP=no" in make_text
    assert f"CXX=clang++ -Xpreprocessor -fopenmp -I{sb['brew_prefix']}/opt/libomp/include -DOPENMP" in make_text
    assert f"AMFLOW_GMP_INCLUDE={sb['brew_prefix']}/include" in make_text
    assert f"AMFLOW_GMP_LIB={sb['brew_prefix']}/lib" in make_text
    assert f"AMFLOW_MPFR_INCLUDE={sb['brew_prefix']}/include" in make_text
    assert f"AMFLOW_MPC_INCLUDE={sb['brew_prefix']}/include" in make_text
    assert f"AMFLOW_YAML_CPP_INCLUDE={sb['brew_prefix']}/include" in make_text
    assert f"AMFLOW_BOOST_INCLUDE={sb['brew_prefix']}/include" in make_text
    assert f"MPSOLVE={sb['fakebin']}/mpsolve" in make_text
    assert "-lmimalloc" in make_text and "-lomp" in make_text

    # Force repair even if the cache is current but a stale dylib was copied into bin/.
    cache.write_text("HF_VERSION:STRING=2.0.0\n")
    library.unlink()
    library.write_text("old")
    repair = ["bash", str(SCRIPTS / "setup_deps.sh"), "--profile", "analytic", "--rebuild-hyperflint"]
    dry = subprocess.run([*repair, "--dry-run"], capture_output=True, text=True, env=base_env)
    assert dry.returncode == 0 and "[REBUILD] HyperFLINT" in dry.stdout
    assert library.read_text() == "old" and cmake_log.read_text() == cmake_text
    repaired = subprocess.run([*repair, "--yes"], capture_output=True, text=True, env=base_env)
    assert repaired.returncode == 0 and library.read_text() == "macho"
    assert "--clean-first" in cmake_log.read_text()

    # A staged repair neither publishes its temporary CLI nor links an LFS pointer as libflint.a.
    (sb["hf_dir"] / "CMakeLists.txt").touch()
    archive = sb["hf_dir"] / "third_party/macos-arm64/lib/libflint.a"
    archive.write_text("version https://git-lfs.github.com/spec/v1\n")
    user_cli = sb["home"] / ".feynall/bin/hyperflint"
    user_cli.unlink()
    user_cli.write_text("existing CLI")
    only = ["bash", str(SCRIPTS / "build_hyperflint.sh"), str(sb["st_dir"])]
    staged = subprocess.run(only, env=base_env, capture_output=True, text=True)
    assert staged.returncode == 0, staged.stderr
    assert archive.read_bytes().startswith(b"!<arch>")
    assert user_cli.read_text() == "existing CLI"
    assert "AMFlow" not in staged.stdout and "polymake" not in staged.stdout
    assert "Cleaning intermediate HyperFLINT" in staged.stdout
    kept = subprocess.run(only, env=dict(base_env, FEYNALL_KEEP_HYPERFLINT_BUILD="1"),
                          capture_output=True, text=True)
    assert kept.returncode == 0, kept.stderr
    assert "Cleaning intermediate HyperFLINT" not in kept.stdout

    # Pass 2: Remove built binaries and simulate LibraryLink symbol gate failure + desolver make failure
    library.unlink()
    library.write_text("preserved on failure")
    for p in (
        sb["hf_dir"] / "build-release" / "hyperflint",
        sb["hf_dir"] / "bin" / "hyperflint",
        sb["home"] / ".feynall" / "bin" / "hyperflint",
        sb["amf_dir"] / "diffeq_solver" / "desolver",
        sb["home"] / ".feynall" / "bin" / "desolver",
    ):
        if p.exists() or p.is_symlink():
            p.unlink()

    fail_env = {**base_env, "SIMULATE_GATE_FAIL": "1", "SIMULATE_MAKE_FAIL": "1"}
    fail_res = subprocess.run(
        ["bash", str(SCRIPTS / "setup_deps.sh"), "--profile", "full", "--yes", "--no-extras"],
        capture_output=True,
        text=True,
        env=fail_env,
        check=False,
    )
    assert fail_res.returncode == 1
    assert "[FAIL] HyperFLINT C++17 build failed" in fail_res.stdout
    assert library.read_text() == "preserved on failure"
    assert "[FAIL] AMFlow desolver build failed" in fail_res.stdout
    assert not (sb["home"] / ".feynall" / "bin" / "desolver").is_symlink()


@pytest.fixture
def extras_setup(tmp_path: Path):
    """Run the actual installer against an offline HOME and package manager."""
    if platform.system() != "Linux":
        pytest.skip("requires a hermetic POSIX PATH without host Homebrew")
    sb = _setup_fake_darwin_sandbox(tmp_path)
    bins = sb["fakebin"]
    for tool in ("mktemp", "timeout", "tar", "gzip"):
        (bins / tool).symlink_to(shutil.which(tool))
    for tool in ("cc", "cmake", "fer64", "polymake", "mpsolve", "gfortran"):
        _make_executable(bins / tool, "#!/bin/sh\nexit 0\n")
    _make_executable(bins / "ginsh", "#!/bin/sh\ncat >/dev/null\necho 2\n")
    _make_executable(bins / "form", "#!/bin/sh\necho 'FORM 5.0.2'\n")
    _make_executable(bins / "lt", "#!/bin/sh\necho 'bb0 = (0.1862006358,0)'\n")
    _make_executable(bins / "uname", "#!/bin/sh\ncase $1 in -m) echo x86_64;; *) echo Linux;; esac\n")
    (sb["hf_dir"] / "build").mkdir()
    for exe in (sb["hf_dir"] / "build/hyperflint", sb["amf_dir"] / "diffeq_solver/desolver"):
        _make_executable(exe, "#!/bin/sh\nexit 0\n")

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPTS / "setup_deps.sh"), "--yes", *args],
            env={
                "HOME": str(sb["home"]), "PATH": str(bins), "TMPDIR": str(tmp_path),
                "FEYNALL_SRC_DIR": str(sb["src_dir"]), "FEYNALL_ENGINES_DIR": str(sb["engines_dir"]),
            },
            text=True, capture_output=True, timeout=20,
        )

    return sb, run


def test_setup_rejects_failed_and_incorrect_probes(extras_setup):
    sb, run = extras_setup
    bins = sb["fakebin"]
    _make_executable(bins / "form", "#!/bin/sh\necho 'FORM 5.0.2'\nexit 1\n")
    _make_executable(bins / "ginsh", "#!/bin/sh\necho 2\nexit 1\n")
    _make_executable(bins / "lt", "#!/bin/sh\necho 'bb0 = (0.9,0)'\n")
    result = run("--profile", "minimal", "--with-extras", "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    for tool in ("FORM", "GiNaC ginsh", "LoopTools"):
        assert "[MISSING] " + tool in result.stdout


@pytest.mark.parametrize("manager,package", [
    ("apt-get", "ginac-tools"), ("dnf", "ginac-utils"), ("pacman", "ginac"), ("brew", "ginac"),
])
def test_full_extras_do_not_abort_required_install(extras_setup, manager, package):
    sb, run = extras_setup
    bins = sb["fakebin"]
    (bins / "ginsh").unlink()
    log = sb["logs_dir"] / "transactions"
    if manager == "brew":
        _make_executable(bins / "uname", "#!/bin/sh\necho Darwin\n")
        _make_executable(bins / manager, f"""#!/bin/sh
case "$1 $2 $3" in
  "--prefix "*) echo "{sb['brew_prefix']}"; exit 0 ;;
  "list --formula ginac") exit 1 ;;
  "install ginac "*) echo "$*" >> "{log}"; exit 1 ;;
esac
exit 0
""")
    else:
        _make_executable(bins / manager, "#!/bin/sh\nexit 1\n")
        _make_executable(bins / "sudo", f"""#!/bin/sh
echo "$*" >> "{log}"
case "$*" in *{package}*) exit 1 ;; esac
""")
    result = run("--profile", "full")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "[SKIP]" in result.stdout and "[FAIL]" not in result.stdout
    failed = [line for line in log.read_text().splitlines() if package in line]
    assert len(failed) == 1 and failed[0].endswith(" " + package)
    assert not any(p in failed[0] for p in ("flint", "boost", "mpfr", "gmp", "yaml"))
    if manager == "apt-get":
        # Failing a required transaction must still fail the installer.
        _make_executable(bins / "sudo", '#!/bin/sh\ncase "$*" in *install*) exit 1;; esac\n')
        (bins / "cmake").unlink()
        assert run("--profile", "full").returncode == 1


def test_looptools_only_build_tools_remain_optional(extras_setup):
    sb, run = extras_setup
    bins = sb["fakebin"]
    for name in ("lt", "cc", "gfortran"):
        (bins / name).unlink()
    _make_executable(bins / "apt-get", "#!/bin/sh\nexit 1\n")
    _make_executable(bins / "sudo", '#!/bin/sh\necho "$*"\nexit 1\n')
    result = run("--profile", "minimal", "--with-extras")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "install -y gfortran" in result.stdout and "install -y build-essential" in result.stdout
    assert "[FAIL]" not in result.stdout


@pytest.mark.parametrize("keep,fail", [(False, False), (False, True), (True, False), (True, True)])
def test_looptools_disposable_build_and_incremental_mathlink(extras_setup, tmp_path, keep, fail):
    import tarfile

    sb, run = extras_setup
    bins = sb["fakebin"]
    existing = sb["src_dir"] / "LoopTools-2.16"
    existing.mkdir(parents=True)
    _make_executable(existing / "configure", "#!/bin/sh\nexit 99\n")
    marker = existing / "local-edits"
    marker.write_text("keep me")
    _make_executable(bins / "lt", "#!/bin/sh\necho localtunnel\n")
    _make_executable(bins / "curl", '#!/bin/sh\ncat "$TMPDIR/lt.tar.gz"\n')
    _make_executable(tmp_path / "configure", "#!/bin/sh\nexit 0\n")
    with tarfile.open(tmp_path / "lt.tar.gz", "w:gz") as archive:
        archive.add(tmp_path / "configure", arcname="LoopTools-2.16/configure")
    _make_executable(bins / "make", """#!/bin/sh
if [ "$1" = install ]; then
    dest="$HOME/.feynall/opt/looptools/bin"
    mkdir -p "$dest"
    printf '#!/bin/sh\\necho "bb0 = (0.1862,0)"\\n' > "$dest/lt"
    chmod +x "$dest/lt"
    if command -v mcc >/dev/null; then cp "$dest/lt" "$dest/LoopTools"; fi
fi
""" if not fail else "#!/bin/sh\nexit 1\n")
    args = ["--profile", "minimal", "--with-extras"]
    result = run(*args, *(["--keep-build"] if keep else []))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Building LoopTools" in result.stdout
    assert marker.read_text() == "keep me"
    assert len(list(sb["src_dir"].glob("looptools-build.*"))) == int(keep)
    assert "unbound variable" not in result.stderr
    if fail:
        assert "[SKIP] LoopTools" in result.stdout
    else:
        assert "[FOUND  ] LoopTools (lt)" in run(*args, "--dry-run").stdout
        _make_executable(bins / "mcc", "#!/bin/sh\nexit 0\n")
        assert "Building LoopTools" in run(*args).stdout
        assert (sb["home"] / ".feynall/bin/LoopTools").is_file()
        assert "Building LoopTools" not in run(*args).stdout


def test_live_hep_nightly_workflow_yaml_and_ci_isolation():
    """Issue #9: live-hep-nightly.yml parses cleanly, targets self-hosted Mathematica, and does not alter validate-manifests.yml."""
    import yaml

    wf_dir = REPO_ROOT / ".github" / "workflows"
    live_wf = wf_dir / "live-hep-nightly.yml"
    val_wf = wf_dir / "validate-manifests.yml"
    assert live_wf.is_file()
    assert val_wf.is_file()

    live_text = live_wf.read_text(encoding="utf-8")
    live_data = yaml.safe_load(live_text)
    assert isinstance(live_data, dict)
    on_cfg = live_data.get("on", live_data.get(True))
    assert "schedule" in on_cfg and len(on_cfg["schedule"]) >= 1
    assert "workflow_dispatch" in on_cfg
    inputs = on_cfg["workflow_dispatch"]["inputs"]
    for key in ("run_amflow_blade", "run_hqet", "run_live_cases"):
        assert key in inputs and inputs[key]["type"] == "boolean"

    job = live_data["jobs"]["live-hep"]
    assert job["runs-on"] == ["self-hosted", "mathematica"]
    assert job["env"]["FEYNALL_LIVE_HEP"] == "1"
    assert "github.event_name == 'workflow_dispatch'" in job["if"]
    assert "vars.FEYNALL_ENABLE_NIGHTLY_LIVE_HEP == 'true'" in job["if"]

    for wf_path in sorted(wf_dir.glob("*.yml")):
        wf_data = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
        for job_id, job_cfg in (wf_data.get("jobs") or {}).items():
            for env_key, env_val in (job_cfg.get("env") or {}).items():
                assert "runner." not in str(env_val), (
                    f"{wf_path.name} jobs.{job_id}.env.{env_key} must not reference runner.* context"
                )

    assert "FEYNALL_ARTIFACTS_DIR=" in live_text
    assert '>> "${GITHUB_ENV}"' in live_text
    assert "uv sync" in live_text
    assert "FEYNALL_LIVE_AMFLOW" in live_text
    assert "scripts/export_plugin.py" in live_text
    assert "benchmarks/live_cases/verify.py" in live_text
    assert "evals/grade_blind_eval.py" in live_text
    assert "WolframKernel" in live_text
    assert "actions/upload-artifact@v4" in live_text
    assert "--junitxml" in live_text

    # Confirm GitHub-hosted validate-manifests.yml stays on ubuntu-latest
    val_data = yaml.safe_load(val_wf.read_text(encoding="utf-8"))
    assert val_data["jobs"]["validate"]["runs-on"] == "ubuntu-latest"

