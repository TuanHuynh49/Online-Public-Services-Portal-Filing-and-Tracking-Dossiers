
# ============================================================
# DynamoDB Tables
# ============================================================

resource "aws_dynamodb_table" "dossiers" {
  name         = "Dossiers"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "dossier_code"

  attribute {
    name = "dossier_code"
    type = "S"
  }

  attribute {
    name = "status"
    type = "S"
  }

  attribute {
    name = "updated_at"
    type = "S"
  }

  global_secondary_index {
    name            = "status-updated_at-index"
    hash_key        = "status"
    range_key       = "updated_at"
    projection_type = "ALL"
  }

  deletion_protection_enabled = false

  tags = {
    Name = "Dossiers"
  }
}

resource "aws_dynamodb_table" "processing_logs" {
  name         = "ProcessingLogs"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "dossier_code"
  range_key    = "event_id"

  attribute {
    name = "dossier_code"
    type = "S"
  }

  attribute {
    name = "event_id"
    type = "S"
  }

  deletion_protection_enabled = false

  tags = {
    Name = "ProcessingLogs"
  }
}

# ============================================================
# Existing S3 Bucket Configuration
# The bucket itself is managed outside Terraform because
# AWS Learner Lab SCP denies GetBucketObjectLockConfiguration.
# ============================================================

locals {
  dossiers_bucket_name = var.attachments_bucket_name
}

# S3 Versioning

resource "aws_s3_bucket_versioning" "dossiers" {
  bucket = local.dossiers_bucket_name

  versioning_configuration {
    status = "Enabled"
  }
}

# S3 Server-Side Encryption (AES256)

resource "aws_s3_bucket_server_side_encryption_configuration" "dossiers" {
  bucket = local.dossiers_bucket_name

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }

    bucket_key_enabled = true
  }
}

# S3 Public Access Block

resource "aws_s3_bucket_public_access_block" "dossiers" {
  bucket = local.dossiers_bucket_name

  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

# S3 CORS Configuration

resource "aws_s3_bucket_cors_configuration" "dossiers" {
  bucket = local.dossiers_bucket_name

  cors_rule {
    allowed_headers = ["*"]
    allowed_methods = ["PUT", "GET", "HEAD"]
    allowed_origins = [local.allowed_origin]
    expose_headers  = ["ETag"]
    max_age_seconds = 3000
  }
}

# ============================================================
# Existing S3 Static Website Bucket Configuration (Single Account)
# Pre-create the bucket via `aws s3 mb` before `terraform apply`
# because AWS Learner Lab SCP denies GetBucketObjectLockConfiguration.
# ============================================================

resource "aws_s3_bucket_website_configuration" "web_portal" {
  bucket = var.web_portal_bucket_name

  index_document {
    suffix = "index.html"
  }

  error_document {
    key = "index.html"
  }
}

resource "aws_s3_bucket_public_access_block" "web_portal" {
  bucket = var.web_portal_bucket_name

  block_public_acls       = false
  ignore_public_acls      = false
  block_public_policy     = false
  restrict_public_buckets = false
}

resource "aws_s3_bucket_policy" "web_portal" {
  bucket = var.web_portal_bucket_name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "PublicReadGetObject"
        Effect    = "Allow"
        Principal = "*"
        Action    = "s3:GetObject"
        Resource  = "arn:aws:s3:::${var.web_portal_bucket_name}/*"
      }
    ]
  })

  depends_on = [aws_s3_bucket_public_access_block.web_portal]
}
