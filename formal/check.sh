#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
PYTHONDONTWRITEBYTECODE=1 python3 formal/run.py --out formal/evidence-real.json >/dev/null
PYTHONDONTWRITEBYTECODE=1 python3 formal/run.py --mutate --out formal/evidence-mutation.json >/dev/null
echo "formal checks completed: real-code expectations and mutation expectations both satisfied"
