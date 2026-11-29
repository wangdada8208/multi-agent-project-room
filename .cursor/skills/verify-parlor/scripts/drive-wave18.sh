#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-wave18.sh RUN}
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-08.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/wave18_acceptance.py | tee "$run/evidence/08-wave18.jsonl"
