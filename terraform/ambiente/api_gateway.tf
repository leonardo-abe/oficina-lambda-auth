# API Gateway HTTP API: ponto de entrada único do sistema.
#
#   POST /auth                  -> Function auth-cpf (público)
#   GET  /health                -> API (público: healthcheck e Synthetic test)
#   GET  /docs, /openapi.json   -> API (público: Swagger)
#   POST /api/v1/auth/login     -> API (público: login de funcionário)
#   ANY  /api/{proxy+}          -> API, só com JWT válido (Lambda authorizer)
#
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

resource "aws_apigatewayv2_integration" "auth_cpf" {
  api_id                 = aws_apigatewayv2_api.this.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.this["auth-cpf"].invoke_arn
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
  rotas_publicas_api = ["GET /health", "GET /docs", "GET /openapi.json", "POST /api/v1/auth/login"]
}

resource "aws_apigatewayv2_route" "auth_cpf" { # NOSONAR: login por CPF é público por definição; protegido por throttling
  #checkov:skip=CKV_AWS_309:rota de login por CPF é pública por definição
  api_id    = aws_apigatewayv2_api.this.id
  route_key = "POST /auth"
  target    = "integrations/${aws_apigatewayv2_integration.auth_cpf.id}"
}

resource "aws_apigatewayv2_route" "publica" { # NOSONAR: healthcheck, Swagger e login de funcionário são públicos por definição
  #checkov:skip=CKV_AWS_309:healthcheck, documentação e login de funcionário são públicos por definição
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

  # login por CPF: limite menor contra força bruta
  route_settings {
    route_key              = aws_apigatewayv2_route.auth_cpf.route_key
    throttling_burst_limit = 10
    throttling_rate_limit  = 5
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

resource "aws_lambda_permission" "apigw_auth_cpf" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.this["auth-cpf"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this.execution_arn}/*/*/auth"
}

resource "aws_lambda_permission" "apigw_authorizer" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.this["authorizer"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this.execution_arn}/authorizers/${aws_apigatewayv2_authorizer.jwt.id}"
}
