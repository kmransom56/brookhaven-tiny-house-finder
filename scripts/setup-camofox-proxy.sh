#!/usr/bin/env bash
# Install camofox.service proxy drop-in (Decodo backconnect + secrets file).
#
# Proxy stays OFF until ~/.camofox/proxy.env has PROXY_USERNAME and
# PROXY_PASSWORD filled in, then: sudo systemctl restart camofox.service
#
# Usage: ./scripts/setup-camofox-proxy.sh
# Remove: ./scripts/setup-camofox-proxy.sh --remove

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DROPIN_SRC="${ROOT}/scripts/deploy/camofox-proxy.conf"
DROPIN_DIR="/etc/systemd/system/camofox.service.d"
DROPIN_DST="${DROPIN_DIR}/proxy.conf"
PROXY_ENV="${HOME}/.camofox/proxy.env"
PROXY_EXAMPLE="${HOME}/.camofox/proxy.env.example"

if [[ "${1:-}" == "--remove" ]]; then
  if [[ -f "${DROPIN_DST}" ]]; then
    sudo rm -f "${DROPIN_DST}"
    echo "Removed ${DROPIN_DST}"
  else
    echo "No proxy drop-in installed."
  fi
  sudo systemctl daemon-reload
  sudo systemctl restart camofox.service
  echo "Camofox restarted without proxy drop-in."
  exit 0
fi

if [[ ! -f "${DROPIN_SRC}" ]]; then
  echo "Missing template: ${DROPIN_SRC}" >&2
  exit 1
fi

mkdir -p "${HOME}/.camofox"
if [[ ! -f "${PROXY_ENV}" ]]; then
  if [[ -f "${PROXY_EXAMPLE}" ]]; then
    cp "${PROXY_EXAMPLE}" "${PROXY_ENV}"
  else
    cat > "${PROXY_ENV}" <<'EOF'
PROXY_USERNAME=
PROXY_PASSWORD=
EOF
  fi
  chmod 600 "${PROXY_ENV}"
  echo "Created ${PROXY_ENV} (empty credentials — proxy disabled until filled)."
else
  chmod 600 "${PROXY_ENV}"
  echo "Using existing ${PROXY_ENV}"
fi

sudo mkdir -p "${DROPIN_DIR}"
sudo cp "${DROPIN_SRC}" "${DROPIN_DST}"
sudo chmod 644 "${DROPIN_DST}"
sudo systemctl daemon-reload
sudo systemctl restart camofox.service

echo ""
echo "Installed ${DROPIN_DST}"
echo "Geo: US / Georgia via gate.decodo.com:7000"
echo ""
if grep -qE '^PROXY_USERNAME=$|^PROXY_PASSWORD=$' "${PROXY_ENV}" 2>/dev/null; then
  echo "NEXT: Edit ${PROXY_ENV} with your Decodo username/password, then:"
  echo "  sudo systemctl restart camofox.service"
  echo "  ./scripts/verify-camofox-ip.sh"
else
  echo "Credentials present in ${PROXY_ENV}."
  echo "Verify egress: ./scripts/verify-camofox-ip.sh"
fi
