# Infraestrutura no GCP (Terraform)

Uma VM `e2-micro` rodando o container. Nenhuma porta aberta para a internet:
SSH apenas pelo IAP (proxy de acesso do Google) e o app escutando só dentro da
VM.

**Antes de tudo:** o GCP usa endereços de datacenter, e o YouTube pode
bloqueá-los. Rode o teste do passo 3 antes de investir tempo.

**Custo:** o Free Tier cobre 1 `e2-micro`, 30 GB de disco standard e 1 GB de
saída por mês. O endereço IP externo e o que passar disso podem ser cobrados.
Crie um alerta em **Billing → Budgets & alerts** (alerta avisa, não bloqueia).

## Requisitos

Conta no GCP com faturamento, um projeto, `gcloud` e Terraform 1.9 ou superior.

## Passos

1. Login (abre o navegador):

   ```bash
   gcloud auth login
   gcloud auth application-default login
   gcloud services enable serviceusage.googleapis.com cloudresourcemanager.googleapis.com --project SEU_PROJETO
   ```

2. Criar a infraestrutura. Leia o plano antes de confirmar com `yes`.

   ```bash
   cd infra
   cp terraform.tfvars.example terraform.tfvars   # preencha project_id
   terraform init
   terraform plan
   terraform apply
   ```

3. Testar o bloqueio do YouTube (aguarde uns 3 minutos após o `apply`):

   ```bash
   $(terraform output -raw ssh_command) --command "sudo testar-youtube"
   ```

   Se aparecer o título do vídeo, siga. Se aparecer `not a bot` ou `403`, o
   endereço está bloqueado: vá para "Remover tudo".

4. Publicar o app (envia o último commit):

   ```bash
   ./deploy.sh
   ```

   A senha é criada na VM, em `/opt/conversor/.env`.

5. Acessar do computador:

   ```bash
   $(terraform output -raw tunnel_command)
   ```

   Deixe o comando rodando e abra `http://localhost:8000`.

## Acessar do celular (opcional)

Na VM, instale o Tailscale conforme https://tailscale.com/download/linux e rode:

```bash
sudo tailscale up
sudo tailscale serve --bg 8000
```

Ele fornece um endereço HTTPS visível só para os seus aparelhos.

## Remover tudo

```bash
terraform destroy
```

## Arquivos locais

`terraform.tfstate` e `terraform.tfvars` ficam só no seu computador, fora do
Git. Sem o arquivo de estado, o Terraform perde o controle dos recursos.
