#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-wave45-48.sh RUN}
repo_root=$(cd "$(dirname "$0")/../../../.." && pwd)
cd "$repo_root"
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-12.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/wave45_48_invariants.py | tee "$run/evidence/12-wave45-48.jsonl"
