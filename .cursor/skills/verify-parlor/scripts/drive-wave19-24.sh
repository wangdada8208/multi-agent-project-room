#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-wave19-24.sh RUN}
repo_root=$(cd "$(dirname "$0")/../../../.." && pwd)
cd "$repo_root"
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-09.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/wave19_24_invariants.py | tee "$run/evidence/09-wave19-24.jsonl"
