#!/usr/bin/env bash
# Verify Camofox browser traffic egresses from your home IP (not a datacenter proxy).
#
# When Camofox runs locally with no PROXY_* env vars, its egress IP should match
# curl/ifconfig.me from the same machine — that IS your free "residential" IP.
#
# Usage: ./scripts/verify-camofox-ip.sh

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

CAMOFOX_URL="${CAMOFOX_URL:-http://localhost:9377}"

echo "=== Camofox egress IP check ==="

if env | rg -qi '^PROXY_'; then
  echo "WARNING: PROXY_* env vars are set in this shell — Camofox systemd unit may differ."
else
  echo "Shell: no PROXY_* vars (good for local home-IP mode)."
fi

echo -n "Host curl IP: "
HOST_IP="$(curl -sf https://api.ipify.org?format=json | python3 -c 'import sys,json; print(json.load(sys.stdin)["ip"])')"
echo "$HOST_IP"

if ! curl -sf "${CAMOFOX_URL}/health" >/dev/null 2>&1; then
  echo "Camofox not reachable at ${CAMOFOX_URL}" >&2
  exit 1
fi

if [[ ! -d .venv ]]; then
  echo "Missing .venv — cannot run Camofox tab test" >&2
  exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate

CAMOFOX_IP="$(
python3 <<'PY'
import asyncio
import json
import httpx

BASE = __import__("os").environ.get("CAMOFOX_URL", "http://localhost:9377")
USER = "verify-ip-check"

async def main():
    async with httpx.AsyncClient(timeout=90.0) as client:
        r = await client.post(
            f"{BASE.rstrip('/')}/tabs",
            json={"userId": USER, "sessionKey": "ip-verify", "url": "https://api.ipify.org?format=json"},
        )
        r.raise_for_status()
        tab_id = r.json()["tabId"]
        await client.post(
            f"{BASE.rstrip('/')}/tabs/{tab_id}/wait",
            json={"userId": USER, "timeout": 20000, "waitForNetwork": True},
        )
        r = await client.post(
            f"{BASE.rstrip('/')}/tabs/{tab_id}/evaluate",
            json={"userId": USER, "expression": "document.body.innerText"},
        )
        r.raise_for_status()
        body = r.json().get("result", "")
        await client.request("DELETE", f"{BASE.rstrip('/')}/tabs/{tab_id}", json={"userId": USER})
        data = json.loads(body)
        print(data["ip"])

asyncio.run(main())
PY
)"

echo "Camofox browser IP: $CAMOFOX_IP"

if [[ "$HOST_IP" == "$CAMOFOX_IP" ]]; then
  echo ""
  echo "PASS: Camofox egress matches your home IP ($HOST_IP)."
  echo "You already have a residential IP — paid Decodo/residential proxies are"
  echo "only needed for datacenter/VPS scraping or large-scale IP rotation."
  exit 0
fi

echo ""
echo "MISMATCH: Camofox ($CAMOFOX_IP) != host curl ($HOST_IP)."
echo "Check camofox.service for PROXY_* overrides or VPN routing."
exit 1
