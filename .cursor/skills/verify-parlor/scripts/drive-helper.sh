#!/usr/bin/env bash
set -euo pipefail
run=${1:?Usage: drive-helper.sh RUN}
.cursor/skills/verify-parlor/scripts/stack.py doctor "$run" > "$run/evidence/doctor-before-03.json"
cli_help="$run/evidence/03-cli-help.txt"
: > "$cli_help"
for help_arg in --help -h help; do
  printf '\n$ mapr %s\n' "$help_arg" >> "$cli_help"
  node --experimental-strip-types workers/xmtp-member/src/cli.ts "$help_arg" >> "$cli_help" 2>&1
done
python3 - "$cli_help" <<'PY'
import sys
text = open(sys.argv[1], encoding="utf-8").read()
for expected in ("Parlor mapr 命令行", "用法:", "可复制示例:", "机器模式:"):
    if expected not in text:
        raise SystemExit(f"mapr help missing {expected}")
PY
set +e
node --experimental-strip-types workers/xmtp-member/src/cli.ts unknown --json \
  > "$run/evidence/03-cli-unknown.json" 2> "$run/evidence/03-cli-unknown.err"
cli_status=$?
set -e
test "$cli_status" -eq 1
python3 - "$run/evidence/03-cli-unknown.json" "$run/evidence/03-cli-unknown.err" <<'PY'
import json, sys
stdout_text = open(sys.argv[1], encoding="utf-8").read().strip()
stderr_text = open(sys.argv[2], encoding="utf-8").read().strip()
row = json.loads(stdout_text or stderr_text)
assert row["ok"] is False and row["reason"] == "unknown_command" and row["command"] == "unknown", row
PY
.cursor/skills/verify-parlor/scripts/stack.py browser "$run" \
  < .cursor/skills/verify-parlor/scripts/drivers/local_helper.py | tee "$run/evidence/03-helper.jsonl"
