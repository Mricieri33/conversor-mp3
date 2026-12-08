variable "project_id" {
  description = "ID do projeto no GCP, de preferência um projeto só para o conversor."
  type        = string
}

variable "region" {
  description = "Região. Só as três abaixo entram no Free Tier do Compute Engine."
  type        = string
  default     = "us-east1"

  validation {
    condition     = contains(["us-east1", "us-central1", "us-west1"], var.region)
    error_message = "Use us-east1, us-central1 ou us-west1 para ficar no Free Tier."
  }
}

variable "zone" {
  description = "Zona dentro da região."
  type        = string
  default     = "us-east1-b"
}

variable "name" {
  description = "Prefixo dos recursos."
  type        = string
  default     = "conversor-mp3"
}
