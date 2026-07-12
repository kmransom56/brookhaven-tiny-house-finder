#!/usr/bin/env bash
# Interactive cookie harvest via Camofox (free home-IP path).
#
# Opens a Camofox browser tab for the target portal. Complete login/CAPTCHA
# in the Camofox window (noVNC: http://localhost:6080), then cookies export
# from the Camofox persistence profile to ~/.camofox/cookies/.
#
# Usage:
#   ./scripts/camofox-login-helper.sh                    # realtor.com (default)
#   ./scripts/camofox-login-helper.sh zillow_brookhaven
#   ./scripts/camofox-login-helper.sh --list
#   ./scripts/camofox-login-helper.sh --all
#   ./scripts/camofox-login-helper.sh --export-only realtor
#
# Requires: Camofox on localhost:9377, project venv, graphical/noVNC session.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

HELPER="$ROOT/scripts/camofox-login-helper.py"

if [[ ! -f "$HELPER" ]]; then
  echo "Missing $HELPER" >&2
  exit 1
fi

if [[ ! -d .venv ]]; then
  echo "Missing .venv — run: uv venv && uv pip install -r requirements.txt" >&2
  exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate

CAMOFOX_URL="${CAMOFOX_URL:-http://localhost:9377}"
if ! curl -sf "${CAMOFOX_URL}/health" >/dev/null 2>&1; then
  echo "Camofox is not reachable at ${CAMOFOX_URL}" >&2
  echo "Start it first (e.g. systemctl start camofox.service) and retry." >&2
  exit 1
fi

echo "=== Camofox login helper (free home-IP path) ==="
echo "Camofox: ${CAMOFOX_URL}"
echo "Cookies: ${CAMOFOX_COOKIE_DIR:-$HOME/.camofox/cookies}/"
echo "noVNC:   ${CAMOFOX_NOVNC_URL:-http://localhost:6080/vnc.html?autoconnect=true}"
echo ""
echo "Your traffic egresses from your home/residential IP — no paid proxy required"
echo "when Camofox runs locally without PROXY_* env vars."
echo ""

export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec python3 "$HELPER" "$@"
