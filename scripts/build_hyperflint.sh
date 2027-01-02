#!/usr/bin/env bash
# Keep setup_deps.sh and the CLI on the same implementation as marketplace installs.
_feynall_hf="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../plugins/feynall/scripts/build_hyperflint.sh"
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  exec bash "${_feynall_hf}" "$@"
fi
source "${_feynall_hf}"
unset _feynall_hf
