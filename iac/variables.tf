variable "aws_region" {
  description = "Target AWS Learner Lab region (strictly us-east-1)."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = var.aws_region == "us-east-1"
    error_message = "AWS Learner Lab compliance requires aws_region to be us-east-1."
  }
}

variable "project_name" {
  description = "Project name"
  type        = string
  default     = "Online-Public-Services-Portal"
}

variable "owner_id" {
  description = "Project owner student ID"
  type        = string
  default     = "24110082"
}

variable "lab_role_arn" {
  description = "Pre-existing AWS Learner Lab IAM Role ARN (reused by all Lambdas and Step Functions; no IAM roles are created)."
  type        = string

  validation {
    condition     = can(regex("^arn:aws:iam::[0-9]{12}:role/LabRole$", var.lab_role_arn))
    error_message = "lab_role_arn must match arn:aws:iam::<12-digit-account-id>:role/LabRole."
  }
}

variable "owner_tag" {
  description = "Student ID(s) applied to the mandatory Owner tag on all resources."
  type        = string
  default     = "24110143-24110082"

  validation {
    condition     = length(trimspace(var.owner_tag)) > 0
    error_message = "owner_tag must be a non-empty string."
  }
}

variable "attachments_bucket_name" {
  description = "Globally unique lowercase name for the private S3 PDF attachments bucket."
  type        = string
}

variable "web_portal_bucket_name" {
  description = "Globally unique lowercase name for the public S3 Static Website bucket."
  type        = string
}

variable "log_retention_days" {
  description = "CloudWatch Log Group retention period in days (7 or 14)."
  type        = number
  default     = 14

  validation {
    condition     = contains([7, 14], var.log_retention_days)
    error_message = "log_retention_days must be either 7 or 14."
  }
}

variable "operator_alert_topic_arn" {
  description = "Optional SNS Topic ARN for CloudWatch Alarm notifications (leave empty to omit alarm actions)."
  type        = string
  default     = ""
}