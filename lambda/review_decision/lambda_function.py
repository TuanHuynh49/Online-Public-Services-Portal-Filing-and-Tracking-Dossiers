import hmac
import json
import os
import boto3

DOSSIERS_TABLE_NAME = os.environ.get("DOSSIERS_TABLE", "Dossiers")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")

MAX_ACTOR_LENGTH = 200
MAX_NOTE_LENGTH = 1000

dynamodb = boto3.resource("dynamodb")
dossiers_table = dynamodb.Table(DOSSIERS_TABLE_NAME)
sfn_client = boto3.client("stepfunctions")


def build_response(status_code, body):
    # Trả về chuẩn HTTP JSON cho API Gateway kèm CORS đọc từ biến môi trường ALLOWED_ORIGIN
    origin = os.environ.get("ALLOWED_ORIGIN", ALLOWED_ORIGIN)
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Headers": "Content-Type,X-Officer-Key",
            "Access-Control-Allow-Methods": "POST,OPTIONS",
        },
        "body": json.dumps(body),
    }


def extract_officer_key(event):
    # Đọc header X-Officer-Key không phân biệt chữ hoa/thường (HTTP API Gateway thường chuyển về chữ thường)
    headers = event.get("headers") or {}
    if isinstance(headers, dict):
        for key, value in headers.items():
            if str(key).lower() == "x-officer-key":
                return str(value or "").strip()
    return ""


def lambda_handler(event, context):
    # Hỗ trợ preflight CORS OPTIONS từ trình duyệt (luôn cho phép trước khi kiểm tra X-Officer-Key)
    http_method = (
        (event.get("requestContext") or {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or ""
    ).upper()
    if http_method == "OPTIONS":
        return build_response(200, {"message": "OK"})

    # Kiểm tra khóa xác thực cán bộ (X-Officer-Key) khi biến môi trường OFFICER_API_KEY được cấu hình
    expected_key = os.environ.get("OFFICER_API_KEY", "").strip()
    if expected_key:
        provided_key = extract_officer_key(event)
        if not provided_key or not hmac.compare_digest(provided_key, expected_key):
            return build_response(401, {"error": "Unauthorized: invalid or missing officer key"})

    # 1. Lấy dossier_code từ API Gateway (pathParameters) hoặc trực tiếp từ event khi test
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
