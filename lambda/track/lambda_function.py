
import json
import os
import boto3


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
            "Access-Control-Allow-Methods": "OPTIONS,GET"
        },
        "body": json.dumps(body, ensure_ascii=False, default=str)
    }


def lambda_handler(event, context):
    try:
        path_parameters = event.get("pathParameters") or {}
        dossier_code = path_parameters.get("dossier_code")

        if not dossier_code:
            return response(400, {
                "message": "Vui lòng cung cấp mã hồ sơ"
            })
        
        result = dossiers_table.get_item(
            Key={
                "dossier_code": dossier_code
            }
        )

        dossier = result.get("Item")

        if not dossier:
            return response(404, {
                "message": "Không tìm thấy hồ sơ"
            })
        
        logs_result = logs_table.query(
            KeyConditionExpression="dossier_code = :code",
            ExpressionAttributeValues={
                ":code": dossier_code
            }
        )

        logs = logs_result.get("Items", [])

        logs.sort(
            key=lambda item: item.get("timestamp", "")
        )

        return response(200, {
            "message": "Tra cứu hồ sơ thành công",
            "dossier": dossier,
            "processing_history": logs
        })



    except Exception as e:
        print(f"Error: {str(e)}")
        return response(500, {
            "message": "Không thể tra cứu hồ sơ"
        })
