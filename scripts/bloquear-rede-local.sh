#!/usr/bin/env bash
# Stops the conversor33 container from opening connections to this computer, the
# home network or a VPN. The internet stays reachable. Only that container's
# network (interface conv33) is affected. Needs root.
# Usage: sudo bloquear-rede-local.sh [aplicar|instalar|remover]
set -euo pipefail

BRIDGE=conv33
CHAIN=CONVERSOR33
INSTALLED=/usr/local/sbin/conversor33-firewall
UNIT=/etc/systemd/system/conversor33-firewall.service
PRIVATE_RANGES="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 169.254.0.0/16"
HOST_RULE=(-i "$BRIDGE" -m conntrack --ctstate NEW -j DROP)

[ "$(id -u)" -eq 0 ] || { echo "Execute com sudo." >&2; exit 1; }

apply() {
  iptables -N "$CHAIN" 2>/dev/null || iptables -F "$CHAIN"
  iptables -A "$CHAIN" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
  for range in $PRIVATE_RANGES; do
    iptables -A "$CHAIN" -d "$range" -j DROP
  done
  iptables -C DOCKER-USER -i "$BRIDGE" -j "$CHAIN" 2>/dev/null ||
    iptables -I DOCKER-USER -i "$BRIDGE" -j "$CHAIN"
  iptables -C INPUT "${HOST_RULE[@]}" 2>/dev/null || iptables -I INPUT "${HOST_RULE[@]}"
  echo "Bloqueio aplicado."
}

install_service() {
  # Root runs a root-owned copy, never a script that a normal user can edit.
  install -o root -g root -m 755 "$0" "$INSTALLED"
  cat >"$UNIT" <<UNITFILE
[Unit]
Description=Firewall of the conversor33 container
After=docker.service
Requires=docker.service
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$INSTALLED aplicar

[Install]
WantedBy=multi-user.target docker.service
UNITFILE
  systemctl daemon-reload
  systemctl enable conversor33-firewall.service
  systemctl restart conversor33-firewall.service
  echo "Bloqueio instalado: volta sozinho após reiniciar."
}

remove() {
  systemctl disable --now conversor33-firewall.service 2>/dev/null || true
  rm -f "$UNIT" "$INSTALLED"
  systemctl daemon-reload
  iptables -D DOCKER-USER -i "$BRIDGE" -j "$CHAIN" 2>/dev/null || true
  iptables -D INPUT "${HOST_RULE[@]}" 2>/dev/null || true
  iptables -F "$CHAIN" 2>/dev/null || true
  iptables -X "$CHAIN" 2>/dev/null || true
  echo "Bloqueio removido."
}

case "${1:-aplicar}" in
  aplicar) apply ;;
  instalar) install_service ;;
  remover) remove ;;
  *) echo "use: aplicar, instalar ou remover" >&2; exit 1 ;;
esac
