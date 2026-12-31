# Online Public Services Portal — Filing and Tracking Dossiers

An AWS Serverless web portal that simulates online administrative dossier submission, human-in-the-loop inter-departmental review, real-time status tracking, email notifications, CloudWatch observability, and reproducible Terraform Infrastructure as Code (IaC) within **AWS Academy Learner Lab (`us-east-1`, `LabRole`)**.

- **Course:** Cloud Computing (Batch 2 – Semester 1, 2026–2027) — HCMUTE
- **Team:** `24110143` Huỳnh Lê Anh Tuấn (Team Leader) · `24110082` Lê Khánh Duy (Member)
- **Compliance:** `us-east-1` only · Reuses `LabRole` (no IAM resource creation) · Mandatory tags (`Project`, `Owner`) · Simulated data only (no real PII)

---

## 1. System Architecture

![Serverless Architecture](docs/architecture_diagram.png)

| Layer | AWS Service / Tool | Resource(s) |
|---|---|---|
| **Frontend Portal** | Amazon S3 Static Website Hosting | Two-page portal (`web/index.html` for Citizens, `web/officer.html` for Reviewing Officers) |
| **API Layer** | Amazon API Gateway (HTTP API v2) | `OnlinePublicServicesAPI` (`$default` auto-deploy, origin-scoped CORS, 6 routes) |
| **Compute** | AWS Lambda (Python 3.12, 128 MB, 15s) | `osp-upload-url`, `osp-submit`, `osp-track`, `osp-update-status`, `osp-review-decision` |
| **Workflow** | AWS Step Functions (Standard) | `osp-dossier-workflow` (`waitForTaskToken` human-in-the-loop approval pattern) |
| **Database** | Amazon DynamoDB (`PAY_PER_REQUEST`) | `Dossiers` (PK: `dossier_code`, GSI: `status-updated_at-index`), `ProcessingLogs` (PK: `dossier_code`, SK: `event_id`) |
| **File Storage** | Amazon S3 (Private Bucket) | Versioned, SSE `AES256` + Bucket Key, Block All Public Access, 300s Presigned PUT & GET URLs |
| **Notifications** | Amazon SNS | `DossierNotifications` (Email subscriptions with `email` Message Attribute Filter Policy) |
| **Monitoring** | Amazon CloudWatch | 6 Log Groups (14-day retention), `osp-portal-dashboard`, 3 error Alarms (`notBreaching`) |
| **IaC** | Terraform (`iac/`) | Modular HCL configuration reusing `var.lab_role_arn` |

---

## 2. Two-Page Web Portal & Security Controls

To separate public citizen actions from internal officer approvals, the frontend is split into two dedicated pages sharing `web/app.js` and `web/style.css`:

1. **Citizen Portal (`web/index.html`)**
   - **Submit Dossier:** Validates PDF attachments client-side and server-side (`.pdf`, `application/pdf`, `<= 5 MB`, path traversal blocked), uploads directly from the browser to the private S3 bucket via a short-lived Presigned PUT URL (`POST /upload-url`), then creates the dossier and starts Step Functions (`POST /dossiers`).
   - **Track Status:** Queries `GET /dossiers/{dossier_code}` (also supports `?code=HS-...` deep links) to display the 4-stage workflow stepper and chronological `ProcessingLogs`. The `osp-track` function strips the internal Step Functions `task_token` from every response.
2. **Officer Review Portal (`web/officer.html`)**
   - Dedicated internal review page requiring an **Officer Access Key** sent via the `X-Officer-Key` request header across all three officer endpoints:
     - `GET /officer/dossiers?status=UNDER_REVIEW` — queries the `Dossiers` GSI (`status-updated_at-index`, avoiding table scans) to list dossiers with full applicant metadata while stripping `task_token`.
     - `GET /dossiers/{dossier_code}/attachment` — generates a short-lived (300s, `inline`) S3 Presigned GET URL so officers can inspect the private PDF attachment directly in the browser.
     - `POST /dossiers/{dossier_code}/review` — resumes Step Functions via `SendTaskSuccess` and executes `REMOVE task_token` so duplicate review attempts fail with `400 Bad Request`.
   - `osp-review-decision` verifies `X-Officer-Key` against the `OFFICER_API_KEY` environment variable using constant-time `hmac.compare_digest` (returning `401 Unauthorized` when missing or invalid).
   - Both API Gateway and `osp-review-decision` enforce origin-scoped CORS allowing `Content-Type` and `X-Officer-Key` headers.

---

## 3. Repository Structure

```text
Online-Public-Services-Portal-Filing-and-Tracking-Dossiers/
├── README.md                          # Project overview, deploy, test, and cleanup guide
├── .gitignore                         # Excludes *.tfvars, *.tfstate, tfplan, plan.txt, iac/.build/
├── docs/
│   ├── architecture_diagram.png       # Final serverless architecture diagram (2-page web, GSI queue, PDF preview, X-Officer-Key, CloudWatch, IaC)
│   ├── dynamodb-schema.md             # DynamoDB Dossiers & ProcessingLogs schema design
│   ├── terraform-summary.md           # Detailed Terraform resource summary
│   └── Week_*_Progress_Report.pdf     # Weekly progress reports (Weeks 1–3)
├── iac/
│   ├── providers.tf                   # AWS & Archive providers, us-east-1, default_tags (Project, Owner)
│   ├── variables.tf                   # Parameterized inputs (lab_role_arn, buckets, sensitive officer_api_key)
│   ├── storage.tf                     # DynamoDB tables (+ GSI), private S3 sub-resources, S3 Static Website config
│   ├── compute.tf                     # Archive packaging, 5 Lambdas, SNS topic, Step Functions state machine
│   ├── api_gateway.tf                 # HTTP API v2, $default stage, 6 routes, CORS, Lambda permissions
│   ├── monitoring.tf                  # 6 CloudWatch Log Groups (14d), osp-portal-dashboard, 3 Alarms
│   ├── outputs.tf                     # api_base_url, web_portal_url, bucket, state machine, SNS, dashboard
│   ├── terraform.tfvars.example       # Safe placeholder variable template (no real IDs or secrets)
│   └── README.md                      # Detailed Terraform usage notes
├── lambda/
│   ├── upload_url/lambda_function.py  # POST /upload-url — Presigned PUT URL + PDF validation
│   ├── submit/lambda_function.py      # POST /dossiers — Save dossier & start Step Functions
│   ├── track/lambda_function.py       # GET /dossiers/{dossier_code} — Lookup & strip task_token
│   ├── update_status/lambda_function.py # Step Functions task — Update DynamoDB, logs & SNS
│   └── review_decision/lambda_function.py # Officer APIs: queue (GSI), Presigned GET PDF, review decision (X-Officer-Key)
├── statemachine/
│   └── dossier_workflow.asl.json      # Step Functions ASL definition (waitForTaskToken)
├── tests/
│   ├── test_upload_url.py             # 14 unit tests
│   ├── test_submit.py                 # 22 unit tests
│   ├── test_track.py                  # 15 unit tests (including TC-15 task_token stripping)
│   ├── test_update_status.py          # 3 unit tests
│   ├── test_review_decision.py        # 11 unit tests (401 auth, OPTIONS, GSI queue, PDF presigned GET, decision)
│   └── test_iac_terraform.py          # 4 Learner Lab IaC governance tests
└── web/
    ├── index.html                     # Citizen Portal (Submit Dossier & Track Status)
    ├── officer.html                   # Officer Review Portal (X-Officer-Key protected)
    ├── app.js                         # Shared API client & UI logic for both pages
    └── style.css                      # Shared styling
```

---

## 4. Deploy Guide (Single AWS Learner Lab Account)

> Detailed Terraform notes are also available in [iac/README.md](iac/README.md) and [docs/terraform-summary.md](docs/terraform-summary.md).

### Prerequisites
- Active **AWS Academy Learner Lab** session in **`us-east-1`** with AWS CLI configured (e.g., AWS CloudShell).
- **Terraform `>= 1.5.0`** installed.

### Step 1 — Pre-create Both S3 Buckets via AWS CLI
AWS Learner Lab Service Control Policies (SCPs) deny `s3:GetBucketObjectLockConfiguration`, which causes Terraform's `aws_s3_bucket` resource to fail. Create both buckets once via AWS CLI; Terraform manages all security, CORS, encryption, versioning, website hosting, and policy sub-resources:

```bash
aws s3 mb s3://<attachments_bucket_name> --region us-east-1
aws s3 mb s3://<web_portal_bucket_name> --region us-east-1
```

### Step 2 — Configure `iac/terraform.tfvars` (Never Commit to Git)
Copy the template and fill in your Learner Lab `LabRole` ARN, globally unique bucket names, and an officer access key:

```bash
cp iac/terraform.tfvars.example iac/terraform.tfvars
```

Example `iac/terraform.tfvars`:

```hcl
aws_region               = "us-east-1"
lab_role_arn             = "arn:aws:iam::<YOUR_12_DIGIT_ACCOUNT_ID>:role/LabRole"
owner_tag                = "24110143-24110082"
attachments_bucket_name  = "<attachments_bucket_name>"
web_portal_bucket_name   = "<web_portal_bucket_name>"
log_retention_days       = 14
operator_alert_topic_arn = ""
officer_api_key          = "<STRONG_OFFICER_SECRET_KEY>"
```

### Step 3 — Provision Infrastructure with Terraform
```bash
cd iac
terraform fmt -check
terraform init
terraform validate
terraform plan -out=tfplan
terraform apply tfplan
terraform output
```

### Step 4 — Connect & Upload the Two-Page Static Website
1. Copy `api_base_url` from `terraform output` into `API_BASE_URL` at the top of `web/app.js` (no trailing slash).
2. Upload the `web/` directory to the Static Website bucket:

```bash
aws s3 sync ../web s3://<web_portal_bucket_name> --delete --region us-east-1
```

3. Open the two portal URLs:
   - **Citizen Portal:** `http://<web_portal_bucket_name>.s3-website-us-east-1.amazonaws.com/index.html`
   - **Officer Review Portal:** `http://<web_portal_bucket_name>.s3-website-us-east-1.amazonaws.com/officer.html`

### Step 5 — Confirm SNS Email Subscription
In **Amazon SNS → Topics → `DossierNotifications`**, create an **Email** subscription with a **Message attributes** filter policy (lowercase applicant email), then click the confirmation link in your inbox:

```json
{
  "email": ["applicant@example.com"]
}
```

---

## 5. Automated Testing (69 Tests)

Run the complete Python `unittest` suite (69 tests across all 5 Lambda functions and Terraform governance rules — run on AWS CloudShell or any Python 3 environment with `boto3` installed):

```bash
python3 -m unittest discover -s tests -v
```

To run the local tests that do not require `boto3` (`test_iac_terraform.py`, `test_update_status.py`, `test_review_decision.py` — 18 tests):

```bash
python -m unittest tests/test_iac_terraform.py tests/test_update_status.py tests/test_review_decision.py -v
```

---

## 6. Cleanup & Resource Teardown

Always tear down all resources after completing testing and recording the demo video so Learner Lab credits are preserved:

1. **Empty both S3 buckets first:**
   - Because `<attachments_bucket_name>` has **Versioning enabled**, `aws s3 rm --recursive` leaves object versions and delete markers behind. Use the **Empty** button in the **Amazon S3 Console** for `<attachments_bucket_name>` (or delete all object versions via CLI), and empty `<web_portal_bucket_name>`:
     ```bash
     aws s3 rm s3://<web_portal_bucket_name> --recursive --region us-east-1
     ```
2. **Destroy all Terraform-managed resources:**
   ```bash
   cd iac
   terraform destroy
   ```
3. **Remove the two pre-created empty S3 buckets (optional):**
   ```bash
   aws s3 rb s3://<attachments_bucket_name> --region us-east-1
   aws s3 rb s3://<web_portal_bucket_name> --region us-east-1
   ```
4. **Verify in AWS Console (`us-east-1`):** Confirm that Lambda, Step Functions, API Gateway, DynamoDB, SNS, S3, and CloudWatch Alarms/Dashboards/Log Groups contain no remaining project resources.
