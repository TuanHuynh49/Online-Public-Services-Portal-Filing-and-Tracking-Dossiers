locals {
  allowed_origin = "http://${var.web_portal_bucket_name}.s3-website-${var.aws_region}.amazonaws.com"
}

resource "aws_sns_topic" "dossier_notifications" {
  name = "DossierNotifications"
}

# ============================================================================
# 1. Tự động nén 5 file lambda_function.py thành 5 file .zip
# ============================================================================
data "archive_file" "upload_url" {
  type        = "zip"
  source_file = "${path.module}/../lambda/upload_url/lambda_function.py"
  output_path = "${path.module}/.build/upload_url.zip"
}

data "archive_file" "submit" {
  type        = "zip"
  source_file = "${path.module}/../lambda/submit/lambda_function.py"
  output_path = "${path.module}/.build/submit.zip"
}

data "archive_file" "track" {
  type        = "zip"
  source_file = "${path.module}/../lambda/track/lambda_function.py"
  output_path = "${path.module}/.build/track.zip"
}

data "archive_file" "update_status" {
  type        = "zip"
  source_file = "${path.module}/../lambda/update_status/lambda_function.py"
  output_path = "${path.module}/.build/update_status.zip"
}

data "archive_file" "review_decision" {
  type        = "zip"
  source_file = "${path.module}/../lambda/review_decision/lambda_function.py"
  output_path = "${path.module}/.build/review_decision.zip"
}

# ============================================================================
# 2. Khai báo 5 hàm AWS Lambda (Python 3.12, tái sử dụng var.lab_role_arn)
# ============================================================================
resource "aws_lambda_function" "upload_url" {
  function_name    = "osp-upload-url"
  role             = var.lab_role_arn
  runtime          = "python3.12"
  handler          = "lambda_function.lambda_handler"
  filename         = data.archive_file.upload_url.output_path
  source_code_hash = data.archive_file.upload_url.output_base64sha256
  timeout          = 15
  memory_size      = 128

  environment {
    variables = {
      BUCKET_NAME    = local.dossiers_bucket_name
      ALLOWED_ORIGIN = local.allowed_origin
    }
  }

  depends_on = [aws_cloudwatch_log_group.upload_url]
}

resource "aws_lambda_function" "submit" {
  function_name    = "osp-submit"
  role             = var.lab_role_arn
  runtime          = "python3.12"
  handler          = "lambda_function.lambda_handler"
  filename         = data.archive_file.submit.output_path
  source_code_hash = data.archive_file.submit.output_base64sha256
  timeout          = 15
  memory_size      = 128

  environment {
    variables = {
      DOSSIERS_TABLE    = aws_dynamodb_table.dossiers.name
      LOGS_TABLE        = aws_dynamodb_table.processing_logs.name
      BUCKET_NAME       = local.dossiers_bucket_name
      STATE_MACHINE_ARN = aws_sfn_state_machine.dossier_workflow.arn
      ALLOWED_ORIGIN    = local.allowed_origin
    }
  }

  depends_on = [aws_cloudwatch_log_group.submit]
}

resource "aws_lambda_function" "track" {
  function_name    = "osp-track"
  role             = var.lab_role_arn
  runtime          = "python3.12"
  handler          = "lambda_function.lambda_handler"
  filename         = data.archive_file.track.output_path
  source_code_hash = data.archive_file.track.output_base64sha256
  timeout          = 15
  memory_size      = 128

  environment {
    variables = {
      DOSSIERS_TABLE = aws_dynamodb_table.dossiers.name
      LOGS_TABLE     = aws_dynamodb_table.processing_logs.name
      ALLOWED_ORIGIN = local.allowed_origin
    }
  }

  depends_on = [aws_cloudwatch_log_group.track]
}

resource "aws_lambda_function" "update_status" {
  function_name    = "osp-update-status"
  role             = var.lab_role_arn
  runtime          = "python3.12"
  handler          = "lambda_function.lambda_handler"
  filename         = data.archive_file.update_status.output_path
  source_code_hash = data.archive_file.update_status.output_base64sha256
  timeout          = 15
  memory_size      = 128

  environment {
    variables = {
      DOSSIERS_TABLE = aws_dynamodb_table.dossiers.name
      LOGS_TABLE     = aws_dynamodb_table.processing_logs.name
      SNS_TOPIC_ARN  = aws_sns_topic.dossier_notifications.arn
    }
  }

  depends_on = [aws_cloudwatch_log_group.update_status]
}

resource "aws_lambda_function" "review_decision" {
  function_name    = "osp-review-decision"
  role             = var.lab_role_arn
  runtime          = "python3.12"
  handler          = "lambda_function.lambda_handler"
  filename         = data.archive_file.review_decision.output_path
  source_code_hash = data.archive_file.review_decision.output_base64sha256
  timeout          = 15
  memory_size      = 128

  environment {
    variables = {
      DOSSIERS_TABLE     = aws_dynamodb_table.dossiers.name
      ATTACHMENTS_BUCKET = local.dossiers_bucket_name
      ALLOWED_ORIGIN     = local.allowed_origin
      OFFICER_API_KEY    = var.officer_api_key
    }
  }

  depends_on = [aws_cloudwatch_log_group.review_decision]
}

# ============================================================================
# 3. Khai báo Step Functions State Machine (Standard, waitForTaskToken)
# ============================================================================
resource "aws_sfn_state_machine" "dossier_workflow" {
  name     = "osp-dossier-workflow"
  type     = "STANDARD"
  role_arn = var.lab_role_arn

  definition = templatefile("${path.module}/../statemachine/dossier_workflow.asl.json", {
    UpdateStatusFunctionArn = aws_lambda_function.update_status.arn
  })

  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.step_functions.arn}:*"
    include_execution_data = true
    level                  = "ERROR"
  }
}
