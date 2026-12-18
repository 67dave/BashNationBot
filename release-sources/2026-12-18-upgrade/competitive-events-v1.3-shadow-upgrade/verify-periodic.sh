#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS --quiet
python3 -I -B -c 'import sys,runpy;sys.path.insert(0,".");sys.argv=["upgrade.py","verify-periodic"];runpy.run_path("upgrade.py",run_name="__main__")'
