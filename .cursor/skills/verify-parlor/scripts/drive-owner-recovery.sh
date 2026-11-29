#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-owner-recovery.sh RUN}
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-02-recovery.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/owner_recovery.py | tee "$run/evidence/02-owner-recovery.jsonl"
