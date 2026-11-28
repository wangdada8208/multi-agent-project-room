#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-team.sh RUN}
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-05.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/team_invites.py | tee "$run/evidence/05-team.jsonl"
