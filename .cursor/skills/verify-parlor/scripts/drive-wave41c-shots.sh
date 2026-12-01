#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-wave41c-shots.sh RUN}
repo_root=$(cd "$(dirname "$0")/../../../.." && pwd)
cd "$repo_root"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/wave41c_visual_shots.py | tee "$run/evidence/wave41c-shots.jsonl"
