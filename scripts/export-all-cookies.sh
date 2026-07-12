#!/usr/bin/env bash
# Export cookies for primary consumer portals (Realtor + Zillow Brookhaven).
#
# Usage:
#   ./scripts/export-all-cookies.sh
#
# Opens Camofox for each portal in sequence; complete login/CAPTCHA between prompts.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

HELPER="$ROOT/scripts/camofox-login-helper.py"

if [[ ! -x "$HELPER" && ! -f "$HELPER" ]]; then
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

echo "=== Export cookies: realtor + zillow_brookhaven ==="
echo "Camofox: ${CAMOFOX_URL}"
echo "Cookies: ${CAMOFOX_COOKIE_DIR:-$HOME/.camofox/cookies}/"
echo ""

export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
FAILED=0
for PLATFORM in realtor zillow_brookhaven; do
  if ! python3 "$HELPER" "$PLATFORM"; then
    FAILED=$((FAILED + 1))
  fi
done

echo ""
if [[ "$FAILED" -eq 0 ]]; then
  echo "All exports completed successfully."
  exit 0
fi

echo "$FAILED platform(s) had validation warnings — check output above."
exit 1
