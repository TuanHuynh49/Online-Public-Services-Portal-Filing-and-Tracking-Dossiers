# Infrastructure as Code (Terraform) — Online Public Services Portal

Declarative Terraform HCL configuration recreating the complete Online Public Services Portal and CloudWatch Monitoring stack on **AWS Academy Learner Lab (`us-east-1`)** using the pre-existing **`LabRole`** (zero IAM User/Role/Policy creation).

## 1. File Layout

| File | Responsibility |
|---|---|
| `providers.tf` | Terraform `>= 1.5`, AWS provider (`us-east-1`), automatic `default_tags` (`Project`, `Owner`) |
| `variables.tf` | Parameterized inputs (`lab_role_arn`, bucket names, `log_retention_days`, sensitive `officer_api_key`, optional alert SNS) |
| `storage.tf` | DynamoDB (`Dossiers` + GSI `status-updated_at-index`, `ProcessingLogs`), S3 private + CORS, S3 Static Website |
| `compute.tf` | 5 Python 3.12 Lambda functions, SNS topic `DossierNotifications`, Step Functions `osp-dossier-workflow` (reusing `var.lab_role_arn`) |
| `api_gateway.tf` | HTTP API Gateway v2 (`OnlinePublicServicesAPI`), 6 routes, `$default` AutoDeploy, CORS (`X-Officer-Key`) |
| `monitoring.tf` | 6 CloudWatch Log Groups (14-day retention), `osp-portal-dashboard`, 3 error Alarms |
| `outputs.tf` | `api_base_url`, `web_portal_url`, `attachments_bucket_name`, `state_machine_arn`, `notifications_topic_arn`, `dashboard_name` |
| `terraform.tfvars.example` | Safe placeholder variable template (no real Account IDs) |

## 2. Offline Validation (No AWS Credentials Required)

```bash
cd iac
terraform fmt -check
terraform init -backend=false
terraform validate
```

Run the automated Learner Lab governance tests from repository root:

```bash
python -m unittest tests/test_iac_terraform.py -v
```

## 3. Deploy to a Single AWS Learner Lab Account (`us-east-1`)

1. Pre-create both S3 buckets once via AWS CLI (required because AWS Learner Lab SCP denies `s3:GetBucketObjectLockConfiguration` on Terraform's `aws_s3_bucket` resource; Terraform manages all bucket sub-resources such as encryption, versioning, public access block, CORS, website hosting, and bucket policy):

```bash
aws s3 mb s3://<attachments_bucket_name> --region us-east-1
aws s3 mb s3://<web_portal_bucket_name> --region us-east-1
```

2. Copy `terraform.tfvars.example` to `terraform.tfvars` and set `lab_role_arn` (your single consolidated Learner Lab account) plus the two bucket names above.
3. Plan and apply:

```bash
cd iac
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

4. Copy the `api_base_url` output into `web/app.js` (`API_BASE_URL`), upload `web/` to the Static Website bucket, and confirm your email subscription on SNS topic `DossierNotifications`:

```bash
aws s3 sync ../web s3://<web_portal_bucket_name> --delete --region us-east-1
```

## 4. Verify CloudWatch Monitoring & Alarms

- **Log Groups**: Open **CloudWatch → Logs → Log groups** and confirm all 6 groups show `14 days` retention.
- **Dashboard**: Open **CloudWatch → Dashboards → `osp-portal-dashboard`** after running test traffic.
- **Alarm Test**: Invoke `osp-update-status` once with an invalid payload (e.g. `{}`) to confirm `OspLambdaErrorsAlarm` transitions `OK → ALARM → OK`.

## 5. Safe Teardown (Cleanup After Demo / Session)

Empty both S3 buckets first, run `terraform destroy`, and optionally remove the two pre-created S3 buckets:

> **Note on S3 Versioning:** Because `<attachments_bucket_name>` has Versioning enabled, `aws s3 rm --recursive` leaves object versions and delete markers behind. Use the **Empty** button in the **Amazon S3 Console** for `<attachments_bucket_name>` before running `aws s3 rb`.

```bash
# Empty the static website bucket (non-versioned)
aws s3 rm s3://<web_portal_bucket_name> --recursive --region us-east-1
# Empty <attachments_bucket_name> (versioned) via S3 Console -> Empty
cd iac
terraform destroy
# Optional: remove the two pre-created empty buckets
aws s3 rb s3://<attachments_bucket_name> --region us-east-1
aws s3 rb s3://<web_portal_bucket_name> --region us-east-1
```
