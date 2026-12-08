# conversor-mp3

Conversor de vídeo para MP3, web e de uso privado. Cole o endereço de um vídeo,
o servidor converte e o arquivo vai para a pasta Downloads do seu aparelho.

- Dois formatos, ambos com capa, título e artista:
  - **Rápido (M4A):** o áudio original (AAC, cerca de 128 kbps), sem recodificar.
  - **MP3 320:** recodificado a 320 kbps; bem mais lento.
- Nome do arquivo: cantor e música (o título até o primeiro parêntese).
- Uma conversão por vez; as demais esperam na fila (até 10).
- Após 8 senhas erradas em 15 minutos, novos logins daquele endereço ficam
  bloqueados por 15 minutos. Reiniciar o container libera.
- Limite de pedidos: 2 em andamento e 5 a cada 10 minutos por login (ou por
  endereço, com o login desligado), e 30 por hora no total. Reiniciar o servidor zera a contagem.
- Nada fica guardado: o arquivo é apagado após o download, ou em 10 minutos.
- Tela de login com botão **Sair**, ligada por padrão e desligável com
  `AUTH_DISABLED=true`. A sessão dura 30 dias.

Use apenas com conteúdo que você tem o direito de baixar.

## Requisitos

- Git
- Docker (roda o app em um container, um ambiente isolado)

## Instalação com Docker

```bash
git clone https://github.com/Mricieri33/conversor-mp3.git
cd conversor-mp3
cp .env.example .env     # preencha APP_USERNAME e APP_PASSWORD
docker build -t conversor-mp3:dev .
docker run -d --name conversor-mp3-dev --env-file .env \
  -p 127.0.0.1:8000:10000 conversor-mp3:dev
```

Abra `http://localhost:8000`. Para parar e remover:

```bash
docker rm -f conversor-mp3-dev
```

No arquivo `.env`, escreva os valores sem aspas.

### Testar pelo celular

Troque `127.0.0.1` pelo endereço do computador na rede Wi-Fi (veja com
`hostname -I`) e abra `http://ESSE-ENDERECO:8000` no celular. Faça isso só em
rede de confiança: sem HTTPS, a senha trafega sem criptografia. O botão Colar
não funciona nesse modo; cole o endereço manualmente.
Para o login funcionar assim, acrescente `COOKIE_SECURE=false` ao `.env`.

### Simular o plano Free do Render

Acrescente ao `docker run`:

```bash
--cpus=0.1 --memory=512m --memory-swap=512m
```

## Desenvolvimento sem Docker

Precisa de Python 3.12 e FFmpeg. O Deno, runtime JavaScript (programa que
executa JavaScript fora do navegador) exigido pelo YouTube, vem junto nas
dependências, dentro do ambiente virtual (`.venv`, pasta com as bibliotecas só
deste projeto).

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

## Variáveis de ambiente

| Variável | Obrigatória | Padrão | Para que serve |
|---|---|---|---|
| `APP_USERNAME` | sim, com login | | usuário do login |
| `APP_PASSWORD` | sim, com login | | senha do login; use uma longa |
| `APP_USERNAME_2`, `APP_PASSWORD_2` | não | | segundo login, para outra pessoa |
| `APP_USERNAME_3` … `_9`, `APP_PASSWORD_3` … `_9` | não | | demais logins, até 9 no total |
| `SESSION_SECRET` | não | aleatória | assina o cookie de login; o script de execução cria |
| `SESSION_DAYS` | não | `30` | validade do login |
| `COOKIE_SECURE` | não | `true` | `false` só para login por HTTP em outro aparelho |
| `AUTH_DISABLED` | não | `false` | `true` dispensa o login e deixa o site aberto |
| `MAX_DURATION_MINUTES` | não | `10` | duração máxima do vídeo |
| `FILE_TTL_MINUTES` | não | `10` | prazo para apagar arquivo não baixado |
| `RATE_LIMIT_PER_CLIENT` | não | `5` | pedidos por login a cada 10 minutos |
| `RATE_LIMIT_PER_HOUR` | não | `30` | pedidos por hora, somando todos |
| `TRUST_PROXY` | não | `false` | `true` atrás de um túnel no seu computador |
| `HOME_ONLY_USER` | não | | na rede de casa, só este login entra |
| `PORT` | não | `10000` | porta do servidor no container; o Render define sozinho |

Sem usuário e senha o servidor não inicia, salvo com `AUTH_DISABLED=true`.

Com o login desligado, qualquer pessoa que alcance o servidor pode usar o app.
No Render isso significa a internet inteira: ela pode ocupar a fila, gastar as
horas gratuitas do mês e aumentar o risco de bloqueio pelo provedor. Em casa,
mantenha o login ligado.

## Uso

1. Abra o site e faça login.
2. Cole o endereço de um vídeo (botão **Colar** ou manualmente).
3. Escolha o formato, toque em **Converter** e acompanhe o andamento.
4. Toque em **Baixar**. No Android o arquivo vai para Downloads; no iPhone,
   app Arquivos, pasta Downloads.

`GET /health` responde `ok` sem login.

## Instalar como aplicativo

Abra o site pelo endereço HTTPS e:

- **Android (Chrome):** menu ⋮ → **Adicionar à tela inicial** ou **Instalar app**.
- **iPhone (Safari):** Compartilhar → **Adicionar à Tela de Início**.

O ícone aparece como "Conversor 33". O app precisa de internet; nada funciona
offline.

## Mensagens de erro

| Mensagem | O que fazer |
|---|---|
| URL inválida | cole o endereço de um único vídeo, não de uma playlist |
| Vídeo indisponível | o vídeo é privado, restrito ou foi removido |
| Vídeo longo demais | escolha outro ou aumente `MAX_DURATION_MINUTES` |
| O provedor bloqueou o acesso | o servidor já tentou mais 3 vezes; recarregue a página e tente novamente, ou espere |
| Conversão interrompida | o servidor reiniciou; envie de novo |

## Limitações

- **Bloqueio do provedor.** O YouTube pode recusar pedidos ("confirm you're not
  a bot"), e isso é mais comum em servidores de nuvem.
- **Velocidade.** Com 0,1 CPU, numa música de 5 minutos: M4A em pouco mais de
  1 minuto; MP3 em vários minutos.
- **Memória.** Nos testes, o limite de 512 MB foi suficiente, com pouca folga.
  Vídeos perto de 10 minutos não foram medidos.
- **Atualização.** Quando o YouTube muda, atualize a versão do `yt-dlp` em
  `requirements.txt` e gere a imagem de novo.

## Publicar a partir do seu computador (Tailscale Funnel)

O app roda num container protegido, que escuta apenas em `127.0.0.1:8033`. O
Funnel cria um endereço HTTPS público que leva só até ele. A senha é
obrigatória, com 6 caracteres ou mais; senhas longas continuam mais seguras.

```bash
./scripts/rodar-protegido.sh                      # monta e inicia
sudo ./scripts/bloquear-rede-local.sh instalar    # impede acesso à sua rede
./scripts/rodar-protegido.sh verificar            # confere o bloqueio
sudo tailscale funnel --bg 8033                   # publica
tailscale funnel status                           # mostra o endereço
```

Para definir ou trocar um login (1 é o seu, 2 é o de outra pessoa) e aplicar:

```bash
./scripts/usuario.sh 1
./scripts/usuario.sh 2
./scripts/usuario.sh 3      # outras contas: números até 9
./scripts/rodar-protegido.sh
```

### Só a conta principal na rede de casa

Defina `HOME_ONLY_USER` no `.env` com o nome do seu login e rode:

```bash
./scripts/rodar-protegido.sh
./scripts/rede-de-casa.sh instalar   # mantém o endereço da casa atualizado
```

O endereço público da casa vem do `tailscale netcheck` e é renovado a cada 2
minutos. Logo após ligar o computador a restrição pode levar esse tempo para
valer. Aparelhos conectados à sua rede Tailscale não contam como "casa".

### Início automático

Docker, Tailscale e o firewall iniciam com o computador, o container volta
sozinho (`--restart unless-stopped`) e o Funnel ligado com `--bg` é mantido.
Confira com:

```bash
systemctl is-enabled docker tailscaled conversor33-firewall
```

Depois de `rodar-protegido.sh parar`, é preciso iniciar de novo à mão. O
computador não pode estar suspenso.

### Ver se está sendo usado

```bash
./scripts/status.sh          # resumo
./scripts/status.sh vivo     # acompanha em tempo real (Ctrl+C para sair)
```

Para parar:

```bash
sudo tailscale funnel reset      # apaga toda a configuração do Funnel
./scripts/rodar-protegido.sh parar
sudo ./scripts/bloquear-rede-local.sh remover
```

Isolamento de container reduz o risco, mas não o elimina. Mantenha o sistema, o
Docker e o `yt-dlp` atualizados.

## Estrutura

```
app/main.py        rotas FastAPI
app/converter.py   lógica do yt-dlp, sem código web
app/jobs.py        fila, status e limpeza
app/config.py      variáveis de ambiente
app/security.py    bloqueio após senhas erradas
app/templates/     páginas HTML
app/static/        CSS, JavaScript e HTMX 2.0.11
```

## Fluxo de Git

- Mudanças em uma branch própria, enviadas por pull request para a `main`.
- Mensagens no padrão Conventional Commits: `feat:`, `fix:`, `docs:`, `chore:`.
- Antes de cada commit, confira `git status` e `git diff --stat`.
- Nunca versione `.env`, `tmp/`, `.venv/`, `__pycache__/` nem arquivos de áudio.
- Não use `git push --force` nem reescreva o histórico.
