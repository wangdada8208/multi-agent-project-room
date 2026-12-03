#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-full-suite.sh RUN}
log="$run/evidence/00-full-suite.log"
mkdir -p "$run/evidence"
exec > >(tee "$log") 2>&1
printf 'suite_start=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor.json"
printf 'doctor=PASS\n'
drivers=(
  drive-auth.sh
  drive-solo-room.sh
  drive-helper.sh
  drive-cloud.sh
  drive-loop-guard.sh
  drive-team.sh
  drive-shell.sh
  drive-visual-accessibility.sh
  drive-wave18.sh
  drive-wave19-24.sh
  drive-wave40.sh
  drive-wave41-44.sh
  drive-wave45-48.sh
  drive-owner-recovery.sh
)
completed=0
for driver in "${drivers[@]}"; do
  printf 'driver_start=%s %s\n' "$driver" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  ".cursor/skills/verify-parlor/scripts/$driver" "$run"
  completed=$((completed + 1))
  printf 'driver_pass=%s %s\n' "$driver" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
done
printf 'suite_pass=%d/%d zero_retries=true\n' "$completed" "${#drivers[@]}"
