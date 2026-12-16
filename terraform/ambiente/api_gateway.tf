# API Gateway HTTP API: ponto de entrada único do sistema.
#
#   POST /auth/cliente          -> Function auth-cpf (público: login do cliente por CPF)
#   POST /auth/funcionario      -> Function auth-funcionario (público: login por e-mail e senha)
#   GET  /health                -> API (público: healthcheck e Synthetic test)
#   GET  /docs, /openapi.json   -> API (público: Swagger)
#   ANY  /api/{proxy+}          -> API, só com JWT válido (Lambda authorizer)
#
# Todo token é emitido pelas Functions de login; a API só valida.
# A API fica atrás de um NLB interno, criado pelo Service do oficina-app; o gateway
# chega nele por VPC Link.

data "aws_ssm_parameter" "vpc_link_sg_id" {
  name = "/oficina/rede/vpc_link_sg_id"
}

# Busca tolerante (lista possivelmente vazia): o destroy funciona mesmo que o NLB já
# tenha sido removido; o apply exige que ele exista (precondition na integração).
data "aws_lbs" "api" {
  tags = {
    "kubernetes.io/service-name" = "oficina-${local.sufixo}/oficina-api"
  }
}

data "aws_lb_listener" "api" {
  count             = length(data.aws_lbs.api.arns) > 0 ? 1 : 0
  load_balancer_arn = one(data.aws_lbs.api.arns)
  port              = 80
}

resource "aws_apigatewayv2_api" "this" {
  name          = "oficina-${local.sufixo}"
  description   = "Oficina mecânica (${var.ambiente}): autenticação por CPF e API"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_vpc_link" "this" {
  name               = "oficina-${local.sufixo}"
  subnet_ids         = split(",", data.aws_ssm_parameter.lambda_subnet_ids.value)
  security_group_ids = [data.aws_ssm_parameter.vpc_link_sg_id.value]
}

# --- integrações -----------------------------------------------------------

locals {
  # rota de login -> Function que a atende
  rotas_login = {
    "POST /auth/cliente"     = "auth-cpf"
    "POST /auth/funcionario" = "auth-funcionario"
  }
}

resource "aws_apigatewayv2_integration" "login" {
  for_each = toset(values(local.rotas_login))

  api_id                 = aws_apigatewayv2_api.this.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.this[each.key].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_integration" "api" {
  api_id             = aws_apigatewayv2_api.this.id
  integration_type   = "HTTP_PROXY"
  integration_method = "ANY"
  integration_uri    = one(data.aws_lb_listener.api[*].arn)
  connection_type    = "VPC_LINK"
  connection_id      = aws_apigatewayv2_vpc_link.this.id

  lifecycle {
    precondition {
      condition     = length(data.aws_lbs.api.arns) == 1
      error_message = "NLB da API não encontrado no namespace oficina-${local.sufixo}: faça antes o deploy do oficina-app neste ambiente."
    }
  }

  # correlação: o requestId do gateway vira o X-Request-ID dos logs da API
  request_parameters = {
    "overwrite:header.x-request-id" = "$context.requestId"
  }
}

resource "aws_apigatewayv2_authorizer" "jwt" {
  api_id                            = aws_apigatewayv2_api.this.id
  name                              = "jwt"
  authorizer_type                   = "REQUEST"
  authorizer_uri                    = aws_lambda_function.this["authorizer"].invoke_arn
  authorizer_payload_format_version = "2.0"
  enable_simple_responses           = true
  identity_sources                  = ["$request.header.Authorization"]
  authorizer_result_ttl_in_seconds  = 300
}

# --- rotas -----------------------------------------------------------------

locals {
  rotas_publicas_api = ["GET /health", "GET /docs", "GET /openapi.json"]
}

resource "aws_apigatewayv2_route" "login" { # NOSONAR: rotas de login são públicas por definição; protegidas por throttling
  #checkov:skip=CKV_AWS_309:rotas de login são públicas por definição
  for_each = local.rotas_login

  api_id    = aws_apigatewayv2_api.this.id
  route_key = each.key
  target    = "integrations/${aws_apigatewayv2_integration.login[each.value].id}"
}

resource "aws_apigatewayv2_route" "publica" { # NOSONAR: healthcheck e Swagger são públicos por definição
  #checkov:skip=CKV_AWS_309:healthcheck e documentação são públicos por definição
  for_each = toset(local.rotas_publicas_api)

  api_id    = aws_apigatewayv2_api.this.id
  route_key = each.value
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

resource "aws_apigatewayv2_route" "protegida" {
  api_id             = aws_apigatewayv2_api.this.id
  route_key          = "ANY /api/{proxy+}"
  target             = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type = "CUSTOM"
  authorizer_id      = aws_apigatewayv2_authorizer.jwt.id
}

# --- stage, logs e limites ------------------------------------------------

resource "aws_cloudwatch_log_group" "acesso" {
  #checkov:skip=CKV_AWS_158:logs de acesso sem PII sensível; criptografia padrão do CloudWatch
  #checkov:skip=CKV_AWS_338:30 dias bastam para o lab; os logs também vão para o Datadog
  name              = "/aws/apigateway/oficina-${local.sufixo}"
  retention_in_days = 30
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.this.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = 100
    throttling_rate_limit  = 50
  }

  # rotas de login: limite menor contra força bruta
  dynamic "route_settings" {
    for_each = aws_apigatewayv2_route.login
    content {
      route_key              = route_settings.value.route_key
      throttling_burst_limit = 10
      throttling_rate_limit  = 5
    }
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.acesso.arn
    format = jsonencode({
      requestId          = "$context.requestId"
      ip                 = "$context.identity.sourceIp"
      requestTime        = "$context.requestTime"
      httpMethod         = "$context.httpMethod"
      routeKey           = "$context.routeKey"
      status             = "$context.status"
      responseLatency    = "$context.responseLatency"
      integrationLatency = "$context.integrationLatency"
      integrationError   = "$context.integrationErrorMessage"
      authorizerError    = "$context.authorizer.error"
    })
  }
}

resource "aws_lambda_permission" "apigw_login" {
  for_each = local.rotas_login

  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.this[each.value].function_name
  principal     = "apigateway.amazonaws.com"
  # "POST /auth/cliente" -> .../*/POST/auth/cliente
  source_arn = "${aws_apigatewayv2_api.this.execution_arn}/*/${replace(each.key, " ", "")}"
}

resource "aws_lambda_permission" "apigw_authorizer" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.this["authorizer"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this.execution_arn}/authorizers/${aws_apigatewayv2_authorizer.jwt.id}"
}
