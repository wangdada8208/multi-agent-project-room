#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-loop-guard.sh RUN}
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-loop-guard.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/loop_guard.py | tee "$run/evidence/03-loop-guard.jsonl"
