import hmac
import json
import os
import re
import boto3

DOSSIERS_TABLE_NAME = os.environ.get("DOSSIERS_TABLE", "Dossiers")
ATTACHMENTS_BUCKET_NAME = os.environ.get("ATTACHMENTS_BUCKET", "")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
STATUS_INDEX_NAME = "status-updated_at-index"
PRESIGNED_GET_EXPIRY_SECONDS = 300

VALID_STATUSES = {"SUBMITTED", "RECEIVED", "UNDER_REVIEW", "APPROVED", "REJECTED"}
MAX_ACTOR_LENGTH = 200
MAX_NOTE_LENGTH = 1000

dynamodb = boto3.resource("dynamodb")
dossiers_table = dynamodb.Table(DOSSIERS_TABLE_NAME)
sfn_client = boto3.client("stepfunctions")
s3_client = boto3.client("s3")


def build_response(status_code, body):
    # Trả về chuẩn HTTP JSON cho API Gateway kèm CORS đọc từ biến môi trường ALLOWED_ORIGIN
    origin = os.environ.get("ALLOWED_ORIGIN", ALLOWED_ORIGIN)
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Headers": "Content-Type,X-Officer-Key",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
        },
        "body": json.dumps(body, default=str),
    }


def extract_officer_key(event):
    # Đọc header X-Officer-Key không phân biệt chữ hoa/thường (HTTP API Gateway thường chuyển về chữ thường)
    headers = event.get("headers") or {}
    if isinstance(headers, dict):
        for key, value in headers.items():
            if str(key).lower() == "x-officer-key":
                return str(value or "").strip()
    return ""


def strip_internal_fields(item):
    # Loại bỏ task_token nội bộ trước khi trả dữ liệu hồ sơ ra giao diện cán bộ
    if not isinstance(item, dict):
        return {}
    return {k: v for k, v in item.items() if k != "task_token"}


def handle_list_dossiers(event):
    # GET /officer/dossiers?status=UNDER_REVIEW — truy vấn theo GSI status-updated_at-index (không dùng Scan)
    query_params = event.get("queryStringParameters") or {}
    status_filter = str(query_params.get("status") or "UNDER_REVIEW").strip().upper()
    if status_filter not in VALID_STATUSES:
        return build_response(
            400,
            {"error": f"status must be one of: {', '.join(sorted(VALID_STATUSES))}"},
        )

    try:
        items = []
        query_kwargs = {
            "IndexName": STATUS_INDEX_NAME,
            "KeyConditionExpression": "#st = :st",
            "ExpressionAttributeNames": {"#st": "status"},
            "ExpressionAttributeValues": {":st": status_filter},
            "ScanIndexForward": False,
        }
        while True:
            resp = dossiers_table.query(**query_kwargs)
            for item in resp.get("Items") or []:
                items.append(strip_internal_fields(item))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            query_kwargs["ExclusiveStartKey"] = last_key

        return build_response(
            200,
            {
                "status": status_filter,
                "count": len(items),
                "dossiers": items,
            },
        )
    except Exception as exc:
        print(f"[ERROR] Failed to list dossiers with status={status_filter}: {exc}")
        return build_response(500, {"error": "Failed to list dossiers"})


def handle_get_attachment(event):
    # GET /dossiers/{dossier_code}/attachment — cấp Presigned GET URL ngắn hạn (300s) cho cán bộ xem PDF
    path_params = event.get("pathParameters") or {}
    dossier_code = str(path_params.get("dossier_code") or event.get("dossier_code") or "").strip()
    if not dossier_code:
        return build_response(400, {"error": "Missing required field: dossier_code"})

    bucket_name = os.environ.get("ATTACHMENTS_BUCKET", ATTACHMENTS_BUCKET_NAME).strip()
    if not bucket_name:
        return build_response(500, {"error": "Attachments bucket is not configured"})

    try:
        resp = dossiers_table.get_item(Key={"dossier_code": dossier_code})
        item = resp.get("Item")
        if not item:
            return build_response(404, {"error": f"Dossier {dossier_code} not found"})

        attachments = item.get("attachments") or []
        if not isinstance(attachments, list) or not attachments:
            return build_response(404, {"error": f"Dossier {dossier_code} has no PDF attachment"})

        first_att = attachments[0] if isinstance(attachments[0], dict) else {}
        s3_key = str(first_att.get("s3_key") or "").strip()
        file_name = str(first_att.get("file_name") or "dossier.pdf").strip()
        if not s3_key or not s3_key.startswith("uploads/") or ".." in s3_key:
            return build_response(404, {"error": "Valid attachment key not found for this dossier"})

        safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", file_name) or "dossier.pdf"
        download_url = s3_client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": bucket_name,
                "Key": s3_key,
                "ResponseContentType": "application/pdf",
                "ResponseContentDisposition": f'inline; filename="{safe_name}"',
            },
            ExpiresIn=PRESIGNED_GET_EXPIRY_SECONDS,
        )

        return build_response(
            200,
            {
                "dossier_code": dossier_code,
                "file_name": file_name,
                "s3_key": s3_key,
                "download_url": download_url,
                "expires_in": PRESIGNED_GET_EXPIRY_SECONDS,
            },
        )
    except Exception as exc:
        print(f"[ERROR] Failed to generate attachment URL for {dossier_code}: {exc}")
        return build_response(500, {"error": "Failed to generate attachment preview URL"})


def lambda_handler(event, context):
    # Hỗ trợ preflight CORS OPTIONS từ trình duyệt (luôn cho phép trước khi kiểm tra X-Officer-Key)
    http_method = (
        (event.get("requestContext") or {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or ""
    ).upper()
    if http_method == "OPTIONS":
        return build_response(200, {"message": "OK"})

    # Kiểm tra khóa xác thực cán bộ (X-Officer-Key) trên mọi route quản trị (GET và POST)
    expected_key = os.environ.get("OFFICER_API_KEY", "").strip()
    if expected_key:
        provided_key = extract_officer_key(event)
        if not provided_key or not hmac.compare_digest(provided_key, expected_key):
            return build_response(401, {"error": "Unauthorized: invalid or missing officer key"})

    # Điều hướng 2 route GET mới của Cổng Cán bộ (hàng đợi theo GSI & xem tệp PDF qua Presigned GET URL)
    if http_method == "GET":
        raw_path = str(
            event.get("rawPath")
            or (event.get("requestContext") or {}).get("http", {}).get("path")
            or event.get("path")
            or ""
        ).rstrip("/")
        route_key = str(event.get("routeKey") or "")
        if raw_path.endswith("/attachment") or "/attachment" in route_key:
            return handle_get_attachment(event)
        return handle_list_dossiers(event)

    # 1. POST /dossiers/{dossier_code}/review — lấy dossier_code từ API Gateway hoặc trực tiếp khi test
    path_params = event.get("pathParameters") or {}
    dossier_code = (path_params.get("dossier_code") or event.get("dossier_code") or "").strip()

    # Đọc và kiểm tra định dạng JSON của body (trả 400 nếu JSON sai cú pháp)
    raw_body = event.get("body")
    if isinstance(raw_body, str):
        try:
            body = json.loads(raw_body) if raw_body.strip() else {}
        except json.JSONDecodeError:
            return build_response(400, {"error": "Invalid JSON request body"})
    elif isinstance(raw_body, dict):
        body = raw_body
    else:
        body = event if isinstance(event, dict) else {}

    if not isinstance(body, dict):
        return build_response(400, {"error": "Request body must be a JSON object"})

    decision = str(body.get("decision") or "").strip().upper()
    raw_actor = body.get("actor")
    actor = "Reviewing Officer" if raw_actor is None else str(raw_actor).strip()
    note = str(body.get("note") or "").strip()

    if not dossier_code:
        return build_response(400, {"error": "Missing required field: dossier_code"})
    if decision not in ("APPROVED", "REJECTED"):
        return build_response(400, {"error": "decision must be APPROVED or REJECTED"})
    if not actor or len(actor) > MAX_ACTOR_LENGTH:
        return build_response(400, {"error": f"actor must be between 1 and {MAX_ACTOR_LENGTH} characters"})
    if len(note) > MAX_NOTE_LENGTH:
        return build_response(400, {"error": f"note must not exceed {MAX_NOTE_LENGTH} characters"})

    try:
        # 2. Đọc task_token từ bảng Dossiers
        resp = dossiers_table.get_item(Key={"dossier_code": dossier_code})
        item = resp.get("Item")
        if not item:
            return build_response(404, {"error": f"Dossier {dossier_code} not found"})

        task_token = item.get("task_token")
        if not task_token:
            return build_response(400, {"error": "Dossier is not waiting for review"})

        # 3. Gửi kết quả kèm task_token để đánh thức Step Functions chạy tiếp
        sfn_client.send_task_success(
            taskToken=task_token,
            output=json.dumps(
                {
                    "decision": decision,
                    "actor": actor,
                    "note": note,
                }
            ),
        )

        # 4. Xóa task_token trong bảng Dossiers để chặn duyệt trùng 2 lần
        dossiers_table.update_item(
            Key={"dossier_code": dossier_code},
            UpdateExpression="REMOVE task_token",
        )

        return build_response(
            200,
            {
                "dossier_code": dossier_code,
                "decision": decision,
                "message": f"Review decision ({decision}) submitted successfully",
            },
        )
    except Exception as exc:
        print(f"[ERROR] Failed to process review decision for {dossier_code}: {exc}")
        return build_response(500, {"error": "Failed to process review decision"})
