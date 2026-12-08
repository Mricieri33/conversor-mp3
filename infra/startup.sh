#!/usr/bin/env bash
# Runs on every boot of the VM. Safe to run more than once. Holds no secrets.
set -euo pipefail

if ! command -v docker >/dev/null; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-cli
fi

# 1 GB of RAM is tight for building the image: add 1 GB of swap.
if [ ! -f /swapfile ]; then
  fallocate -l 1G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  echo "/swapfile none swap sw 0 0" >>/etc/fstab
fi
swapon -a

# Checks whether YouTube accepts requests from this VM's address.
cat >/usr/local/bin/testar-youtube <<'SCRIPT'
#!/usr/bin/env bash
url="${1:-https://www.youtube.com/watch?v=eBG7P-K-r1Y}"
docker run --rm python:3.12-slim sh -c '
  pip install -q "yt-dlp[default,deno]==2026.12.6" &&
  yt-dlp --simulate --no-playlist -f 140 --print title "$1"' sh "$url"
SCRIPT

# Receives the project as a .tar.gz on standard input, builds and (re)starts it.
cat >/usr/local/bin/atualizar-conversor <<'SCRIPT'
#!/usr/bin/env bash
set -euo pipefail
dir="${CONVERSOR_DIR:-/opt/conversor}"
name="${CONVERSOR_NAME:-conversor-mp3}"
port="${CONVERSOR_PORT:-8000}"

mkdir -p "$dir"
rm -rf "$dir/src"
mkdir "$dir/src"
tar -xzf - -C "$dir/src"

if [ ! -f "$dir/.env" ]; then
  password="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  (umask 077; printf 'APP_USERNAME=admin\nAPP_PASSWORD=%s\n' "$password" >"$dir/.env")
  echo "Senha criada. Para ver: sudo cat $dir/.env"
fi

docker build -t "$name" "$dir/src"
docker rm -f "$name" >/dev/null 2>&1 || true
# Listens only inside the VM: reach it through a tunnel, never directly.
docker run -d --name "$name" --restart unless-stopped \
  --env-file "$dir/.env" -p "127.0.0.1:$port:10000" "$name"
SCRIPT

chmod 755 /usr/local/bin/testar-youtube /usr/local/bin/atualizar-conversor
