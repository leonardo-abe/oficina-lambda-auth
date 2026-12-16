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

# Canal de e-mail via SNS, para contas sem SES (o AWS Academy bloqueia o SES): a
# Function publica neste tópico o e-mail já formatado e o SNS entrega nas caixas
# assinantes. A assinatura só passa a valer depois que o dono do endereço clica no
# link de confirmação que a AWS envia.
resource "aws_sns_topic" "emails" {
  count             = var.email_notificacao == "" ? 0 : 1
  name              = "oficina-emails-${local.sufixo}"
  kms_master_key_id = "alias/aws/sns"
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.email_notificacao == "" ? 0 : 1
  topic_arn = aws_sns_topic.emails[0].arn
  protocol  = "email"
  endpoint  = var.email_notificacao
}

# Remetente dos e-mails. O SES envia um link de confirmação para esse endereço; até
# ser confirmado (e, no sandbox do SES, até o destinatário também ser verificado), o
# envio falha e a falha aparece na métrica oficina.notificacao.enviadas.
resource "aws_ses_email_identity" "remetente" {
  count = var.email_remetente == "" ? 0 : 1
  email = var.email_remetente
}
