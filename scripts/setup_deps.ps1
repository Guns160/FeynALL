<#
.SYNOPSIS
    FeynALL Smart Incremental Dependency Installer for Windows 10/11 (Zero Docker).

.DESCRIPTION
    Detects what is ALREADY installed on Windows (uv, Mathematica/Wolfram 12.1-15+,
    WSL2 Ubuntu, polymake, HyperFLINT, AMFlow 2.0 desolver) and ONLY installs
    missing components. Automatically configures the Windows <-> WSL2 polymake shim.

.EXAMPLE
    .\scripts\setup_deps.ps1 -DryRun
    .\scripts\setup_deps.ps1 -Profile full -WithWL
    .\scripts\setup_deps.ps1 -Profile minimal -Yes
    .\scripts\setup_deps.ps1 -Profile analytic -WithExtras   # + FORM/Fermat/ginsh/LoopTools inside WSL2
#>

[CmdletBinding()]
param(
    [ValidateSet("minimal", "analytic", "full")]
    [string]$Profile = "full",

    [ValidateSet("feynall-fast", "upstream")]
    [string]$Channel = "feynall-fast",

    [string]$WslDistro = "",
    [switch]$WithWL,
    [switch]$WithPySecDec,
    [switch]$DryRun,
    [switch]$Yes,
    [switch]$KeepBuild,
    # CLI tools go into WSL2. -WithWL also applies this choice to native Package-X.
    [switch]$WithExtras,
    [switch]$NoExtras
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot  = Split-Path -Parent $ScriptDir
$McpDir    = Join-Path $RepoRoot "plugins\feynall\mcp_server"
$ExtrasEnabled = (-not $NoExtras) -and ($WithExtras -or $Profile -eq "full")
$UseWsl = ($Profile -ne "minimal") -or $ExtrasEnabled
$ExtrasArgs = @("--no-extras")
if ($ExtrasEnabled) { $ExtrasArgs = @("--with-extras") }

function Find-WolframScriptWindows {
    if ($env:FEYNALL_WOLFRAMSCRIPT -and (Test-Path $env:FEYNALL_WOLFRAMSCRIPT)) {
        return $env:FEYNALL_WOLFRAMSCRIPT
    }
    $cmd = Get-Command wolframscript.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }

    foreach ($root in @(
        "C:\Program Files\Wolfram Research\Wolfram",
        "C:\Program Files\Wolfram Research\Mathematica"
    )) {
        if (Test-Path $root) {
            $versions = Get-ChildItem -Path $root -Directory | Sort-Object Name -Descending
            foreach ($v in $versions) {
                $cand = Join-Path $v.FullName "wolframscript.exe"
                if (Test-Path $cand) { return $cand }
            }
        }
    }
    $standalone = "C:\Program Files\Wolfram Research\WolframScript\wolframscript.exe"
    if (Test-Path $standalone) { return $standalone }
    return $null
}

function Get-DefaultWslDistro {
    param([string]$Preferred)
    $wsl = Get-Command wsl.exe -ErrorAction SilentlyContinue
    if (-not $wsl) { return $null }
    try {
        $raw = & wsl.exe -l -q 2>$null
        $distros = @($raw | ForEach-Object { ($_ -replace "`0", "").Trim() } | Where-Object { $_ -and $_ -notmatch "^docker-desktop" })
        if ($distros.Count -eq 0) { return $null }
        if ($Preferred -and ($distros -contains $Preferred)) { return $Preferred }
        $ubuntu = $distros | Where-Object { $_ -match "Ubuntu" } | Select-Object -First 1
        if ($ubuntu) { return $ubuntu }
        return $distros[0]
    } catch {
        return $null
    }
}

function Convert-ToWslPath {
    param([string]$WinPath)
    $full = [System.IO.Path]::GetFullPath($WinPath)
    if ($full -match "^([A-Za-z]):\\(.*)$") {
        $drive = $Matches[1].ToLowerInvariant()
        $rest  = $Matches[2] -replace "\\", "/"
        return "/mnt/$drive/$rest"
    }
    return $full -replace "\\", "/"
}

Write-Host "========================================================================"
Write-Host " FeynALL Smart Incremental Dependency Check (Windows — Zero Docker)"
Write-Host " Profile=$Profile Channel=$Channel DryRun=$DryRun"
Write-Host "========================================================================"

$NeedUv = $false
$NeedMcpSync = $false
$EstMB = 0

# 1. Check uv
$uvCmd = Get-Command uv.exe -ErrorAction SilentlyContinue
if (-not $uvCmd) { $uvCmd = Get-Command uv -ErrorAction SilentlyContinue }
if ($uvCmd) {
    Write-Host ("  [FOUND  ] uv               ({0})" -f $uvCmd.Source)
} else {
    Write-Host "  [MISSING] uv               (~30 MB) -> will install via astral.sh/uv/install.ps1"
    $NeedUv = $true
    $EstMB += 30
}

# 2. Check MCP venv
$venvExe = Join-Path $McpDir ".venv\Scripts\feynall-mcp.exe"
if (Test-Path $venvExe) {
    Write-Host ("  [FOUND  ] feynall-mcp venv ({0})" -f (Join-Path $McpDir ".venv"))
} else {
    Write-Host "  [MISSING] feynall-mcp venv (~60 MB) -> will sync via uv"
    $NeedMcpSync = $true
    $EstMB += 60
}

# 3. Check Windows Mathematica / Wolfram
$WolframBin = Find-WolframScriptWindows
if ($WolframBin) {
    Write-Host ("  [FOUND  ] wolframscript    ({0})" -f $WolframBin)
} else {
    Write-Host "  [INFO   ] wolframscript    not found on Windows (OK if using remote Linux SSH/Slurm or Wolfram Cloud MCP)"
}

# 4. Check WSL2 (needed for polymake / HyperFLINT / AMFlow C++ desolver on Windows when profile != minimal)
$ActiveDistro = $null
if ($UseWsl) {
    $ActiveDistro = Get-DefaultWslDistro -Preferred $WslDistro
    if ($ActiveDistro) {
        Write-Host ("  [FOUND  ] WSL2 distro      ({0})" -f $ActiveDistro)
    } else {
        Write-Host "  [MISSING] WSL2 Ubuntu      (~1.2 GB) -> required for native polymake/HyperFLINT/AMFlow C++ on Windows"
        Write-Host "            Run once in an Administrator PowerShell, then reboot:"
        Write-Host "              wsl --install -d Ubuntu-24.04"
    }
}

if ($DryRun) {
    Write-Host "------------------------------------------------------------------------"
    Write-Host (" [DRY-RUN] Windows-side incremental estimate: ~{0} MB" -f $EstMB)
    if ($ActiveDistro) {
        $wslScript = Convert-ToWslPath (Join-Path $ScriptDir "setup_deps.sh")
        Write-Host (" [DRY-RUN] Checking inside WSL2 ({0})..." -f $ActiveDistro)
        & wsl.exe -d $ActiveDistro -- bash $wslScript --profile $Profile --channel $Channel --dry-run @ExtrasArgs
    }
    Write-Host "------------------------------------------------------------------------"
    exit 0
}

if (-not $Yes -and ($NeedUv -or $NeedMcpSync)) {
    $ans = Read-Host "Install missing Windows components (~$EstMB MB)? [y/N]"
    if ($ans -notmatch "^(y|yes)$") {
        Write-Host "Aborted by user."
        exit 0
    }
}

# Install uv if missing
if ($NeedUv) {
    Write-Host "==> Installing uv..."
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

# Sync feynall-mcp venv if missing
if ($NeedMcpSync) {
    Write-Host "==> Syncing feynall-mcp Python environment..."
    & uv sync --directory $McpDir
}

# Delegate Linux-only math tools (polymake / HyperFLINT / AMFlow C++) cleanly into WSL2
if ($UseWsl) {
    if (-not $ActiveDistro) {
        Write-Warning "WSL2 is not yet installed. Install it once with 'wsl --install -d Ubuntu-24.04' (reboot), then re-run this script — or configure a remote Linux SSH profile in ~/.feynall/profiles.yaml."
    } else {
        $wslScript = Convert-ToWslPath (Join-Path $ScriptDir "setup_deps.sh")
        $wslArgs = @("--profile", $Profile, "--channel", $Channel)
        if ($Yes) { $wslArgs += "--yes" }
        if ($KeepBuild) { $wslArgs += "--keep-build" }
        $wslArgs += $ExtrasArgs
        Write-Host ("==> Running incremental setup inside WSL2 ({0})..." -f $ActiveDistro)
        & wsl.exe -d $ActiveDistro -- bash $wslScript @wslArgs

        if ($Profile -ne "minimal") {
            Write-Host "==> Installing transparent Windows <-> WSL2 polymake shim..."
            & uv run --directory $McpDir python -c "from feynall_mcp.shims.polymake_wsl_shim import install_polymake_wsl_shim; import json; print(json.dumps(install_polymake_wsl_shim(distro='$ActiveDistro'), indent=2))"
        }
    }
}

# Optional Mathematica package check/install
if ($WithWL) {
    if ($WolframBin) {
        $wlInstaller = Join-Path $ScriptDir "install_wl_packages.wl"
        Write-Host "==> Checking/installing missing Mathematica packages..."
        $previousExtras = $env:FEYNALL_WL_EXTRAS
        try {
            $env:FEYNALL_WL_EXTRAS = if ($ExtrasEnabled) { "1" } else { "0" }
            & $WolframBin -file $wlInstaller
        } finally {
            $env:FEYNALL_WL_EXTRAS = $previousExtras
        }
    } else {
        Write-Warning "-WithWL requested, but wolframscript.exe was not found on Windows."
    }
}

# Optional pySecDec (auxiliary cross-check of AMFlow-only masters): Linux/macOS/WSL2 only
if ($WithPySecDec) {
    Write-Warning ("-WithPySecDec: pySecDec builds integration libraries with GNU make + g++ and is not supported on native Windows. " +
        "Inside WSL2 run: bash scripts/setup_deps.sh --with-pysecdec, then route stage 'pysecdec_aux' to the WSL2 profile " +
        "(tools.pysecdec_python = ~/.feynall/venvs/pysecdec/bin/python).")
}

Write-Host "========================================================================"
Write-Host " FeynALL Windows incremental setup complete!"
Write-Host " Next: run 'env_doctor(mode=\"verify\")' in Antigravity / Codex / Claude."
Write-Host "========================================================================"
