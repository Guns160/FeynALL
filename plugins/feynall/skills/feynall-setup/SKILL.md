---
name: feynall-setup
description: Diagnose and configure the local, WSL2, macOS Apple Silicon, or remote SSH/Slurm HEP compute environment for FeynALL, including Mathematica/wolframscript, FeynRules, FeynArts, FeynCalc, Kira, FIRE6/7, Blade, SubTropica (polymake/HyperFLINT), AMFlow 1.x/2.0, and companion Wolfram Cloud/Local MCP servers. Use when setting up FeynALL, troubleshooting missing tools or non-ASCII Windows paths, configuring compute profiles, or checking Apple Silicon Kira safety.
---

# FeynALL Environment Setup & Diagnostics

Use this skill to verify the user's HEP toolchain, configure `~/.feynall/profiles.yaml` and `.feynall.json`, set up Windows WSL2 or macOS fixes, and connect Wolfram's official MCP servers cleanly.

## Step 1: Run Environment Diagnostics
1. Call `env_doctor(mode="verify")` (or `mode="quick"` if the user asks for a fast check without live kernel probes).
2. Read the structured `host`, `tools`, `unsafe_alerts`, `recommended_routing`, and `fix_commands` fields.
3. Also check MCP resource `feynall://profiles` or call `profile_manage(action="list")` to inspect existing compute profiles (`local`, `wsl2`, `ssh`, `slurm`).

## Step 2: Apply OS-Specific Guardrails
- **Windows 10/11 (primary target)**: See `references/windows-wsl2.md`.
  - Never use `MathKernel.exe` or `WolframKernel.exe` for stdio streams; `feynall-mcp` selects `wolframscript.exe` (or `math.exe -noprompt`).
  - If the workspace contains non-ASCII folders (e.g., Chinese paths like `E:/SFQCDtoHQET/程序/...`), reassure the user that FeynALL automatically encodes `.wl` string literals with `\:xxxx` ASCII escapes and stages C++/Perl tools (`polymake`, Kira, FIRE7) inside ASCII scratch directories.
  - If SubTropica needs `polymake` on Windows, offer to run `env_doctor(mode="verify", install_wsl_shims=true)` to generate the ASCII `polymake-wsl.cmd` shim and print the `ConfigureSubTropica[PolymakePath -> ...]` command.
  - Ensure Kira and FIRE7 always run in WSL2 native **ext4** (`~/.feynall/runs/`), never on `/mnt/*` (9P DrvFS causes severe slowdowns and SQLite locking issues).
- **macOS Apple Silicon (`arm64`) & Intel (`x86_64`)**: See `references/macos-arm64.md`.
  - Check `/Applications/Wolfram.app` (14.1–15+) vs `/Applications/Mathematica.app` (≤14.0) and flag any `~/Library/Mathematica` vs `~/Library/Wolfram` package split.
  - Inspect `unsafe_alerts`: if unpatched Kira 3.1 on `arm64` fails the 8-identity arithmetic probe (`status == "UNSAFE_ARITHMETIC"`), warn the user clearly and route IBP to patched Kira, FIRE7 (Docker), Blade, or a remote Linux profile.
  - Check `HyperFLINT` Gatekeeper quarantine and give the exact `xattr -dr com.apple.quarantine` fix if flagged.
- **Remote Linux SSH / Slurm HPC Clusters**: See `references/ssh-slurm-profiles.md`.
  - Configure non-interactive OpenSSH keys (`~/.ssh/config` + `BatchMode=yes`), never asking for passwords or private keys in chat.
  - Test connectivity via `profile_manage(action="test", profile_name="<name>")` and set stage routing with `profile_manage(action="set_routing", stage_routing={...})`.

## Step 3: Companion Wolfram Official MCP Setup (3-Tier Cooperation)
Check the active tool list to see which Wolfram MCP tiers are already connected, and consult `references/wolfram-tiers.md`:
- **Tier A (`feynall` local MCP)**: Already active — works with Mathematica 12.1–15+ and runs all HEP stages.
- **Tier B (Wolfram Cloud MCP, `https://agenttools.wolfram.com/mcp`)**: If absent, offer concise setup steps for the user's host (Claude Connector / `claude mcp add --transport http wolfram https://agenttools.wolfram.com/mcp` / ChatGPT App / `~/.codex/config.toml`) for fast stateless WL docs and PolyLog/MZV sanity checks.
- **Tier C (Wolfram Local MCP `Wolfram/AgentTools`, Mathematica 15.0+ only)**: If the doctor detects Mathematica 15.0+, optionally suggest `PacletSymbol["Wolfram/AgentTools", "Wolfram`AgentTools`InstallMCPServer"][...]` for `.nb` notebook I/O and `CodeInspector`.

## Output Format
Present a concise status table (Tool | Status | Backend | Version | Action Needed), the active stage-to-profile routing map, and exact next commands to resolve any missing or unsafe components.
