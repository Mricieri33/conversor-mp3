# conversor-mp3

Conversor de vídeo para música. Cole o link, escolha o formato e baixe o áudio
no computador ou no celular.

Você roda o app no seu próprio computador. Use apenas com conteúdo que você tem
o direito de baixar.

## Recursos

- **M4A (rápido):** áudio original (AAC, cerca de 128 kbps), sem recodificar.
- **MP3 320:** recodificado a 320 kbps, bem mais lento.
- Capa, título e artista nos dois formatos.
- Login com até 9 contas.
- Pode ser instalado no celular como aplicativo.
- Os arquivos são apagados após o download, ou em 10 minutos.

## Início rápido

Precisa de Git e Docker.

```bash
git clone https://github.com/Mricieri33/conversor-mp3.git
cd conversor-mp3
cp .env.example .env     # preencha APP_USERNAME e APP_PASSWORD, sem aspas
docker build -t conversor-mp3:dev .
docker run -d --name conversor-mp3-dev --env-file .env \
  -p 127.0.0.1:8000:10000 conversor-mp3:dev
```

Abra `http://localhost:8000`. Para parar:

```bash
docker rm -f conversor-mp3-dev
```

## Como usar

1. Faça login.
2. Cole o link de um vídeo (não de uma playlist).
3. Escolha o formato e toque em **Converter**.
4. Toque em **Baixar**. O arquivo vai para a pasta Downloads (no iPhone, app
   Arquivos).

## No celular

### Na mesma rede Wi-Fi

1. Acrescente `COOKIE_SECURE=false` ao `.env`.
2. No `docker run`, troque `127.0.0.1` pelo IP do computador (veja com
   `hostname -I`).
3. No celular, abra `http://IP-DO-COMPUTADOR:8000`.

Faça isso só em rede de confiança: sem HTTPS, a senha trafega sem criptografia.
O botão **Colar** não funciona nesse modo.

### De qualquer lugar (Tailscale Funnel)

O Funnel cria um endereço HTTPS público que leva a um container protegido no seu
computador. A senha precisa ter 6 caracteres ou mais; prefira uma longa.

```bash
./scripts/rodar-protegido.sh                      # monta e inicia na porta 8033
sudo ./scripts/bloquear-rede-local.sh instalar    # impede acesso à sua rede
./scripts/rodar-protegido.sh verificar            # confere o bloqueio
sudo tailscale funnel --bg 8033                   # publica
tailscale funnel status                           # mostra o endereço
```

O computador precisa estar ligado e não suspenso. Docker, Tailscale, firewall e
container voltam sozinhos após reiniciar. Para conferir:

```bash
systemctl is-enabled docker tailscaled conversor33-firewall
```

Isolamento de container reduz o risco, mas não o elimina. Mantenha o sistema, o
Docker e o `yt-dlp` atualizados.

### Instalar como aplicativo

Abra o endereço HTTPS e:

- **Android (Chrome):** menu ⋮ → **Instalar app** ou **Adicionar à tela inicial**.
- **iPhone (Safari):** Compartilhar → **Adicionar à Tela de Início**.

O ícone aparece como "Conversor 33".

## Administração

| Tarefa | Comando |
|---|---|
| Criar ou trocar login (1 a 9) | `./scripts/usuario.sh 1` e depois `./scripts/rodar-protegido.sh` |
| Ver se está sendo usado | `./scripts/status.sh` |
| Acompanhar em tempo real | `./scripts/status.sh vivo` |
| Parar o container | `./scripts/rodar-protegido.sh parar` |
| Tirar do ar (apaga a configuração do Funnel) | `sudo tailscale funnel reset` |
| Remover o firewall | `sudo ./scripts/bloquear-rede-local.sh remover` |

Depois de `parar`, o container só volta se você iniciar de novo.

### Só a conta principal na rede de casa

Defina `HOME_ONLY_USER` no `.env` com o nome do seu login e rode:

```bash
./scripts/rodar-protegido.sh
./scripts/rede-de-casa.sh instalar   # mantém o endereço da casa atualizado
```

A restrição pode levar até 2 minutos para valer após ligar o computador.
Aparelhos conectados à sua rede Tailscale não contam como "casa".

## Configuração

Variáveis do arquivo `.env`:

| Variável | Padrão | Para que serve |
|---|---|---|
| `APP_USERNAME`, `APP_PASSWORD` | | login principal (obrigatório) |
| `APP_USERNAME_2` … `_9`, `APP_PASSWORD_2` … `_9` | | outros logins |
| `HOME_ONLY_USER` | | na rede de casa, só este login entra |
| `AUTH_DISABLED` | `false` | `true` desliga o login |
| `SESSION_SECRET` | aleatória | assina o cookie de login; `rodar-protegido.sh` cria |
| `SESSION_DAYS` | `30` | validade do login, em dias |
| `COOKIE_SECURE` | `true` | `false` só para login por HTTP em outro aparelho |
| `MAX_DURATION_MINUTES` | `10` | duração máxima do vídeo |
| `FILE_TTL_MINUTES` | `10` | prazo para apagar arquivo não baixado |
| `RATE_LIMIT_PER_CLIENT` | `5` | pedidos por login a cada 10 minutos |
| `RATE_LIMIT_PER_HOUR` | `30` | pedidos por hora, somando todos |
| `TRUST_PROXY` | `false` | `true` atrás de um túnel no seu computador |
| `PORT` | `10000` | porta do servidor no container; o Render define sozinho |

> **Atenção:** com `AUTH_DISABLED=true`, qualquer pessoa que alcance o servidor
> pode usar o app. Em um servidor público, isso significa a internet inteira.

## Limites

- Uma conversão por vez, com fila de até 10.
- Cada login pode ter 2 pedidos em andamento.
- Após 8 senhas erradas em 15 minutos, o endereço fica bloqueado por 15 minutos.
- Reiniciar o servidor zera o bloqueio e a contagem de pedidos.

## Problemas comuns

| Mensagem | O que fazer |
|---|---|
| URL inválida | cole o link de um único vídeo |
| Vídeo indisponível | o vídeo é privado, restrito ou foi removido |
| Vídeo longo demais | escolha outro ou aumente `MAX_DURATION_MINUTES` |
| O provedor bloqueou o acesso | recarregue a página e tente de novo, ou espere |
| Conversão interrompida | o servidor reiniciou; envie de novo |

O YouTube às vezes recusa pedidos, principalmente de servidores em nuvem. Se as
conversões pararem de funcionar, atualize a versão do `yt-dlp` em
`requirements.txt` e gere a imagem de novo.

## Desenvolvimento

Sem Docker, precisa de Python 3.12 e FFmpeg:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
set -a; . ./.env; set +a
uvicorn app.main:app --reload --port 8000
```

Converter pelo terminal, sem o site:

```bash
python -m app.converter 'URL-DO-VIDEO'        # M4A
python -m app.converter 'URL-DO-VIDEO' mp3
```

`GET /health` responde `ok` sem login.

Para simular o plano Free do Render, acrescente ao `docker run`:
`--cpus=0.1 --memory=512m --memory-swap=512m`. Nesse limite, uma música de 5
minutos leva pouco mais de 1 minuto em M4A e vários minutos em MP3.

### Estrutura

```
app/main.py        rotas FastAPI
app/converter.py   lógica do yt-dlp, sem código web
app/jobs.py        fila, status e limpeza
app/config.py      variáveis de ambiente
app/security.py    login e bloqueio após senhas erradas
app/templates/     páginas HTML
app/static/        CSS, JavaScript e HTMX
scripts/           execução protegida, logins e status
```

### Contribuir

Use uma branch própria, commits no padrão
[Conventional Commits](https://www.conventionalcommits.org/pt-br/) e abra um
pull request para a `main`. Nunca versione o `.env` nem arquivos de áudio.
