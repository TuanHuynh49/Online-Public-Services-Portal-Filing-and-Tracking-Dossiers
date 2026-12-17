import json
import os
import boto3

DOSSIERS_TABLE_NAME = os.environ.get("DOSSIERS_TABLE", "Dossiers")

dynamodb = boto3.resource("dynamodb")
dossiers_table = dynamodb.Table(DOSSIERS_TABLE_NAME)
sfn_client = boto3.client("stepfunctions")


def build_response(status_code, body):
    # Trả về đúng định dạng HTTP cho API Gateway kèm header CORS
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "POST,OPTIONS",
        },
        "body": json.dumps(body),
    }

def lambda_handler(event, context):
    # 1. Lấy dossier_code từ API Gateway (pathParameters) hoặc trực tiếp từ event khi test
    path_params = event.get("pathParameters") or {}
    dossier_code = path_params.get("dossier_code") or event.get("dossier_code")

    # Đọc body (API Gateway gửi dạng chuỗi JSON, còn test trực tiếp có thể là dict)
    raw_body = event.get("body")
    if isinstance(raw_body, str):
        body = json.loads(raw_body)
    elif isinstance(raw_body, dict):
        body = raw_body
    else:
        body = event

    decision = (body.get("decision") or "").upper()
    actor = body.get("actor", "Reviewing Officer")
    note = body.get("note", "")

    if not dossier_code:
        return build_response(400, {"error": "Missing dossier_code"})
    if decision not in ("APPROVED", "REJECTED"):
        return build_response(400, {"error": "decision must be APPROVED or REJECTED"})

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

    # 4. Xóa task_token trong bảng Dossiers để tránh duyệt trùng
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