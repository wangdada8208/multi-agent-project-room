#!/usr/bin/env bash
set -euo pipefail
umask 077
: "${IMAGE_TAG:?An immutable image tag is required}"
[[ "$IMAGE_TAG" =~ ^[a-f0-9]{40}$ ]] || { echo 'Invalid image tag' >&2; exit 1; }
docker info >/dev/null || { echo 'Runner requires configured Docker access; socket permissions will not be changed.' >&2; exit 1; }
if docker compose version >/dev/null 2>&1; then
  dc=(docker compose)
elif command -v docker-compose >/dev/null && docker-compose version >/dev/null 2>&1; then
  dc=(docker-compose)
else
  echo 'No working Docker Compose command is available' >&2
  exit 1
fi
export MAPR_COMPOSE_COMMAND="${dc[*]}"
target=${MAPR_DEPLOY_DIR:-/opt/multi-agent-project-room}
[[ -f "$target/.env" && -f "$target/docker-compose.yml" ]] || { echo 'Initialize server configuration separately before deploying.' >&2; exit 1; }
backup="$target/backups/$(date -u +%Y%m%dT%H%M%SZ)-$IMAGE_TAG"
mkdir -p "$backup"
cp "$target/docker-compose.yml" "$backup/docker-compose.yml"
cp "$target/.env" "$backup/.env"
chmod 600 "$backup/.env"
cd "$target"
"${dc[@]}" exec -T postgres pg_dump -U postgres -d agent_room -Fc > "$backup/database.dump"
[[ -s "$backup/database.dump" ]] || { echo 'Database backup is empty' >&2; exit 1; }
# Preserve the exact running images, independent of mutable latest tags.
backend_id=$("${dc[@]}" ps -q backend)
frontend_id=$("${dc[@]}" ps -q frontend)
[[ -n "$backend_id" && -n "$frontend_id" ]] || { echo 'No running release to roll back to' >&2; exit 1; }
backend_image=$(docker inspect --format '{{.Image}}' "$backend_id")
frontend_image=$(docker inspect --format '{{.Image}}' "$frontend_id")
# Server routing can use a different port from the development default.
# Preserve the running frontend port instead of colliding with another service.
frontend_port=$(docker inspect --format '{{range (index .HostConfig.PortBindings "80/tcp")}}{{println .HostPort}}{{end}}' "$frontend_id")
[[ "$frontend_port" =~ ^[0-9]+$ && "$frontend_port" -ge 1 && "$frontend_port" -le 65535 ]] || { echo 'Expected exactly one published frontend HTTP port' >&2; exit 1; }
export MAPR_FRONTEND_PORT="$frontend_port"
echo "Preserving frontend HTTP port: $frontend_port"
printf 'services:\n  backend:\n    image: %s\n  frontend:\n    image: %s\n' "$backend_image" "$frontend_image" > "$backup/images.yml"
migration_started=false
rollback() {
  if [[ "$migration_started" == true ]]; then
    # e50 explicitly rejects in-place downgrade/new-old writer coexistence.
    # A failed migration can also have partially committed on some backends.
    "${dc[@]}" stop backend || echo 'Could not stop backend; operator intervention required.' >&2
    echo "Migration attempted. Backend remains stopped; review schema and restore the database backup into a separate shadow before recovery: $backup/database.dump" >&2
    echo 'Database is not automatically downgraded. Previous images are not restarted against an unverified schema.' >&2
    return
  fi
  echo "Deployment failed. Restoring previous images; database backup: $backup/database.dump" >&2
  cp "$backup/docker-compose.yml" "$target/docker-compose.yml"
  cp "$backup/.env" "$target/.env"
  "${dc[@]}" -f docker-compose.yml -f "$backup/images.yml" up -d --no-build backend frontend || echo 'Image rollback failed; operator intervention required.' >&2
  echo 'Database is not automatically downgraded. Review migration compatibility before restoring data.' >&2
}
trap rollback ERR
# Preserve current credentials; configure only the public build/Compose fields.
python3 - <<'PYCONFIG'
import os, re, subprocess
from pathlib import Path
p = Path('.env')
raw = p.read_text()
address = os.environ.get('VITE_XMTP_WORKER_ADDRESS', '')
xmtp_env = os.environ.get('VITE_XMTP_ENV', '')
if not re.fullmatch(r'0x[0-9a-fA-F]{40}', address) or xmtp_env not in ('dev', 'production', 'local'):
    raise SystemExit('Valid public worker address and matching XMTP environment required')

# Pre-flight secret validation: ensure production cannot start with insecure defaults or placeholders
is_synthetic = bool(re.search(r'^SYNTHETIC=1', raw, re.M) or os.environ.get('SYNTHETIC') == '1')
if not is_synthetic:
    INSECURE_SECRET_BLACKLIST = {
        'dev-change-me',
        'change-me-before-production',
        'change-me',
        'changeme',
        'replace-me',
        'replace-with-openssl-rand-hex-32-in-production',
        'your-secret-key',
        'placeholder',
        'secret',
        'admin',
        'password',
        'default',
        'example',
    }
    auth_match = re.search(r'^MAPR_AUTH_SECRET_KEY=(.*)$', raw, re.M)
    auth_key = os.environ.get('MAPR_AUTH_SECRET_KEY') or (auth_match.group(1) if auth_match else '')
    if auth_key.startswith('"') and auth_key.endswith('"'):
        auth_key = auth_key[1:-1]
    elif auth_key.startswith("'") and auth_key.endswith("'"):
        auth_key = auth_key[1:-1]
    stripped = auth_key.strip()
    if not stripped or auth_key != stripped:
        raise SystemExit('MAPR_AUTH_SECRET_KEY must not contain leading or trailing whitespace and cannot be empty')
    if len(stripped) < 32:
        raise SystemExit('MAPR_AUTH_SECRET_KEY must be configured with >=32 chars in non-development environments')
    if stripped.lower() in INSECURE_SECRET_BLACKLIST:
        raise SystemExit(f"MAPR_AUTH_SECRET_KEY cannot use known insecure placeholder '{stripped}'")
    if len(set(stripped)) < 4:
        raise SystemExit('MAPR_AUTH_SECRET_KEY has insufficient character entropy (must contain at least 4 unique characters)')

values = {'VITE_XMTP_WORKER_ADDRESS': address, 'VITE_XMTP_ENV': xmtp_env, 'MAPR_FRONTEND_PORT': os.environ['MAPR_FRONTEND_PORT'], 'MAPR_ENVIRONMENT': 'production'}
OPTIONAL_AUTH_KEYS = (
    'VITE_GOOGLE_CLIENT_ID',
    'MAPR_GOOGLE_CLIENT_ID',
    'MAPR_GOOGLE_JWKS_URL',
    'MAPR_OAUTH_HTTP_PROXY',
    'MAPR_EMAIL_PROVIDER',
    'MAPR_EMAIL_FROM_ADDRESS',
    'MAPR_EMAIL_FROM_NAME',
    'MAPR_EMAIL_WORKER_URL',
    'MAPR_EMAIL_WORKER_SECRET',
    'MAPR_EMAIL_API_URL',
    'MAPR_EMAIL_API_KEY',
    'MAPR_SMTP_HOST',
    'MAPR_SMTP_PORT',
    'MAPR_SMTP_USERNAME',
    'MAPR_SMTP_PASSWORD',
    'MAPR_SMTP_USE_SSL',
)
for opt_key in OPTIONAL_AUTH_KEYS:
    opt_val = os.environ.get(opt_key, '')
    if opt_val and '\n' not in opt_val and '\r' not in opt_val:
        values[opt_key] = opt_val
if not re.search(r'^MAPR_DATABASE_PASSWORD=.+$', raw, re.M):
    password = subprocess.check_output(os.environ['MAPR_COMPOSE_COMMAND'].split() + ['exec', '-T', 'postgres', 'printenv', 'POSTGRES_PASSWORD'], text=True).strip()
    if not re.fullmatch(r'[A-Za-z0-9_~.-]+', password):
        raise SystemExit('Existing database password requires explicit URI encoding; refusing to change it')
    values['MAPR_DATABASE_PASSWORD'] = password
for key, value in values.items():
    raw = re.sub(r'^' + re.escape(key) + r'=.*$', lambda _m, k=key, v=value: f'{k}={v}', raw, flags=re.M) if re.search(r'^' + re.escape(key) + r'=', raw, re.M) else raw.rstrip() + '\n' + key + '=' + value + '\n'
temp = p.with_suffix('.release.tmp')
temp.write_text(raw)
temp.chmod(0o600)
temp.replace(p)
PYCONFIG
cp "${MAPR_RELEASE_DIR:-$GITHUB_WORKSPACE}/docker-compose.yml" "$target/docker-compose.yml"
"${dc[@]}" config --quiet
release_images=(
  "ghcr.io/wangdada8208/multi-agent-project-room-backend:$IMAGE_TAG"
  "ghcr.io/wangdada8208/multi-agent-project-room-frontend:$IMAGE_TAG"
)
if docker image inspect "${release_images[@]}" >/dev/null 2>&1; then
  echo "Using already downloaded immutable images: $IMAGE_TAG"
else
  if [[ -n "${MAPR_IMAGE_ARCHIVE:-}" && -f "$MAPR_IMAGE_ARCHIVE" ]]; then
    docker load -i "$MAPR_IMAGE_ARCHIVE" || echo 'Release image archive load failed; checking local images.' >&2
  fi
  if docker image inspect "${release_images[@]}" >/dev/null 2>&1; then
    echo "Using local immutable images: $IMAGE_TAG"
  else
    MAPR_PULL_RETRIES=${MAPR_PULL_RETRIES:-3}
    MAPR_PULL_RETRY_DELAY=${MAPR_PULL_RETRY_DELAY:-5}
    if [[ ! "$MAPR_PULL_RETRIES" =~ ^[1-9][0-9]*$ || ! "$MAPR_PULL_RETRY_DELAY" =~ ^(0|[1-9][0-9]*)$ ]]; then
      echo 'Invalid image pull retry settings' >&2
      false
    fi
    attempt=1
    until "${dc[@]}" pull backend frontend; do
      if (( attempt >= MAPR_PULL_RETRIES )); then
        echo "Image pull failed after $attempt attempts" >&2
        false
      fi
      delay=$((MAPR_PULL_RETRY_DELAY * attempt))
      echo "Image pull attempt $attempt failed; retrying in ${delay}s" >&2
      sleep "$delay"
      attempt=$((attempt + 1))
    done
  fi
fi
# All writers sharing this database must be stopped during the maintenance
# window. This command stops this Compose project's Hub; external Hubs require
# the operator's coordinated stop before invoking this script.
"${dc[@]}" stop backend
migration_started=true
"${dc[@]}" run --rm --no-deps backend python3 -m alembic -c /app/alembic.ini upgrade head
"${dc[@]}" up -d --no-build backend frontend
# Wait for the nginx master if the frontend container just started.
for attempt in {1..5}; do
  if "${dc[@]}" exec -T frontend nginx -s reload; then break; fi
  (( attempt < 5 )) || { echo 'Frontend nginx reload failed' >&2; false; }
  sleep 1
done
healthy=false
for attempt in {1..20}; do
  if curl --fail --silent --max-time 5 "http://127.0.0.1:$frontend_port/ready" >/dev/null; then healthy=true; break; fi
  sleep 2
done
[[ "$healthy" == true ]] || { echo 'Readiness check failed' >&2; false; }
trap - ERR

prune_old_backups() (
  shopt -s nullglob dotglob
  local target_dir=${1:-}
  while [[ "$target_dir" != / && "$target_dir" == */ ]]; do
    target_dir=${target_dir%/}
  done
  local backup_root="$target_dir/backups"
  local -a backup_dirs=()
  local unsafe_name=false
  local unsafe_seen=false
  local pruned=0
  local kept=0
  local total newest_first old_dir old_name available

  collect_backup_dirs() {
    backup_dirs=()
    unsafe_name=false
    local candidate
    for candidate in "$backup_root"/*; do
      if [[ -d "$candidate" && ! -L "$candidate" ]]; then
        [[ "$candidate" != *$'\n'* ]] || unsafe_name=true
        backup_dirs+=("$candidate/")
      fi
    done
  }

  print_cleanup_summary() {
    available=$(df -h / 2>/dev/null | awk 'NR==2 {print $4}' || true)
    echo "Post-deploy cleanup: pruned_backups=$pruned kept_backups=$kept root_available=${available:-unknown}"
  }

  if [[ -z "$target_dir" || "$target_dir" != /* || "$target_dir" == / || "$target_dir" == *$'\n'* ]]; then
    echo 'Post-deploy cleanup: refusing an unsafe deployment target; no backups pruned' >&2
    print_cleanup_summary
    return 1
  fi

  if [[ ! -e "$backup_root" && ! -L "$backup_root" ]]; then
    print_cleanup_summary
    return 0
  fi

  if [[ ! -d "$backup_root" || ! -r "$backup_root" || ! -x "$backup_root" || -L "$backup_root" ]] ||
     [[ "$(realpath -e -- "$backup_root" 2>/dev/null)" != "$backup_root" ]]; then
    echo 'Post-deploy cleanup: refusing an unsafe backups directory; no backups pruned' >&2
    print_cleanup_summary
    return 1
  fi

  collect_backup_dirs
  total=${#backup_dirs[@]}
  kept=$total
  if [[ "$unsafe_name" == true ]]; then
    echo 'Post-deploy cleanup: refusing a backup directory name containing a newline; no backups pruned' >&2
    print_cleanup_summary
    return 1
  fi

  if (( total > 5 )); then
    if ! newest_first=$(ls -1dt --quoting-style=literal -- "${backup_dirs[@]}" 2>/dev/null); then
      echo 'Post-deploy cleanup: could not sort backups; no backups pruned' >&2
      print_cleanup_summary
      return 1
    fi
    while IFS= read -r old_dir; do
      old_name=
      if [[ "$old_dir" == "$backup_root/"* ]]; then
        old_name=${old_dir#"$backup_root/"}
        old_name=${old_name%/}
      fi
      if [[ -z "$old_name" || "$old_name" == */* ]] ||
         [[ ! "$old_dir" =~ ^$target_dir/backups/[^/]+/$ ]] ||
         [[ -L "${old_dir%/}" || ! -d "$old_dir" ]] ||
         [[ "$(realpath -e -- "${old_dir%/}" 2>/dev/null)" != "${old_dir%/}" ]]; then
        echo 'Post-deploy cleanup: refusing an unexpected backup path; stopping backup pruning' >&2
        unsafe_seen=true
        break
      fi
      if rm -rf --one-file-system -- "$old_dir"; then
        pruned=$((pruned + 1))
      else
        echo 'Post-deploy cleanup: could not remove an old backup directory' >&2
      fi
    done < <(printf '%s\n' "$newest_first" | tail -n +6)
    collect_backup_dirs
    kept=${#backup_dirs[@]}
  fi

  print_cleanup_summary
  [[ "$unsafe_seen" == false ]]
)
"${dc[@]}" ps
python3 - "$backup" <<'PYPERM'
import sys
from pathlib import Path
for name in ('database.dump', '.env'):
    print(f'Backup permissions ({name}): {Path(sys.argv[1], name).stat().st_mode & 0o777:o}')
PYPERM
docker container prune -f || true
docker image prune -a -f || true
docker builder prune -a -f >/dev/null 2>&1 || true
prune_old_backups "$target" || true
echo "Deployment healthy. Backup retained at $backup"
