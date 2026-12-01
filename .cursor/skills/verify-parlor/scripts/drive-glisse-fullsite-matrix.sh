#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-glisse-fullsite-matrix.sh RUN}
export PARLOR_RUN="$run"
export PARLOR_MATRIX_OUT="${PARLOR_MATRIX_OUT:-$run/evidence/glisse-matrix}"
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-glisse-matrix.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" < .cursor/skills/verify-parlor/scripts/drivers/glisse_fullsite_matrix.py | tee "$run/evidence/glisse-matrix-trace.jsonl"
