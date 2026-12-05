#!/usr/bin/env bash
# Install Caddy from its official apt repository and serve deploy/Caddyfile on <ip>.sslip.io
# (build/DEPLOYMENT.md, sections 6 and 7.1). Run on the VM: bash deploy/install_caddy.sh
set -euo pipefail
A=/opt/lifecall/app
if ! command -v caddy >/dev/null; then
  sudo apt-get -y install debian-keyring debian-archive-keyring apt-transport-https curl gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -q && sudo apt-get -y install caddy
fi
ip=$(curl -s -H 'Metadata-Flavor: Google' \
  http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip)
echo "SITE_HOST=${ip//./-}.sslip.io" | sudo tee /etc/default/caddy >/dev/null
sudo mkdir -p /etc/systemd/system/caddy.service.d
printf '[Service]\nEnvironmentFile=/etc/default/caddy\n' | sudo tee /etc/systemd/system/caddy.service.d/site.conf >/dev/null
# The console is served from /var/www/lifecall: Caddy cannot read /opt/lifecall (the app user's home).
sudo rm -rf /var/www/lifecall && sudo mkdir -p /var/www && sudo cp -r "$A/web/dist" /var/www/lifecall
sudo chmod -R a+rX /var/www/lifecall
sudo sed 's/\r$//' "$A/deploy/Caddyfile" | sudo tee /etc/caddy/Caddyfile >/dev/null
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile --envfile /etc/default/caddy
sudo systemctl daemon-reload && sudo systemctl enable caddy >/dev/null 2>&1 && sudo systemctl restart caddy
sleep 3
echo "caddy: $(systemctl is-active caddy); site: https://${ip//./-}.sslip.io"
