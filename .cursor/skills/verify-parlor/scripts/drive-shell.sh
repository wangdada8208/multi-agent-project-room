#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-shell.sh RUN}
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-06.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/shell_shortcuts.py | tee "$run/evidence/06-shell.jsonl"
