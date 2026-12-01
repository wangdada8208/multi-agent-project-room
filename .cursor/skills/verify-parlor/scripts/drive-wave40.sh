#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-wave40.sh RUN}
repo_root=$(cd "$(dirname "$0")/../../../.." && pwd)
cd "$repo_root"
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-10.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/wave40_invariants.py | tee "$run/evidence/10-wave40.jsonl"
