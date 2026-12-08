#!/usr/bin/env bash
# Sends the last commit to the VM and restarts the app. The VM never needs
# access to GitHub.
set -euo pipefail
cd "$(dirname "$0")/.."

output() { terraform -chdir=infra output -raw "$1"; }

git archive --format=tar.gz HEAD |
  gcloud compute ssh "$(output instance_name)" \
    --project "$(output project_id)" --zone "$(output zone)" \
    --tunnel-through-iap --command "sudo /usr/local/bin/atualizar-conversor"
