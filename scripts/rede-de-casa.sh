#!/usr/bin/env bash
# Tells the app which public addresses belong to the home connection.
# Usage: rede-de-casa.sh              update now
#        rede-de-casa.sh instalar     also update every 2 minutes (crontab)
#        rede-de-casa.sh remover
set -euo pipefail
NAME=conversor33
SELF="$(readlink -f "$0")"
MARK="# conversor33-rede-de-casa"

update() {
  local networks
  # One line per network: the IPv4 address, and the IPv6 /64 shared by the house.
  networks="$(tailscale netcheck --format=json 2>/dev/null | python3 -I -c '
import ipaddress, json, sys
report = json.load(sys.stdin)
for key, size in (("GlobalV4", 32), ("GlobalV6", 64)):
    value = report.get(key) or ""
    host = value.rsplit(":", 1)[0].strip("[]")
    if host:
        print(ipaddress.ip_network(f"{host}/{size}", strict=False))
')"
  # Keep the previous list if nothing was detected.
  [ -n "$networks" ] || { echo "rede de casa não detectada" >&2; exit 1; }
  printf '%s\n' "$networks" |
    docker exec -i "$NAME" sh -c 'cat >/tmp/home-networks.new && mv /tmp/home-networks.new /tmp/home-networks'
}

others() { crontab -l 2>/dev/null | grep -vF "$MARK" || true; }

case "${1:-atualizar}" in
  atualizar) update ;;
  instalar)
    update
    { others; echo "*/2 * * * * '$SELF' >/dev/null 2>&1 $MARK"; } | crontab -
    echo "Atualização automática instalada."
    ;;
  remover)
    others | crontab -
    echo "Atualização automática removida."
    ;;
  *) echo "use: atualizar, instalar ou remover" >&2; exit 1 ;;
esac
