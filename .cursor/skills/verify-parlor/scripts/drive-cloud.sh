#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-cloud.sh RUN}
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-04.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/cloud_agent.py | tee "$run/evidence/04-cloud.jsonl"
