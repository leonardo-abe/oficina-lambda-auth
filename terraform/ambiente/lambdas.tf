data "aws_caller_identity" "current" {}

data "aws_ssm_parameter" "lambda_subnet_ids" {
  name = "/oficina/rede/lambda_subnet_ids"
}

data "aws_ssm_parameter" "lambda_sg_id" {
  name = "/oficina/rede/lambda_sg_id"
}

locals {
  sufixo = var.ambiente
  # O AWS Academy não permite criar IAM roles: as Functions usam a LabRole.
  lab_role_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/LabRole"

  camada_datadog = "arn:aws:lambda:${var.aws_region}:464622532012:layer"

  functions = {
    auth-cpf = {
      handler   = "auth_cpf.handler.handler"
      descricao = "POST /auth/cliente: valida o CPF, confere o cliente no banco e emite o JWT"
      na_vpc    = true
      timeout   = 15
      ambiente_extra = {
        DB_PARAM_PREFIX       = "/oficina/${var.ambiente}/db"
        JWT_SECRET_PARAM      = aws_ssm_parameter.jwt_secret.name
        JWT_EXPIRACAO_MINUTOS = tostring(var.jwt_expiracao_minutos)
      }
    }
    auth-funcionario = {
      handler   = "auth_funcionario.handler.handler"
      descricao = "POST /auth/funcionario: confere e-mail e senha do funcionário no banco e emite o JWT"
      na_vpc    = true
      timeout   = 15
      ambiente_extra = {
        DB_PARAM_PREFIX       = "/oficina/${var.ambiente}/db"
        JWT_SECRET_PARAM      = aws_ssm_parameter.jwt_secret.name
        JWT_EXPIRACAO_MINUTOS = tostring(var.jwt_expiracao_minutos)
      }
    }
    authorizer = {
      handler   = "authorizer.handler.handler"
      descricao = "Lambda authorizer do API Gateway: valida o JWT das rotas protegidas"
      na_vpc    = false
      timeout   = 10
      ambiente_extra = {
        JWT_SECRET_PARAM = aws_ssm_parameter.jwt_secret.name
      }
    }
    notificacao = {
      handler   = "notificacao.handler.handler"
      descricao = "Assina o tópico de eventos das OS e notifica o cliente por e-mail"
      na_vpc    = false
      timeout   = 15
      ambiente_extra = {
        EMAIL_REMETENTE  = var.email_remetente
        EMAILS_TOPIC_ARN = var.email_notificacao == "" ? "" : aws_sns_topic.emails[0].arn
      }
    }
  }
}

data "archive_file" "function" {
  for_each = local.functions

  type        = "zip"
  source_dir  = "${var.build_dir}/${replace(each.key, "-", "_")}"
  output_path = "${var.build_dir}/zips/${each.key}.zip"
}

resource "aws_cloudwatch_log_group" "function" {
  #checkov:skip=CKV_AWS_158:logs sem PII sensível; criptografia padrão do CloudWatch
  #checkov:skip=CKV_AWS_338:30 dias bastam para o lab; os logs também vão para o Datadog
  for_each = local.functions

  name              = "/aws/lambda/oficina-${each.key}-${local.sufixo}"
  retention_in_days = 30
}

resource "aws_lambda_function" "this" {
  #checkov:skip=CKV_AWS_50:tracing feito pelo Datadog APM (layer + extensão), não pelo X-Ray
  #checkov:skip=CKV_AWS_115:sem limite de concorrência reservada; o API Gateway limita a taxa
  #checkov:skip=CKV_AWS_116:falhas de notificação são reprocessadas pelo SNS e alertadas no Datadog
  #checkov:skip=CKV_AWS_117:só as Functions de login precisam da VPC (RDS); as demais não acessam recursos privados
  #checkov:skip=CKV_AWS_173:variáveis de ambiente sem segredo (segredos vêm do SSM em runtime), exceto a API key do Datadog, só de ingestão
  #checkov:skip=CKV_AWS_272:assinatura de código fora do escopo do lab
  for_each = local.functions

  function_name    = "oficina-${each.key}-${local.sufixo}"
  description      = each.value.descricao
  role             = local.lab_role_arn
  runtime          = "python3.13"
  architectures    = ["x86_64"]
  filename         = data.archive_file.function[each.key].output_path
  source_code_hash = data.archive_file.function[each.key].output_base64sha256
  timeout          = each.value.timeout
  # 512 MB: a CPU da Lambda é proporcional à memória; com 256 MB a partida a frio
  # (ddtrace + leitura do SSM) passava de 5 s e o authorizer estourava o timeout.
  memory_size = 512

  # a layer do Datadog envolve o handler real (DD_LAMBDA_HANDLER) para gerar traces
  handler = "datadog_lambda.handler.handler"
  layers = [
    "${local.camada_datadog}:Datadog-Python313:${var.datadog_layer_python}",
    "${local.camada_datadog}:Datadog-Extension:${var.datadog_layer_extensao}",
  ]

  environment {
    variables = merge(
      {
        DD_LAMBDA_HANDLER          = each.value.handler
        DD_API_KEY                 = var.datadog_api_key
        DD_SITE                    = var.datadog_site
        DD_ENV                     = var.ambiente
        DD_SERVICE                 = "oficina-${each.key}"
        DD_VERSION                 = var.versao
        DD_TRACE_ENABLED           = "true"
        DD_LOGS_INJECTION          = "true"
        DD_SERVERLESS_LOGS_ENABLED = "true"
        DD_CAPTURE_LAMBDA_PAYLOAD  = "false"
        DD_TAGS                    = "projeto:oficina"
      },
      each.value.ambiente_extra,
    )
  }

  dynamic "vpc_config" {
    for_each = each.value.na_vpc ? [1] : []
    content {
      subnet_ids         = split(",", data.aws_ssm_parameter.lambda_subnet_ids.value)
      security_group_ids = [data.aws_ssm_parameter.lambda_sg_id.value]
    }
  }

  depends_on = [aws_cloudwatch_log_group.function]
}
