#!/usr/bin/env bash
# Creates or changes a login in .env, without showing it in the shell history.
# Usage: usuario.sh 1|2          (1 is the main login, 2 is another person)
#        usuario.sh 2 remover
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${ENV_FILE:-.env}"

fail() { echo "ERRO: $*" >&2; exit 1; }

case "${1:-}" in
  1) suffix="" ;;
  2) suffix="_2" ;;
  *) fail "use: usuario.sh 1 | usuario.sh 2 | usuario.sh 2 remover" ;;
esac
[ -f "$ENV_FILE" ] || fail "$ENV_FILE não existe"

# Rewrites the two lines of this login, keeping the rest of the file.
save() {
  local temporary
  temporary="$(mktemp "$ENV_FILE.XXXXXX")" # created readable only by its owner
  grep -vE "^APP_(USERNAME|PASSWORD)${suffix}=" "$ENV_FILE" >"$temporary" || true
  if [ -n "$1" ]; then
    printf 'APP_USERNAME%s=%s\nAPP_PASSWORD%s=%s\n' "$suffix" "$1" "$suffix" "$2" >>"$temporary"
  fi
  mv "$temporary" "$ENV_FILE"
}

if [ "${2:-}" = remover ]; then
  [ "$1" = 2 ] || fail "só o login 2 pode ser removido"
  save "" ""
  echo "Login 2 removido. Rode: ./scripts/rodar-protegido.sh"
  exit 0
fi

read -r -p "Nome de usuário: " username
[[ "$username" =~ ^[A-Za-z0-9._-]{3,32}$ ]] || fail "use de 3 a 32 letras, números, ponto, hífen ou _"
read -r -s -p "Senha (16 ou mais; Enter para gerar uma): " password
echo
if [ -z "$password" ]; then
  password="$(python3 -c 'import secrets; print(secrets.token_urlsafe(18))')"
  echo "Senha gerada: $password"
  echo "Guarde agora em um gerenciador de senhas."
else
  [ "${#password}" -ge 16 ] || fail "a senha precisa de 16 caracteres ou mais"
  # Characters that a .env file could change.
  [[ "$password" =~ ^[A-Za-z0-9._@%+=:,!?-]+$ ]] || fail "use letras, números e . _ @ % + = : , ! ? -"
  read -r -s -p "Repita a senha: " again
  echo
  [ "$password" = "$again" ] || fail "as senhas não são iguais"
fi
save "$username" "$password"
echo "Salvo. Rode: ./scripts/rodar-protegido.sh"
