# Tópico de eventos das Ordens de Serviço: a API publica, a Function de notificação
# assina. Novos canais (SMS, WhatsApp) entram como novos assinantes, sem mudar a API.
resource "aws_sns_topic" "eventos_os" {
  name              = "oficina-notificacoes-${local.sufixo}"
  kms_master_key_id = "alias/aws/sns"
}

resource "aws_sns_topic_subscription" "notificacao" {
  topic_arn = aws_sns_topic.eventos_os.arn
  protocol  = "lambda"
  endpoint  = aws_lambda_function.this["notificacao"].arn
}

resource "aws_lambda_permission" "sns_notificacao" {
  statement_id  = "AllowSnsInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.this["notificacao"].function_name
  principal     = "sns.amazonaws.com"
  source_arn    = aws_sns_topic.eventos_os.arn
}

# Remetente dos e-mails. O SES envia um link de confirmação para esse endereço; até
# ser confirmado (e, no sandbox do SES, até o destinatário também ser verificado), o
# envio falha e a falha aparece na métrica oficina.notificacao.enviadas.
resource "aws_ses_email_identity" "remetente" {
  count = var.email_remetente == "" ? 0 : 1
  email = var.email_remetente
}
