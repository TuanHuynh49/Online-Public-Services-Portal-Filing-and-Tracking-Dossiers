
# ============================================================
# API Gateway (HTTP API v2)
# Online Public Services Portal
# ============================================================

locals {
  api_routes = {
    upload_url = {
      route_key     = "POST /upload-url"
      invoke_arn    = aws_lambda_function.upload_url.invoke_arn
      function_name = aws_lambda_function.upload_url.function_name

      statement_id = "f66e034e-e408-5102-b0ee-2f5b41282c1d"
      source_arn   = "${aws_apigatewayv2_api.osp_api.execution_arn}/*/*/upload-url"
    }

    submit = {
      route_key     = "POST /dossiers"
      invoke_arn    = aws_lambda_function.submit.invoke_arn
      function_name = aws_lambda_function.submit.function_name

      statement_id = "ec558cdf-4865-5d47-967e-9c8237123a72"
      source_arn   = "${aws_apigatewayv2_api.osp_api.execution_arn}/*/*/dossiers"
    }

    track = {
      route_key     = "GET /dossiers/{dossier_code}"
      invoke_arn    = aws_lambda_function.track.invoke_arn
      function_name = aws_lambda_function.track.function_name

      statement_id = "cebfacc4-f96c-5065-85c2-32d4203ec8dd"
      source_arn   = "${aws_apigatewayv2_api.osp_api.execution_arn}/*/*/dossiers/{dossier_code}"
    }

    review_decision = {
      route_key     = "POST /dossiers/{dossier_code}/review"
      invoke_arn    = aws_lambda_function.review_decision.invoke_arn
      function_name = aws_lambda_function.review_decision.function_name

      statement_id = "cdb7d7c4-67e2-58a2-bed0-1a97f9973f54"
      source_arn   = "${aws_apigatewayv2_api.osp_api.execution_arn}/*/*/dossiers/{dossier_code}/review"

      description = "Integration for dossier review decision"
    }

    officer_dossiers = {
      route_key     = "GET /officer/dossiers"
      invoke_arn    = aws_lambda_function.review_decision.invoke_arn
      function_name = aws_lambda_function.review_decision.function_name

      statement_id = "allow-apigw-officer-dossiers-list"
      source_arn   = "${aws_apigatewayv2_api.osp_api.execution_arn}/*/*/officer/dossiers"

      description = "Authenticated officer queue listing via Dossiers GSI"
    }

    officer_attachment = {
      route_key     = "GET /dossiers/{dossier_code}/attachment"
      invoke_arn    = aws_lambda_function.review_decision.invoke_arn
      function_name = aws_lambda_function.review_decision.function_name

      statement_id = "allow-apigw-officer-dossier-attachment"
      source_arn   = "${aws_apigatewayv2_api.osp_api.execution_arn}/*/*/dossiers/{dossier_code}/attachment"

      description = "Authenticated officer Presigned GET URL for private S3 PDF"
    }
  }
}

# ------------------------------------------------------------
# 1. HTTP API & CORS Configuration
# ------------------------------------------------------------

resource "aws_apigatewayv2_api" "osp_api" {
  name          = "OnlinePublicServicesAPI"
  protocol_type = "HTTP"

  cors_configuration {
    allow_origins = [local.allowed_origin]
    allow_methods = ["GET", "POST", "OPTIONS"]
    allow_headers = ["Content-Type", "X-Officer-Key"]
    max_age       = 3000
  }
}

# ------------------------------------------------------------
# 2. Default Stage (Auto-deploy)
# ------------------------------------------------------------

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.osp_api.id
  name        = "$default"
  auto_deploy = true
}

# ------------------------------------------------------------
# 3. Lambda Proxy Integrations
# ------------------------------------------------------------

resource "aws_apigatewayv2_integration" "lambda" {
  for_each = local.api_routes

  api_id = aws_apigatewayv2_api.osp_api.id

  integration_type = "AWS_PROXY"

  integration_uri = each.value.invoke_arn

  integration_method     = "POST"
  payload_format_version = "2.0"

  description = try(each.value.description, null)

  timeout_milliseconds = 30000
}

# ------------------------------------------------------------
# 4. Routes
# ------------------------------------------------------------

resource "aws_apigatewayv2_route" "routes" {
  for_each = local.api_routes

  api_id    = aws_apigatewayv2_api.osp_api.id
  route_key = each.value.route_key

  target = "integrations/${aws_apigatewayv2_integration.lambda[each.key].id}"
}

# ------------------------------------------------------------
# 5. Lambda Invoke Permissions
# ------------------------------------------------------------

resource "aws_lambda_permission" "api_gw" {
  for_each = local.api_routes

  statement_id  = each.value.statement_id
  action        = "lambda:InvokeFunction"
  function_name = each.value.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = each.value.source_arn
}
