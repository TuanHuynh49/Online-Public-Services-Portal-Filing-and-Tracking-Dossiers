# Infrastructure as Code (Terraform) — Online Public Services Portal

Declarative Terraform HCL configuration recreating the complete Online Public Services Portal and CloudWatch Monitoring stack on **AWS Academy Learner Lab (`us-east-1`)** using the pre-existing **`LabRole`** (zero IAM User/Role/Policy creation).

## 1. File Layout

| File | Responsibility |
|---|---|
| `providers.tf` | Terraform `>= 1.5`, AWS provider (`us-east-1`), automatic `default_tags` (`Project`, `Owner`) |
| `variables.tf` | Parameterized inputs (`lab_role_arn`, bucket names, `log_retention_days`, optional alert SNS) |
| `storage.tf` | DynamoDB (`Dossiers`, `ProcessingLogs`), S3 private + CORS, S3 Static Website, SNS topic |
| `compute.tf` | 5 Python 3.12 Lambda functions + Step Functions `osp-dossier-workflow` (reusing `var.lab_role_arn`) |
| `api_gateway.tf` | HTTP API Gateway v2 (`OnlinePublicServicesAPI`), 4 routes, `$default` AutoDeploy, CORS |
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

## 3. Deploy to AWS Learner Lab (`us-east-1`)

1. Copy `terraform.tfvars.example` to `terraform.tfvars` and set `lab_role_arn` plus globally unique bucket names.
2. Plan and apply:

```bash
cd iac
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

3. Copy the `api_base_url` output into `web/app.js` (`API_BASE_URL`) and upload `web/` to the Static Website bucket:

```bash
aws s3 sync ../web s3://<web_portal_bucket_name> --delete --region us-east-1
```

## 4. Verify CloudWatch Monitoring & Alarms

- **Log Groups**: Open **CloudWatch → Logs → Log groups** and confirm all 6 groups show `14 days` retention.
- **Dashboard**: Open **CloudWatch → Dashboards → `osp-portal-dashboard`** after running test traffic.
- **Alarm Test**: Invoke `osp-update-status` once with an invalid payload (e.g. `{}`) to confirm `OspLambdaErrorsAlarm` transitions `OK → ALARM → OK`.

## 5. Safe Teardown (Cleanup After Demo / Session)

Empty both S3 buckets first so `terraform destroy` succeeds cleanly:

```bash
aws s3 rm s3://<attachments_bucket_name> --recursive --region us-east-1
aws s3 rm s3://<web_portal_bucket_name> --recursive --region us-east-1
cd iac
terraform destroy
```
