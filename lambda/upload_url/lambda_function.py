
import json
import os
import uuid
import boto3


s3 = boto3.client("s3")

BUCKET_NAME = os.environ["BUCKET_NAME"]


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

        file_name = body.get("file_name")
        content_type = body.get("content_type")

        if not file_name or not content_type:
            return response(400, {
                "message": "file_name và content_type là bắt buộc"
            })

        if "/" in file_name or "\\" in file_name:
            return response(400, {
                "message": "Tên file không hợp lệ"
            })

        if content_type != "application/pdf" or not file_name.lower().endswith(".pdf"):
            return response(400, {
                "message": "Chỉ chấp nhận file PDF"
            })

        s3_key = f"uploads/{uuid.uuid4()}-{file_name}"

        upload_url = s3.generate_presigned_url(
            ClientMethod="put_object",
            Params={
                "Bucket": BUCKET_NAME,
                "Key": s3_key,
                "ContentType": content_type
            },
            ExpiresIn=300
        )

        return response(200, {
            "upload_url": upload_url,
            "s3_key": s3_key
        })

    except Exception as e:
        print(f"Error: {str(e)}")
        return response(500, {
            "message": "Không thể tạo đường dẫn upload"
        })
