#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-wave41-44.sh RUN}
repo_root=$(cd "$(dirname "$0")/../../../.." && pwd)
cd "$repo_root"
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-11.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/wave41_44_invariants.py | tee "$run/evidence/11-wave41-44.jsonl"
