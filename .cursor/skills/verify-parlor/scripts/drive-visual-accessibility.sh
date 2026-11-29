#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-visual-accessibility.sh RUN}
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-07.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/visual_accessibility.py | tee "$run/evidence/07-visual-accessibility.jsonl"
