#!/usr/bin/env bash
# One-time VM set-up for the caller worker (DEPLOYMENT.md, section 6, first part).
# Caddy, Node and the API are added when the back end lands.
# Usage (on the VM): sudo bash vm_setup.sh /tmp/lifecall.tgz
set -euo pipefail
BUNDLE="${1:?path to lifecall.tgz}"

apt-get update -q
apt-get -y -q install git curl build-essential

if ! systemctl list-unit-files | grep -q google-cloud-ops-agent; then
  curl -sSO https://dl.google.com/cloudagents/add-google-cloud-ops-agent-repo.sh
  bash add-google-cloud-ops-agent-repo.sh --also-install
fi

id lifecall >/dev/null 2>&1 || useradd --system --create-home --home-dir /opt/lifecall --shell /bin/bash lifecall
[ -x /opt/lifecall/.local/bin/uv ] || sudo -iu lifecall bash -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'

install -d -o lifecall -g lifecall /opt/lifecall/app
sudo -u lifecall tar -xzf "$BUNDLE" -C /opt/lifecall/app
cd /opt/lifecall/app
sudo -u lifecall /opt/lifecall/.local/bin/uv sync --frozen --python 3.12 --no-dev
install -d -o lifecall -g lifecall /opt/lifecall/app/data/calls

cp deploy/lifecall-secrets.service deploy/lifecall-caller.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now lifecall-secrets
systemctl enable --now lifecall-caller
