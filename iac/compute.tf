
# ============================================================
# Lambda Functions
# Online Public Services Portal
# ============================================================

locals {
  lambda_role_arn = "arn:aws:iam::992382402112:role/LabRole"

  allowed_origin = "http://osp-portal-web-24110143.s3-website-us-east-1.amazonaws.com"

  lambda_runtime = "python3.13"
  lambda_handler = "lambda_function.lambda_handler"
}

# ------------------------------------------------------------
# 1. Upload URL
# ------------------------------------------------------------

resource "aws_lambda_function" "upload_url" {
  function_name = "upload_url"
  role          = local.lambda_role_arn
  runtime       = local.lambda_runtime
  handler       = local.lambda_handler

  filename         = "${path.module}/../lambda/upload_url/upload_url.zip"
  source_code_hash = filebase64sha256("${path.module}/../lambda/upload_url/upload_url.zip")

  timeout       = 3
  memory_size   = 128
  architectures = ["x86_64"]

  environment {
    variables = {
      BUCKET_NAME    = "osp-dossiers-24110082-bucket"
      ALLOWED_ORIGIN = local.allowed_origin
    }
  }
}

# ------------------------------------------------------------
# 2. Submit Dossier
# ------------------------------------------------------------

resource "aws_lambda_function" "submit" {
  function_name = "submit"
  role          = local.lambda_role_arn
  runtime       = local.lambda_runtime
  handler       = local.lambda_handler

  filename         = "${path.module}/../lambda/submit/submit.zip"
  source_code_hash = filebase64sha256("${path.module}/../lambda/submit/submit.zip")

  timeout       = 3
  memory_size   = 128
  architectures = ["x86_64"]

  environment {
    variables = {
      LOGS_TABLE        = "ProcessingLogs"
      STATE_MACHINE_ARN = "arn:aws:states:us-east-1:992382402112:stateMachine:osp-dossier-workflow"
      DOSSIERS_TABLE    = "Dossiers"
      BUCKET_NAME       = "osp-dossiers-24110082-bucket"
      ALLOWED_ORIGIN    = local.allowed_origin
    }
  }
}

# ------------------------------------------------------------
# 3. Track Dossier
# ------------------------------------------------------------

resource "aws_lambda_function" "track" {
  function_name = "track"
  role          = local.lambda_role_arn
  runtime       = local.lambda_runtime
  handler       = local.lambda_handler

  filename         = "${path.module}/../lambda/track/track.zip"
  source_code_hash = filebase64sha256("${path.module}/../lambda/track/track.zip")

  timeout       = 3
  memory_size   = 128
  architectures = ["x86_64"]

  environment {
    variables = {
      LOGS_TABLE     = "ProcessingLogs"
      DOSSIERS_TABLE = "Dossiers"
      ALLOWED_ORIGIN = local.allowed_origin
    }
  }
}

# ------------------------------------------------------------
# 4. Update Status
# ------------------------------------------------------------

resource "aws_lambda_function" "update_status" {
  function_name = "osp-update-status"
  role          = local.lambda_role_arn
  runtime       = local.lambda_runtime
  handler       = local.lambda_handler

  filename         = "${path.module}/../lambda/update_status.zip"
  source_code_hash = filebase64sha256("${path.module}/../lambda/update_status.zip")

  timeout       = 10
  memory_size   = 128
  architectures = ["x86_64"]

  environment {
    variables = {
      LOGS_TABLE     = "ProcessingLogs"
      SNS_TOPIC_ARN  = "arn:aws:sns:us-east-1:992382402112:DossierNotifications"
      DOSSIERS_TABLE = "Dossiers"
    }
  }
}

# ------------------------------------------------------------
# 5. Review Decision
# ------------------------------------------------------------

resource "aws_lambda_function" "review_decision" {
  function_name = "osp-review-decision"
  role          = local.lambda_role_arn
  runtime       = local.lambda_runtime
  handler       = local.lambda_handler

  filename         = "${path.module}/../lambda/review_decision.zip"
  source_code_hash = filebase64sha256("${path.module}/../lambda/review_decision.zip")

  timeout       = 10
  memory_size   = 128
  architectures = ["x86_64"]

  environment {
    variables = {
      DOSSIERS_TABLE = "Dossiers"
    }
  }
}
