
import json
import os
import uuid
import boto3
from datetime import datetime, timezone

dynamodb = boto3.resource("dynamodb")


DOSSIERS_TABLE = os.environ["DOSSIERS_TABLE"]
LOGS_TABLE = os.environ["LOGS_TABLE"]


dossiers_table = dynamodb.Table(DOSSIERS_TABLE)
logs_table = dynamodb.Table(LOGS_TABLE)


def response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "OPTIONS,POST"
        },
        "body": json.dumps(body, ensure_ascii=False)
    }


def lambda_handler(event, context):
    try:
        body = json.loads(event.get("body") or "{}")


        full_name = body.get("full_name")
        phone = body.get("phone")
        email = body.get("email")
        procedure_type = body.get("procedure_type")
        department = body.get("department")
        attachments = body.get("attachments", [])

        if not all([
            full_name,
            phone,
            email,
            procedure_type,
            department
        ]):
            return response(400, {
                "message": "Vui lòng nhập đầy đủ thông tin hồ sơ"
            })

        if not isinstance(attachments, list):
            return response(400, {
                "message": "attachments phải là một danh sách"
            })

        for file in attachments:
            if not isinstance(file, dict):
                return response(400, {
                    "message": "Thông tin file không hợp lệ"
                })

            if not file.get("file_name") or not file.get("s3_key"):
                return response(400, {
                    "message": "Mỗi file cần có file_name và s3_key"
                })

        dossier_code = "HS-" + uuid.uuid4().hex[:12].upper()
        created_at = datetime.now(timezone.utc).isoformat()

        dossiers_table.put_item(
            Item={
                "dossier_code": dossier_code,
                "full_name": full_name,
                "phone": phone,
                "email": email,
                "procedure_type": procedure_type,
                "department": department,
                "attachments": attachments,
                "status": "Đã tiếp nhận",
                "created_at": created_at
            }
        )

        logs_table.put_item(
            Item={
                "dossier_code": dossier_code,
                "event_id": str(uuid.uuid4()),
                "status": "Đã tiếp nhận",
                "description": "Hồ sơ đã được tiếp nhận thành công",
                "timestamp": created_at
            }
        )

        return response(200, {
            "message": "Nộp hồ sơ thành công",
            "dossier_code": dossier_code,
            "status": "Đã tiếp nhận",
            "created_at": created_at
        })

    except Exception as e:
        print(f"Error: {str(e)}")
        return response(500, {
            "message": "Không thể nộp hồ sơ"
        })
