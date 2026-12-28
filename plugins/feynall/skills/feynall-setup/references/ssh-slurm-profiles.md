# Compute Profiles & Remote SSH / Slurm Reference

FeynALL reads global profiles from `~/.feynall/profiles.yaml` and optional project overrides from `<workspace>/.feynall.json`. Never store secrets or SSH passphrases in either file — rely on `~/.ssh/config` + OS SSH agent with `BatchMode=yes`.

## Example `~/.feynall/profiles.yaml`
```yaml
default_profile: local
stage_routing:
  feynrules: local
  feynarts: local
  feyncalc: local
  ibp: lab-slurm         # fallback chain: [lab-slurm, wsl2-ubuntu, local]
  subtropica: local      # macOS HyperFLINT or Windows+WSL2 polymake shim
  amflow: lab-slurm      # heavy C++ ODE + IBP on Linux cluster

profiles:
  local:
    type: local
    wolframscript: auto
    max_threads: 4
    ascii_scratch_root: auto

  wsl2-ubuntu:
    type: wsl2
    distro: Ubuntu-24.04
    scratch_root: "~/.feynall/runs"   # MUST stay on native ext4
    tools:
      polymake: /usr/bin/polymake
      kira: /usr/local/bin/kira
      fermat: /opt/ferl7/fer64
      fire7: /opt/fire/FIRE7/bin/FIRE7

  lab-ssh:
    type: ssh
    host: hep-node01                  # alias in ~/.ssh/config
    scratch_root: "/scratch/$USER/feynall_runs"
    sync_method: auto                 # rsync if available, else tar-over-ssh
    env_init: "module load mathematica/14.2 gcc/13"
    tools:
      wolframscript: /opt/wolfram/14.2/Executables/wolframscript
      kira: /opt/hep/kira-3.1/bin/kira
      fermat: /opt/hep/ferl7/fer64
      fire7: /opt/hep/fire7/bin/FIRE7
      amflow_dir: /opt/hep/amflow-2.0
      blade_dir: /opt/hep/blade

  lab-slurm:
    type: slurm
    host: hpc-login.uni.edu
    scratch_root: "/scratch/$USER/feynall_runs"
    slurm:
      partition: physics
      account: qcd_group
      cpus_per_task: 16
      mem: "64G"
      time: "04:00:00"
      modules: ["mathematica/14.2", "gmp", "mpfr", "flint"]
      extra_sbatch: []
    tools:
      wolframscript: wolframscript
      kira: /shared/hep/bin/kira
      amflow_dir: /shared/hep/amflow-2.0
```

## Non-Blocking Job Protocol
1. Always offer `submit_job(..., dry_run=true)` first on expensive Slurm submissions so the user can inspect `job.sbatch` and resource requests.
2. `submit_job` stages inputs (with SHA-256 manifest), launches detached (`nohup setsid` or `sbatch --parsable`), and returns `job_id` immediately.
3. Poll progress cleanly with `job_status(workspace_dir, job_id, wait_seconds=15)` and inspect tails with `job_logs`.
4. Pull verified outputs (skipping multi-GB `kira.db`/`tmp/` scratch unless requested) via `job_fetch_outputs`.
5. Abort runaway jobs safely with `job_cancel`.
