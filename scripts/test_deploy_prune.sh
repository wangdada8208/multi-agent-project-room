#!/usr/bin/env bash
set -euo pipefail
shopt -s nullglob dotglob

repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
deploy_script="$repo_root/scripts/deploy.sh"
function_source=$(awk '
  /^prune_old_backups\(\) \(/ { capture=1 }
  capture { print }
  capture && /^\)$/ { exit }
' "$deploy_script")
[[ "$function_source" == prune_old_backups* ]] || { echo 'Could not extract prune_old_backups from deploy.sh' >&2; exit 1; }
eval "$function_source"

fail() {
  echo "test_deploy_prune.sh: $1" >&2
  exit 1
}

make_backup() {
  local target=$1 name=$2 timestamp=$3
  mkdir -p "$target/backups/$name"
  touch -t "$timestamp" "$target/backups/$name"
}

create_seven_backups() {
  local target=$1
  make_backup "$target" alpha 202601010000
  make_backup "$target" zulu 202601020000
  make_backup "$target" mike 202601030000
  make_backup "$target" bravo 202601040000
  make_backup "$target" charlie 202601050000
  make_backup "$target" delta 202601060000
  make_backup "$target" echo 202601070000
}

count_real_backup_dirs() {
  local root=$1 count=0 candidate
  for candidate in "$root"/*; do
    if [[ -d "$candidate" && ! -L "$candidate" ]]; then
      count=$((count + 1))
    fi
  done
  echo "$count"
}

workspace=$(mktemp -d)
trap 'rm -rf -- "$workspace"' EXIT

outside="$workspace/outside"
mkdir -p "$outside/keep"
target="$workspace/basic target"
mkdir -p "$target/backups"
create_seven_backups "$target"
ln -s "$outside" "$target/backups/symlink-backup"

if ! output=$(prune_old_backups "$target" 2>&1); then
  fail "prune_old_backups failed unexpectedly: $output"
fi
[[ ! -e "$target/backups/alpha" ]] || fail 'oldest backup alpha was not pruned'
[[ ! -e "$target/backups/zulu" ]] || fail 'second-oldest backup zulu was not pruned'
for name in mike bravo charlie delta echo; do
  [[ -d "$target/backups/$name" ]] || fail "newest backup $name was not kept"
done
[[ -L "$target/backups/symlink-backup" ]] || fail 'symlink backup entry was removed'
[[ -d "$outside/keep" ]] || fail 'symlink target outside backups was affected'
[[ "$(count_real_backup_dirs "$target/backups")" == 5 ]] || fail 'exactly five real backups were not kept'
[[ "$output" == *'pruned_backups=2'* ]] || fail "summary missed pruned count: $output"
[[ "$output" == *'kept_backups=5'* ]] || fail "summary missed kept count: $output"
[[ "$output" == *'root_available='* ]] || fail "summary missed root free space: $output"

linked_target="$workspace/linked-target"
real_backups="$workspace/real-backups"
mkdir -p "$linked_target" "$real_backups/keep"
ln -s "$real_backups" "$linked_target/backups"
if output=$(prune_old_backups "$linked_target" 2>&1); then
  fail 'prune_old_backups accepted a symlinked backups directory'
fi
[[ -d "$real_backups/keep" ]] || fail 'contents behind a symlinked backups directory were affected'
[[ "$output" == *'refusing an unsafe backups directory'* ]] || fail "symlink refusal was not reported: $output"

newline_target="$workspace/newline-target"
mkdir -p "$newline_target/backups"
create_seven_backups "$newline_target"
newline_name=$(printf 'bad\nname')
newline_dir="$newline_target/backups/$newline_name"
mkdir "$newline_dir"
if output=$(prune_old_backups "$newline_target" 2>&1); then
  fail 'prune_old_backups accepted a backup directory name containing a newline'
fi
for name in alpha zulu mike bravo charlie delta echo; do
  [[ -d "$newline_target/backups/$name" ]] || fail "unsafe newline case wrongly removed $name"
done
[[ -d "$newline_dir" ]] || fail 'newline-named directory was removed'
[[ "$(count_real_backup_dirs "$newline_target/backups")" == 8 ]] || fail 'unsafe newline case did not leave all real backups in place'
[[ "$output" == *'newline'* ]] || fail "newline refusal was not reported: $output"

echo 'deploy prune retention tests passed'
