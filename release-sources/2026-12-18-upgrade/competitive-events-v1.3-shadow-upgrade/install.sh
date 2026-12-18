#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS --quiet
[[ ${1:-} == --infrastructure-approved-shadow-v13 ]]
python3 -I -B -c 'import sys,runpy;sys.path.insert(0,".");sys.argv=["upgrade.py",*sys.argv[1:]];runpy.run_path("upgrade.py",run_name="__main__")' install "$1"
