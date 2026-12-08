#!/usr/bin/env bash
# Runs the app in a locked-down container, reachable only from this computer
# (a tunnel such as Tailscale Funnel then publishes it).
# Usage: rodar-protegido.sh [iniciar|verificar|parar]
set -euo pipefail
cd "$(dirname "$0")/.."

NAME=conversor33
NETWORK=conversor33
BRIDGE=conv33
SUBNET=172.31.250.0/24
PORT=8033

fail() { echo "ERRO: $*" >&2; exit 1; }
value() { sed -n "s/^$1=//p" .env | tail -n 1; }

start() {
  [ -f .env ] || fail "crie o arquivo .env (veja .env.example)"
  [ -n "$(value APP_USERNAME)" ] || fail "defina APP_USERNAME no .env"
  local password
  password="$(value APP_PASSWORD)"
  [ "${#password}" -ge 6 ] || fail "APP_PASSWORD precisa de 6 caracteres ou mais"
  for suffix in _{2..9}; do
    [ -n "$(value "APP_USERNAME$suffix")" ] || continue
    password="$(value "APP_PASSWORD$suffix")"
    [ "${#password}" -ge 6 ] || fail "APP_PASSWORD$suffix precisa de 6 caracteres ou mais"
  done

  # Key that signs the login cookies: kept so that a restart does not log people out.
  if [ -z "$(value SESSION_SECRET)" ]; then
    sed -i '/^SESSION_SECRET=/d' .env
    printf '\nSESSION_SECRET=%s\n' "$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" >>.env
  fi

  docker network inspect "$NETWORK" >/dev/null 2>&1 ||
    docker network create --subnet "$SUBNET" \
      --opt com.docker.network.bridge.name="$BRIDGE" "$NETWORK" >/dev/null

  docker build -q -t "$NAME" . >/dev/null
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  # Public DNS servers, because the firewall blocks the router on the home network.
  # No volumes: the container cannot see any file of this computer.
  docker run -d --name "$NAME" --network "$NETWORK" \
    --restart unless-stopped \
    --read-only \
    --tmpfs /tmp:rw,size=128m,mode=1777 \
    --tmpfs /srv/tmp:rw,size=600m,mode=1777 \
    --tmpfs /home/appuser/.cache:rw,size=128m,mode=1777 \
    --cap-drop=ALL --security-opt no-new-privileges \
    --memory=1536m --memory-swap=1536m --cpus=2 --pids-limit=200 \
    --log-opt max-size=10m --log-opt max-file=3 \
    --dns 1.1.1.1 --dns 8.8.8.8 \
    -p "127.0.0.1:$PORT:10000" \
    --env-file .env -e AUTH_DISABLED=false -e TRUST_PROXY=true \
    "$NAME" >/dev/null

  for _ in $(seq 60); do
    if curl -fs -m 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
      echo "No ar em http://127.0.0.1:$PORT (com senha)."
      if [ -n "$(value HOME_ONLY_USER)" ]; then
        ./scripts/rede-de-casa.sh || echo "AVISO: rede de casa não detectada ainda."
      fi
      return
    fi
    read -r -t 1 <> <(:) || true
  done
  docker logs "$NAME" | tail -n 20
  fail "o servidor não respondeu"
}

verify() {
  local router
  router="$(ip -4 route show default | awk '{print $3; exit}')"
  docker exec -i "$NAME" python - "$router" "${SUBNET%.0/24}.1" <<'PY'
import socket, sys

def reachable(host, port):
    """A refused connection still means the packet arrived."""
    try:
        socket.create_connection((host, port), timeout=4).close()
        return True
    except ConnectionRefusedError:
        return True
    except OSError:
        return False

router, host = sys.argv[1], sys.argv[2]
print("internet (youtube.com):", "ok" if reachable("www.youtube.com", 443) else "SEM ACESSO")
for label, address, port in (("roteador de casa", router, 80), ("este computador", host, 22)):
    print(f"{label}:", "ALCANÇÁVEL (sem bloqueio)" if reachable(address, port) else "bloqueado")
PY
}

case "${1:-iniciar}" in
  iniciar) start ;;
  verificar) verify ;;
  parar) docker rm -f "$NAME" >/dev/null && echo "Parado." ;;
  *) fail "use: iniciar, verificar ou parar" ;;
esac
