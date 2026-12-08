#!/usr/bin/env bash
# Shows whether the converter is up and being used.
# Usage: status.sh          summary
#        status.sh vivo     follow the events as they happen
set -euo pipefail
NAME=conversor33
EVENTS='job accepted|GET /baixar/|POST /converter|wrong password|login locked|provider block|ERROR'

if [ "${1:-}" = vivo ]; then
  exec docker logs -f --since 1m "$NAME" 2>&1 | grep --line-buffered -E "$EVENTS"
fi

echo "== Serviços"
for service in docker tailscaled conversor33-firewall; do
  printf '%-22s %s\n' "$service" "$(systemctl is-active "$service" 2>/dev/null || true)"
done

echo "== Container"
if ! docker inspect "$NAME" >/dev/null 2>&1; then
  echo "parado: rode ./scripts/rodar-protegido.sh"
  exit 1
fi
docker ps -a --filter "name=^${NAME}$" --format '{{.Status}}  {{.Ports}}'
docker stats --no-stream --format 'CPU {{.CPUPerc}}  memória {{.MemUsage}}' "$NAME"
echo "conversões em andamento ou aguardando download: $(docker exec "$NAME" ls -A tmp | wc -l)"

echo "redes de casa conhecidas: $(docker exec "$NAME" sh -c 'cat /tmp/home-networks 2>/dev/null | wc -l')"

echo "== Funnel (endereço público)"
tailscale funnel status 2>&1 | grep -E 'https://|proxy|No serve' | grep -v '^#' || true

echo "== Uso desde que o container foi criado"
log="$(docker logs --timestamps "$NAME" 2>&1)"
count() { grep -cE "$1" <<<"$log" || true; }
echo "pedidos de conversão: $(count 'job accepted')"
grep -oE 'job accepted from .*' <<<"$log" | sed 's/job accepted from /  /' | sort | uniq -c || true
echo "downloads: $(count 'GET /baixar/[^ ]+ HTTP/[0-9.]+" 200')"
echo "senhas erradas: $(count 'wrong password')   bloqueios: $(count 'login locked')"
echo "== Últimos eventos (horário UTC)"
grep -E "$EVENTS" <<<"$log" | sed -E 's/^([0-9-]+)T([0-9:]+)\S*/\1 \2/' | cut -c1-140 | tail -n 8 || true
