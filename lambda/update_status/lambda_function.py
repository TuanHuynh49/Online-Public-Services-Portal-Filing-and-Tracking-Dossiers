import boto3
import os
import uuid
from datetime import datetime, timezone

DOSSIERS_TABLE_NAME = os.environ.get("DOSSIERS_TABLE", "Dossiers")
LOGS_TABLE_NAME = os.environ.get("LOGS_TABLE", "ProcessingLogs")
SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")

dynamodb = boto3.resource("dynamodb")
dossiers_table = dynamodb.Table(DOSSIERS_TABLE_NAME)
logs_table = dynamodb.Table(LOGS_TABLE_NAME)
sns_client = boto3.client("sns")


def lambda_handler(event, context):
    dossier_code = event["dossier_code"]
    new_status = event["new_status"]
    action = event.get("action", "UPDATE_STATUS")
    actor = event.get("actor", "System")
    note = event.get("note", "")
    email = event.get("email", "")
    task_token = event.get("task_token")

    now = datetime.now(timezone.utc).isoformat()

    # 1. Cập nhật bảng Dossiers
    update_expr = "SET #st = :s, updated_at = :u"
    expr_values = {":s": new_status, ":u": now}

    if task_token:
        update_expr += ", task_token = :t"
        expr_values[":t"] = task_token

    resp = dossiers_table.update_item(
        Key={"dossier_code": dossier_code},
        UpdateExpression=update_expr,
        ExpressionAttributeNames={"#st": "status"},
        ExpressionAttributeValues=expr_values,
        ReturnValues="ALL_OLD",
    )
    old_status = resp.get("Attributes", {}).get("status", "NONE")

    # 2. Ghi lịch sử vào bảng ProcessingLogs
    event_id = f"{now}#{uuid.uuid4().hex[:6]}"
    logs_table.put_item(
        Item={
            "dossier_code": dossier_code,
            "event_id": event_id,
            "action": action,
            "actor": actor,
            "old_status": old_status,
            "new_status": new_status,
            "timestamp": now,
            "note": note,
        }
    )

    # 3. Gửi thông báo qua SNS (nếu đã cấu hình topic và có email)
    if SNS_TOPIC_ARN and email:
        sns_client.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject=f"[Public Services Portal] Dossier {dossier_code} - {new_status}",
            Message=(
                f"Hello,\n\n"
                f"Your dossier ({dossier_code}) has been updated.\n"
                f"- Previous status: {old_status}\n"
                f"- Current status: {new_status}\n"
                f"- Processed by: {actor}\n"
                f"- Note: {note}\n"
                f"- Timestamp: {now}\n"
            ),
            MessageAttributes={
                "email": {
                    "DataType": "String",
                    "StringValue": email,
                }
            },
        )

    # 4. Trả kết quả về cho Step Functions
    return {
        "dossier_code": dossier_code,
        "old_status": old_status,
        "new_status": new_status,
        "event_id": event_id,
    }