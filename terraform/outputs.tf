output "api_url" {
  description = "Публічна адреса приймача (база для API_URL емулятора)"
  value       = aws_apigatewayv2_api.api.api_endpoint
}

output "queue_url" {
  value = aws_sqs_queue.measurements.url
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.url
}

output "db_endpoint" {
  value = aws_db_instance.db.address
}

output "ingest_function" {
  value = aws_lambda_function.ingest.function_name
}

output "processor_function" {
  value = aws_lambda_function.processor.function_name
}

output "history_function" {
  value = aws_lambda_function.history.function_name
}
