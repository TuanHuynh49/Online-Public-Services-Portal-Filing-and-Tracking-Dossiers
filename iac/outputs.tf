output "api_base_url" {
  description = "Base Invoke URL of OnlinePublicServicesAPI (paste into web/app.js API_BASE_URL)."
  value       = aws_apigatewayv2_api.portal.api_endpoint
}

output "web_portal_url" {
  description = "Public URL of the S3 Static Website hosting the Online Public Services Portal."
  value       = "http://${aws_s3_bucket_website_configuration.web_portal.website_endpoint}"
}

output "attachments_bucket_name" {
  description = "Private S3 bucket name for citizen PDF attachments."
  value       = aws_s3_bucket.attachments.bucket
}

output "state_machine_arn" {
  description = "ARN of the osp-dossier-workflow Step Functions state machine."
  value       = aws_sfn_state_machine.dossier_workflow.arn
}

output "notifications_topic_arn" {
  description = "ARN of the DossierNotifications SNS topic."
  value       = aws_sns_topic.dossier_notifications.arn
}

output "dashboard_name" {
  description = "Amazon CloudWatch Dashboard name in us-east-1."
  value       = aws_cloudwatch_dashboard.portal.dashboard_name
}
