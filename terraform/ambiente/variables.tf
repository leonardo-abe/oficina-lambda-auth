variable "ambiente" {
  description = "homolog ou prod."
  type        = string

  validation {
    condition     = contains(["homolog", "prod"], var.ambiente)
    error_message = "ambiente deve ser \"homolog\" ou \"prod\"."
  }
}

variable "aws_region" {
  description = "Região AWS."
  type        = string
  default     = "us-east-1"
}

variable "jwt_secret" {
  description = "Segredo HS256 compartilhado com a API (mesmo JWT_SECRET_KEY do oficina-app neste ambiente)."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.jwt_secret) >= 32
    error_message = "Use um segredo com pelo menos 32 caracteres."
  }
}

variable "jwt_expiracao_minutos" {
  description = "Validade do token de cliente."
  type        = number
  default     = 60
}

variable "datadog_api_key" {
  description = "API key do Datadog, usada pela extensão das Functions."
  type        = string
  sensitive   = true
}

variable "datadog_site" {
  description = "Site da conta Datadog."
  type        = string
  default     = "datadoghq.com"
}

variable "versao" {
  description = "Versão publicada (commit), enviada ao Datadog como DD_VERSION."
  type        = string
  default     = "local"
}

variable "email_remetente" {
  description = "Remetente dos e-mails ao cliente (identidade verificada no SES). Vazio: a Function só registra a notificação no log."
  type        = string
  default     = ""
}

variable "email_notificacao" {
  description = "Caixa que assina o tópico SNS de e-mails (canal usado quando não há SES). Vazio: o tópico não é criado."
  type        = string
  default     = ""
}

variable "build_dir" {
  description = "Pasta com o código empacotado de cada Function (gerada por scripts/build.sh)."
  type        = string
  default     = "../../build"
}

# Layers públicas do Datadog para Lambda (conta 464622532012). Para atualizar, veja a
# documentação "Install Serverless Monitoring for AWS Lambda" do Datadog.
variable "datadog_layer_python" {
  description = "Versão da layer Datadog-Python313 (biblioteca datadog_lambda + ddtrace)."
  type        = number
  default     = 131
}

variable "datadog_layer_extensao" {
  description = "Versão da layer Datadog-Extension (envia logs, métricas e traces)."
  type        = number
  default     = 105
}
