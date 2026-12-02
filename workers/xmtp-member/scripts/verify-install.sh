#!/usr/bin/env bash
# Worker-local acceptance entrypoint. The implementation and checks live in the
# repository-root installer verifier so packaging, frontend install script, and
# uninstall behavior stay in one place.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec bash "$SCRIPT_DIR/../../../scripts/verify-install.sh" "$@"
