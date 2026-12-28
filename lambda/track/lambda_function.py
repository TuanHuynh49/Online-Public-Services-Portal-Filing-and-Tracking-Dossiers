
import json
import os
import re
import boto3

from boto3.dynamodb.conditions import Key


# ==========================================
# 1. AWS CLIENTS AND ENVIRONMENT VARIABLES
# ==========================================

dynamodb = boto3.resource("dynamodb")

DOSSIERS_TABLE = os.environ["DOSSIERS_TABLE"]
LOGS_TABLE = os.environ["LOGS_TABLE"]

ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")

dossiers_table = dynamodb.Table(DOSSIERS_TABLE)
logs_table = dynamodb.Table(LOGS_TABLE)


# Dossier code format: HS- followed by 12 hexadecimal characters
DOSSIER_CODE_PATTERN = r"^HS-[A-Fa-f0-9]{12}$"


# ==========================================
# 2. RESPONSE
# ==========================================

def response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "OPTIONS,GET"
        },
        "body": json.dumps(
            body,
            ensure_ascii=False,
            default=str
        )
    }


# ==========================================
# 3. VALIDATE DOSSIER CODE
# ==========================================

def validate_dossier_code(dossier_code):

    if not isinstance(dossier_code, str):
        return False

    dossier_code = dossier_code.strip()

    return bool(
        re.fullmatch(DOSSIER_CODE_PATTERN, dossier_code)
    )


# ==========================================
# 4. GET DOSSIER
# ==========================================

def get_dossier(dossier_code):

    result = dossiers_table.get_item(
        Key={
            "dossier_code": dossier_code
        }
    )

    return result.get("Item")


# ==========================================
# 5. GET ALL PROCESSING LOGS
# ==========================================

def get_processing_history(dossier_code):

    logs = []

    query_params = {
        "KeyConditionExpression": Key("dossier_code").eq(
            dossier_code
        )
    }

    # Handle DynamoDB pagination
    while True:

        result = logs_table.query(**query_params)

        logs.extend(result.get("Items", []))

        last_key = result.get("LastEvaluatedKey")

        if not last_key:
            break

        query_params["ExclusiveStartKey"] = last_key

    # Sort history by timestamp (oldest first)
    logs.sort(
        key=lambda item: item.get("timestamp", "")
    )

    return logs


# ==========================================
# 6. LAMBDA HANDLER
# ==========================================

def lambda_handler(event, context):

    try:

        # Get API Gateway path parameters
        path_parameters = event.get("pathParameters") or {}

        if not isinstance(path_parameters, dict):
            return response(400, {
                "message": "Tham số đường dẫn không hợp lệ"
            })

        dossier_code = path_parameters.get("dossier_code")

        # Check required parameter
        if not dossier_code:
            return response(400, {
                "message": "Vui lòng cung cấp mã hồ sơ"
            })

        # Normalize dossier code
        dossier_code = dossier_code.strip().upper() if isinstance(
            dossier_code, str
        ) else dossier_code

        # Validate dossier code format
        if not validate_dossier_code(dossier_code):
            return response(400, {
                "message": "Mã hồ sơ không hợp lệ"
            })

        # Retrieve dossier from DynamoDB
        dossier = get_dossier(dossier_code)

        if not dossier:
            return response(404, {
                "message": "Không tìm thấy hồ sơ"
            })

        # Strip internal Step Functions task_token before returning to public callers
        safe_dossier = {
            k: v for k, v in dossier.items() if k != "task_token"
        }

        # Retrieve all processing history
        logs = get_processing_history(dossier_code)

        # Return successful response
        return response(200, {
            "message": "Tra cứu hồ sơ thành công",
            "dossier": safe_dossier,
            "processing_history": logs
        })

    except Exception as e:

        print(f"Error tracking dossier: {str(e)}")

        return response(500, {
            "message": "Không thể tra cứu hồ sơ"
        })
