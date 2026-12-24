
import json
import os
import uuid
import boto3


s3 = boto3.client("s3")

BUCKET_NAME = os.environ["BUCKET_NAME"]
ALLOWED_ORIGIN = os.environ["ALLOWED_ORIGIN"]

MAX_FILE_SIZE = 5 * 1024 * 1024  


def response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "OPTIONS,POST"
        },
        "body": json.dumps(body)
    }


def lambda_handler(event, context):
    try:
        body = json.loads(event.get("body") or "{}")

        file_name = body.get("file_name")
        content_type = body.get("content_type")
        file_size = body.get("file_size")

        # 1. Validate required fields
        if not file_name or not content_type or file_size is None:
            return response(400, {
                "error": "file_name, content_type and file_size are required"
            })

        # 2. Validate file name
        if not isinstance(file_name, str):
            return response(400, {
                "error": "Invalid file name"
            })

        if (
            ".." in file_name
            or "/" in file_name
            or "\\" in file_name
            or "\x00" in file_name
        ):
            return response(400, {
                "error": "Invalid file name"
            })

        # 3. Validate content type and extension
        if (
            not isinstance(content_type, str)
            or content_type != "application/pdf"
            or not file_name.lower().endswith(".pdf")
        ):
            return response(400, {
                "error": "Only PDF files are allowed"
            })

        # 4. Validate file size
        if (
            isinstance(file_size, bool)
            or not isinstance(file_size, int)
            or file_size < 1
            or file_size > MAX_FILE_SIZE
        ):
            return response(400, {
                "error": "File size must be between 1 byte and 5 MB"
            })

        # 5. Generate S3 object key
        s3_key = f"uploads/{uuid.uuid4()}-{file_name}"

        # 6. Generate presigned URL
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
            "s3_key": s3_key,
            "expires_in": 300
        })

    except json.JSONDecodeError:
        return response(400, {
            "error": "Invalid JSON request body"
        })

    except Exception as e:
        print(f"Error generating upload URL: {str(e)}")

        return response(500, {
            "error": "Unable to generate upload URL"
        })
