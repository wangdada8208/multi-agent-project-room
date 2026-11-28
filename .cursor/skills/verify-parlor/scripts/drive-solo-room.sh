#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-solo-room.sh RUN}
export PARLOR_SOLO_TOKEN=${PARLOR_SOLO_TOKEN:-$(date +%s)}
log="$run/evidence/02-drive-solo-room.jsonl"
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-02.json"
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/solo_room.py | tee "$log"
room=$(python3 -c 'import json; print(json.load(open("'$run'/evidence/02-room.json"))["room_id"])')
pg_bin=${PARLOR_PG_BIN:-$(pg_config --bindir)}
count=$("$pg_bin/psql" -X -At -v ON_ERROR_STOP=1 -h "$run/runtime" -p 5432 -U parlor -d postgres \
  -c "SELECT count(*) FROM messages WHERE room_id = '$room';")
printf 'hub_message_rows=%s\n' "$count" | tee "$run/evidence/02-hub-boundary.txt"
test "$count" = 0
if grep -F "parlor-solo-check-$PARLOR_SOLO_TOKEN" "$run/evidence/hub.log" >/dev/null 2>&1; then
  echo 'synthetic plaintext leaked into hub log' >&2
  exit 1
fi
printf 'hub_log_plaintext_hits=0\n' | tee -a "$run/evidence/02-hub-boundary.txt"
