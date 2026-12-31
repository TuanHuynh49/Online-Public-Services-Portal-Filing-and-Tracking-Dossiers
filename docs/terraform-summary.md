# Tổng kết hạ tầng Terraform (`iac/`) — Online Public Services Portal

Tài liệu này tổng hợp toàn bộ tài nguyên AWS đang được khai báo bằng Terraform trong thư mục `iac/` cho dự án **Online Public Services Portal (Cổng dịch vụ công trực tuyến)** trên môi trường **AWS Academy Learner Lab (`us-east-1`)**.

---

## 1. Cấu trúc thư mục `iac/`

| File | Vai trò chính |
|---|---|
| `providers.tf` | Cấu hình Terraform `>= 1.5.0`, AWS Provider `~> 5.0`, region theo `var.aws_region` và `default_tags` (`Project`, `Owner`). |
| `variables.tf` | Khai báo các biến đầu vào và điều kiện kiểm tra (`validation`) phù hợp với AWS Learner Lab. |
| `storage.tf` | Khai báo 2 bảng DynamoDB (kèm GSI `status-updated_at-index`), cấu hình S3 bucket lưu file đính kèm và cấu hình S3 Static Website Hosting cho frontend. |
| `compute.tf` | Đóng gói và triển khai 5 hàm Lambda (Python 3.12), SNS Topic và Step Functions State Machine. |
| `api_gateway.tf` | Khai báo HTTP API Gateway v2, stage `$default`, 6 routes, integrations và quyền invoke Lambda. |
| `monitoring.tf` | Khai báo 6 CloudWatch Log Groups, 1 CloudWatch Dashboard và 3 CloudWatch Alarms. |
| `outputs.tf` | Xuất các giá trị đầu ra quan trọng sau khi `terraform apply`. |
| `terraform.tfvars.example` | File mẫu các biến cấu hình đầu vào. |

---

## 2. Biến cấu hình (`variables.tf`)

| Tên biến | Mặc định | Ràng buộc / Ghi chú |
|---|---|---|
| `aws_region` | `"us-east-1"` | Bắt buộc phải là `"us-east-1"` (theo quy định Learner Lab). |
| `lab_role_arn` | *(bắt buộc nhập)* | ARN của `LabRole` có sẵn (`arn:aws:iam::<12-digit>:role/LabRole`), dùng chung cho Lambda & Step Functions (không tự tạo IAM Role). |
| `owner_tag` | `"24110143-24110082"` | Không được để trống. |
| `attachments_bucket_name` | *(bắt buộc nhập)* | Tên S3 bucket private chứa file PDF đính kèm. |
| `web_portal_bucket_name` | *(bắt buộc nhập)* | Tên S3 bucket hosting static website frontend. |
| `log_retention_days` | `14` | Chỉ nhận `7` hoặc `14` ngày. |
| `operator_alert_topic_arn` | `""` | Tùy chọn SNS Topic ARN để nhận cảnh báo từ CloudWatch Alarms. |
| `officer_api_key` | `""` | `sensitive = true`; khóa xác thực header `X-Officer-Key` cho cả 3 endpoint cán bộ (`GET /officer/dossiers`, `GET .../attachment`, `POST .../review`; không lưu secret trong Git). |

---

## 3. Lưu trữ (`storage.tf`)

### 3.1. Amazon DynamoDB (2 bảng, `PAY_PER_REQUEST`, `deletion_protection_enabled = false`)
1. **`Dossiers`** (`aws_dynamodb_table.dossiers`)
   - **Partition Key:** `dossier_code` (`S`)
   - **Global Secondary Index:** `status-updated_at-index` (`hash_key = "status"`, `range_key = "updated_at"`, `projection_type = "ALL"`) — giúp Cổng Cán bộ truy vấn danh sách hồ sơ theo trạng thái bằng `Query` thay vì `Scan`.
   - Lưu thông tin chính, trạng thái hiện tại, danh sách file đính kèm và `task_token` của Step Functions.
2. **`ProcessingLogs`** (`aws_dynamodb_table.processing_logs`)
   - **Partition Key:** `dossier_code` (`S`)
   - **Sort Key:** `event_id` (`S`)
   - Lưu lịch sử các bước xử lý của từng hồ sơ.

### 3.2. Amazon S3 — Bucket đính kèm private (`var.attachments_bucket_name`)
> Bucket gốc được tạo sẵn bên ngoài Terraform (`aws s3 mb`) để tránh lỗi SCP `GetBucketObjectLockConfiguration` trên AWS Learner Lab; Terraform quản lý toàn bộ cấu hình bảo mật và truy cập đi kèm:
- **Versioning** (`aws_s3_bucket_versioning.dossiers`): `Enabled`.
- **Encryption** (`aws_s3_bucket_server_side_encryption_configuration.dossiers`): `AES256` kèm `bucket_key_enabled = true`.
- **Public Access Block** (`aws_s3_bucket_public_access_block.dossiers`): Chặn toàn bộ truy cập công khai (`true` cả 4 thuộc tính).
- **CORS** (`aws_s3_bucket_cors_configuration.dossiers`): Cho phép `PUT`, `GET`, `HEAD` từ `local.allowed_origin`, `allowed_headers = ["*"]`, `expose_headers = ["ETag"]`, `max_age_seconds = 3000`.

### 3.3. Amazon S3 — Bucket Static Website Hosting (`var.web_portal_bucket_name`)
> Gộp chung vào cùng 1 tài khoản AWS (bucket gốc cũng tạo sẵn bằng `aws s3 mb` trước khi `terraform apply`):
- **Website Configuration** (`aws_s3_bucket_website_configuration.web_portal`): `index_document = "index.html"`, `error_document = "index.html"`.
- **Public Access Block** (`aws_s3_bucket_public_access_block.web_portal`): Tắt chặn public policy (`false`) để cho phép trình duyệt truy cập trang web tĩnh.
- **Bucket Policy** (`aws_s3_bucket_policy.web_portal`): Cấp quyền đọc công khai `s3:GetObject` cho `arn:aws:s3:::${var.web_portal_bucket_name}/*` (`depends_on` Public Access Block).

---

## 4. Xử lý & Điều phối (`compute.tf`)

### 4.1. Amazon SNS
- **`DossierNotifications`** (`aws_sns_topic.dossier_notifications`): Topic gửi email thông báo trạng thái hồ sơ cho công dân.

### 4.2. Đóng gói & AWS Lambda (5 functions — `python3.12`, `128 MB`, timeout `15s`)
Terraform tự động nén từng file `lambda/<tên>/lambda_function.py` vào `iac/.build/*.zip` thông qua `data "archive_file"`:

| Terraform Resource | Function Name | Biến môi trường chính | Vai trò |
|---|---|---|---|
| `upload_url` | `osp-upload-url` | `BUCKET_NAME`, `ALLOWED_ORIGIN` | Tạo S3 Presigned URL (`PUT`) để browser upload PDF trực tiếp. |
| `submit` | `osp-submit` | `DOSSIERS_TABLE`, `LOGS_TABLE`, `BUCKET_NAME`, `STATE_MACHINE_ARN`, `ALLOWED_ORIGIN` | Lưu hồ sơ mới vào DynamoDB và kích hoạt Step Functions. |
| `track` | `osp-track` | `DOSSIERS_TABLE`, `LOGS_TABLE`, `ALLOWED_ORIGIN` | Tra cứu thông tin hồ sơ và lịch sử xử lý. |
| `update_status` | `osp-update-status` | `DOSSIERS_TABLE`, `LOGS_TABLE`, `SNS_TOPIC_ARN` | Cập nhật trạng thái, ghi log và publish SNS (chạy trong Step Functions). |
| `review_decision` | `osp-review-decision` | `DOSSIERS_TABLE`, `ATTACHMENTS_BUCKET`, `ALLOWED_ORIGIN`, `OFFICER_API_KEY` | Xác thực header `X-Officer-Key` (`401` nếu thiếu/sai); xử lý `GET /officer/dossiers` (truy vấn GSI, lọc `task_token`), `GET /dossiers/{dossier_code}/attachment` (ký Presigned GET URL 300s xem PDF riêng tư) và `POST .../review` (gọi `SendTaskSuccess`, xóa `task_token`). |

### 4.3. AWS Step Functions
- **`osp-dossier-workflow`** (`aws_sfn_state_machine.dossier_workflow`, `type = "STANDARD"`):
  - Đọc định nghĩa từ `statemachine/dossier_workflow.asl.json` qua `templatefile` (truyền `UpdateStatusFunctionArn`).
  - Ghi log mức `ERROR` (kèm execution data) vào CloudWatch Log Group `/aws/vendedlogs/states/osp-dossier-workflow`.

---

## 5. API Gateway (`api_gateway.tf`)

- **HTTP API v2:** `OnlinePublicServicesAPI` (`aws_apigatewayv2_api.osp_api`)
  - **CORS:** Cho phép `local.allowed_origin`, methods `GET`, `POST`, `OPTIONS`, headers `Content-Type` và `X-Officer-Key`, `max_age = 3000`.
- **Stage:** `$default` (`auto_deploy = true`).
- **6 Routes (`AWS_PROXY`, `payload_format_version = "2.0"`, `timeout_milliseconds = 30000`):**

| Route Key | Lambda đích | `aws_lambda_permission` (`source_arn`) |
|---|---|---|
| `POST /upload-url` | `osp-upload-url` | `${execution_arn}/*/*/upload-url` |
| `POST /dossiers` | `osp-submit` | `${execution_arn}/*/*/dossiers` |
| `GET /dossiers/{dossier_code}` | `osp-track` | `${execution_arn}/*/*/dossiers/{dossier_code}` |
| `POST /dossiers/{dossier_code}/review` | `osp-review-decision` | `${execution_arn}/*/*/dossiers/{dossier_code}/review` |
| `GET /officer/dossiers` | `osp-review-decision` | `${execution_arn}/*/*/officer/dossiers` |
| `GET /dossiers/{dossier_code}/attachment` | `osp-review-decision` | `${execution_arn}/*/*/dossiers/{dossier_code}/attachment` |

---

## 6. Giám sát & Cảnh báo (`monitoring.tf`)

### 6.1. CloudWatch Log Groups (6 groups, retention `var.log_retention_days` = 14 ngày)
- `/aws/lambda/osp-upload-url`
- `/aws/lambda/osp-submit`
- `/aws/lambda/osp-track`
- `/aws/lambda/osp-update-status`
- `/aws/lambda/osp-review-decision`
- `/aws/vendedlogs/states/osp-dossier-workflow`

### 6.2. CloudWatch Dashboard (`osp-portal-dashboard`)
Gồm 4 hàng widget theo dõi toàn hệ thống:
1. **Hàng 1:** Lambda Invocations & Lambda Errors (cả 5 functions).
2. **Hàng 2:** Lambda Execution Duration (`Average` & `Maximum` ms).
3. **Hàng 3:** Step Functions Executions (`Started`, `Succeeded`, `Failed`) & Execution Time.
4. **Hàng 4:** HTTP API Gateway Requests (`Count`, `4xx`, `5xx`) & Latency (`Average`, `Maximum`, `IntegrationLatency`).

### 6.3. CloudWatch Metric Alarms (3 alarms, `period = 300s`, `treat_missing_data = "notBreaching"`)
1. **`OspLambdaErrorsAlarm`**: Tổng `Errors` của cả 5 Lambda `>= 1` trong 5 phút.
2. **`OspStepFunctionsFailedAlarm`**: `ExecutionsFailed` của `osp-dossier-workflow` `>= 1` trong 5 phút.
3. **`OspApiGateway5xxAlarm`**: Lỗi `5xx` của `OnlinePublicServicesAPI` `>= 1` trong 5 phút.

---

## 7. Giá trị đầu ra (`outputs.tf`)

| Output | Ý nghĩa |
|---|---|
| `api_base_url` | URL gốc của API Gateway (dán vào `API_BASE_URL` trong `web/app.js`). |
| `web_portal_url` | URL S3 Static Website của frontend. |
| `attachments_bucket_name` | Tên S3 bucket private chứa file PDF đính kèm. |
| `state_machine_arn` | ARN của Step Functions `osp-dossier-workflow`. |
| `notifications_topic_arn` | ARN của SNS Topic `DossierNotifications`. |
| `dashboard_name` | Tên CloudWatch Dashboard (`osp-portal-dashboard`). |

