# Segredo do JWT lido pelas Functions em runtime (nunca em variável de ambiente).
resource "aws_ssm_parameter" "jwt_secret" {
  #checkov:skip=CKV_AWS_337:criptografado com a chave gerenciada aws/ssm
  name        = "/oficina/${var.ambiente}/auth/jwt_secret"
  description = "Segredo HS256 compartilhado entre as Functions e a API"
  type        = "SecureString"
  value       = var.jwt_secret
}

# Contrato com os outros repositórios.
resource "aws_ssm_parameter" "sns_topic_arn" {
  #checkov:skip=CKV2_AWS_34:ARN do tópico não é segredo
  name        = "/oficina/${var.ambiente}/sns/topic_arn"
  description = "Tópico de eventos das OS (lido pelo deploy do oficina-app)"
  type        = "String"
  value       = aws_sns_topic.eventos_os.arn
}

resource "aws_ssm_parameter" "gateway_url" {
  #checkov:skip=CKV2_AWS_34:URL pública do gateway não é segredo
  name        = "/oficina/${var.ambiente}/api/gateway_url"
  description = "URL do API Gateway (lida pelo oficina-app e pelo Synthetic test do oficina-infra-k8s)"
  type        = "String"
  value       = aws_apigatewayv2_stage.default.invoke_url
}
