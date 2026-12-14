output "gateway_url" {
  description = "URL pública do sistema (API Gateway)."
  value       = aws_apigatewayv2_stage.default.invoke_url
}

output "sns_topic_arn" {
  description = "Tópico de eventos das OS."
  value       = aws_sns_topic.eventos_os.arn
}

output "functions" {
  description = "Nomes das Functions."
  value       = { for k, f in aws_lambda_function.this : k => f.function_name }
}
