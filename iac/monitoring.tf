locals {
  alarm_actions = var.operator_alert_topic_arn != "" ? [var.operator_alert_topic_arn] : []
}

# ============================================================================
# 1. Sáu CloudWatch Log Groups với giới hạn lưu trữ (mặc định 14 ngày)
# ============================================================================
resource "aws_cloudwatch_log_group" "upload_url" {
  name              = "/aws/lambda/osp-upload-url"
  retention_in_days = var.log_retention_days
}

resource "aws_cloudwatch_log_group" "submit" {
  name              = "/aws/lambda/osp-submit"
  retention_in_days = var.log_retention_days
}

resource "aws_cloudwatch_log_group" "track" {
  name              = "/aws/lambda/osp-track"
  retention_in_days = var.log_retention_days
}

resource "aws_cloudwatch_log_group" "update_status" {
  name              = "/aws/lambda/osp-update-status"
  retention_in_days = var.log_retention_days
}

resource "aws_cloudwatch_log_group" "review_decision" {
  name              = "/aws/lambda/osp-review-decision"
  retention_in_days = var.log_retention_days
}

resource "aws_cloudwatch_log_group" "step_functions" {
  name              = "/aws/vendedlogs/states/osp-dossier-workflow"
  retention_in_days = var.log_retention_days
}

# ============================================================================
# 2. CloudWatch Dashboard hợp nhất 4 hàng (osp-portal-dashboard)
# ============================================================================
resource "aws_cloudwatch_dashboard" "portal" {
  dashboard_name = "osp-portal-dashboard"

  dashboard_body = jsonencode({
    widgets = [
      # Hàng 1 (Trái): Số lượt gọi 5 Lambda
      {
        type   = "metric"
        x      = 0
        y      = 0
        width  = 12
        height = 6
        properties = {
          title   = "Lambda Invocations (All 5 Functions)"
          region  = var.aws_region
          stat    = "Sum"
          period  = 300
          view    = "timeSeries"
          metrics = [
            ["AWS/Lambda", "Invocations", "FunctionName", aws_lambda_function.upload_url.function_name],
            [".", ".", ".", aws_lambda_function.submit.function_name],
            [".", ".", ".", aws_lambda_function.track.function_name],
            [".", ".", ".", aws_lambda_function.update_status.function_name],
            [".", ".", ".", aws_lambda_function.review_decision.function_name]
          ]
        }
      },
      # Hàng 1 (Phải): Số lỗi 5 Lambda
      {
        type   = "metric"
        x      = 12
        y      = 0
        width  = 12
        height = 6
        properties = {
          title   = "Lambda Errors (All 5 Functions)"
          region  = var.aws_region
          stat    = "Sum"
          period  = 300
          view    = "timeSeries"
          metrics = [
            ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.upload_url.function_name],
            [".", ".", ".", aws_lambda_function.submit.function_name],
            [".", ".", ".", aws_lambda_function.track.function_name],
            [".", ".", ".", aws_lambda_function.update_status.function_name],
            [".", ".", ".", aws_lambda_function.review_decision.function_name]
          ]
        }
      },
      # Hàng 2 (Toàn chiều ngang): Thời gian chạy Lambda (Avg & Max ms)
      {
        type   = "metric"
        x      = 0
        y      = 6
        width  = 24
        height = 6
        properties = {
          title   = "Lambda Execution Duration (Avg & Max ms)"
          region  = var.aws_region
          period  = 300
          view    = "timeSeries"
          metrics = [
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.upload_url.function_name, { stat = "Average" }],
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.upload_url.function_name, { stat = "Maximum" }],
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.submit.function_name, { stat = "Average" }],
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.submit.function_name, { stat = "Maximum" }],
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.track.function_name, { stat = "Average" }],
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.update_status.function_name, { stat = "Average" }],
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.review_decision.function_name, { stat = "Average" }]
          ]
        }
      },
      # Hàng 3 (Trái): Step Functions Executions
      {
        type   = "metric"
        x      = 0
        y      = 12
        width  = 12
        height = 6
        properties = {
          title   = "Step Functions Executions (osp-dossier-workflow)"
          region  = var.aws_region
          stat    = "Sum"
          period  = 300
          view    = "timeSeries"
          metrics = [
            ["AWS/States", "ExecutionsStarted", "StateMachineArn", aws_sfn_state_machine.dossier_workflow.arn],
            [".", "ExecutionsSucceeded", ".", "."],
            [".", "ExecutionsFailed", ".", "."]
          ]
        }
      },
      # Hàng 3 (Phải): Step Functions Execution Time
      {
        type   = "metric"
        x      = 12
        y      = 12
        width  = 12
        height = 6
        properties = {
          title   = "Step Functions Execution Time (ms)"
          region  = var.aws_region
          period  = 300
          view    = "timeSeries"
          metrics = [
            ["AWS/States", "ExecutionTime", "StateMachineArn", aws_sfn_state_machine.dossier_workflow.arn, { stat = "Average" }],
            [".", ".", ".", ".", { stat = "Maximum" }]
          ]
        }
      },
      # Hàng 4 (Trái): HTTP API Gateway Requests & Errors
      {
        type   = "metric"
        x      = 0
        y      = 18
        width  = 12
        height = 6
        properties = {
          title   = "HTTP API Gateway Requests & Errors (OnlinePublicServicesAPI)"
          region  = var.aws_region
          stat    = "Sum"
          period  = 300
          view    = "timeSeries"
          metrics = [
            ["AWS/ApiGateway", "Count", "ApiId", aws_apigatewayv2_api.osp_api.id],
            [".", "4xx", ".", "."],
            [".", "5xx", ".", "."]
          ]
        }
      },
      # Hàng 4 (Phải): HTTP API Gateway Latency
      {
        type   = "metric"
        x      = 12
        y      = 18
        width  = 12
        height = 6
        properties = {
          title   = "HTTP API Gateway Latency (ms)"
          region  = var.aws_region
          period  = 300
          view    = "timeSeries"
          metrics = [
            ["AWS/ApiGateway", "Latency", "ApiId", aws_apigatewayv2_api.osp_api.id, { stat = "Average" }],
            [".", "Latency", ".", ".", { stat = "Maximum" }],
            [".", "IntegrationLatency", ".", ".", { stat = "Average" }]
          ]
        }
      }
    ]
  })
}

# ============================================================================
# 3. Ba CloudWatch Alarms cảnh báo lỗi (treat_missing_data = notBreaching)
# ============================================================================
resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = "OspLambdaErrorsAlarm"
  alarm_description   = "Triggers when total errors across all 5 OSP Lambda functions reach >= 1 in 5 minutes."
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions

  metric_query {
    id          = "total_errors"
    expression  = "SUM([e1, e2, e3, e4, e5])"
    label       = "Total Lambda Errors"
    return_data = true
  }

  metric_query {
    id = "e1"
    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Errors"
      period      = 300
      stat        = "Sum"
      dimensions  = { FunctionName = aws_lambda_function.upload_url.function_name }
    }
  }

  metric_query {
    id = "e2"
    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Errors"
      period      = 300
      stat        = "Sum"
      dimensions  = { FunctionName = aws_lambda_function.submit.function_name }
    }
  }

  metric_query {
    id = "e3"
    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Errors"
      period      = 300
      stat        = "Sum"
      dimensions  = { FunctionName = aws_lambda_function.track.function_name }
    }
  }

  metric_query {
    id = "e4"
    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Errors"
      period      = 300
      stat        = "Sum"
      dimensions  = { FunctionName = aws_lambda_function.update_status.function_name }
    }
  }

  metric_query {
    id = "e5"
    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Errors"
      period      = 300
      stat        = "Sum"
      dimensions  = { FunctionName = aws_lambda_function.review_decision.function_name }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "step_functions_failed" {
  alarm_name          = "OspStepFunctionsFailedAlarm"
  alarm_description   = "Triggers when osp-dossier-workflow has >= 1 failed execution in 5 minutes."
  namespace           = "AWS/States"
  metric_name         = "ExecutionsFailed"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions

  dimensions = {
    StateMachineArn = aws_sfn_state_machine.dossier_workflow.arn
  }
}

resource "aws_cloudwatch_metric_alarm" "api_gateway_5xx" {
  alarm_name          = "OspApiGateway5xxAlarm"
  alarm_description   = "Triggers when OnlinePublicServicesAPI returns >= 1 HTTP 5xx error in 5 minutes."
  namespace           = "AWS/ApiGateway"
  metric_name         = "5xx"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions

  dimensions = {
    ApiId = aws_apigatewayv2_api.osp_api.id
  }
}
