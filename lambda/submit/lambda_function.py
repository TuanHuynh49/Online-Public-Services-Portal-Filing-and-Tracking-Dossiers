
import json
import os
import re
import uuid
import boto3

from datetime import datetime, timezone
from botocore.exceptions import ClientError


# ==========================================
# 1. AWS CLIENTS AND ENVIRONMENT VARIABLES
# ==========================================

dynamodb = boto3.resource("dynamodb")
s3 = boto3.client("s3")
sfn = boto3.client("stepfunctions")

DOSSIERS_TABLE = os.environ["DOSSIERS_TABLE"]
LOGS_TABLE = os.environ["LOGS_TABLE"]

BUCKET_NAME = os.environ["BUCKET_NAME"]
STATE_MACHINE_ARN = os.environ.get("STATE_MACHINE_ARN")

ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")

dossiers_table = dynamodb.Table(DOSSIERS_TABLE)
logs_table = dynamodb.Table(LOGS_TABLE)

MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_ATTACHMENTS = 5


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
            "Access-Control-Allow-Methods": "OPTIONS,POST"
        },
        "body": json.dumps(body, ensure_ascii=False)
    }


# ==========================================
# 3. VALIDATE INPUT
# ==========================================

def validate_email(email):
    pattern = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"
    return bool(re.fullmatch(pattern, email))


def validate_phone(phone):
    return bool(re.fullmatch(r"\d{9,15}", phone))


def validate_required_fields(body):

    required_fields = [
        "full_name",
        "phone",
        "email",
        "procedure_type",
        "department"
    ]

    for field in required_fields:
        value = body.get(field)

        if not isinstance(value, str) or not value.strip():
            return False, f"{field} is required"

    return True, None


# ==========================================
# 4. VALIDATE ATTACHMENTS
# ==========================================

def validate_attachments(attachments):

    if not isinstance(attachments, list):
        return False, "attachments must be a list"

    if len(attachments) > MAX_ATTACHMENTS:
        return False, "Maximum 5 attachments are allowed"

    for file in attachments:

        if not isinstance(file, dict):
            return False, "Invalid attachment information"

        file_name = file.get("file_name")
        s3_key = file.get("s3_key")

        if not isinstance(file_name, str) or not file_name.strip():
            return False, "Each attachment requires a valid file_name"

        if not isinstance(s3_key, str) or not s3_key.strip():
            return False, "Each attachment requires a valid s3_key"

        file_name = file_name.strip()
        s3_key = s3_key.strip()

        # Prevent dangerous filenames
        if (
            ".." in file_name
            or "/" in file_name
            or "\\" in file_name
            or "\x00" in file_name
        ):
            return False, "Invalid file_name"

        # Only accept PDF files
        if not file_name.lower().endswith(".pdf"):
            return False, "Only PDF attachments are allowed"

        # S3 key must be inside uploads/
        if not s3_key.startswith("uploads/"):
            return False, "Invalid S3 key path"

        # Prevent path traversal
        if (
            ".." in s3_key
            or "\\" in s3_key
            or "\x00" in s3_key
        ):
            return False, "Invalid S3 key path"

    return True, None


# ==========================================
# 5. CHECK FILE ON S3
# ==========================================

def check_s3_object(s3_key):

    try:

        result = s3.head_object(
            Bucket=BUCKET_NAME,
            Key=s3_key
        )

        file_size = result.get("ContentLength", 0)

        if file_size < 1:
            return False, "Attachment file is empty"

        if file_size > MAX_FILE_SIZE:
            return False, "Attachment exceeds the 5 MB limit"

        return True, None

    except ClientError as e:

        error_code = e.response.get(
            "Error", {}
        ).get("Code", "")

        if error_code in [
            "404",
            "NoSuchKey",
            "NotFound"
        ]:
            return False, "Attachment file does not exist on S3"

        raise


# ==========================================
# 6. LAMBDA HANDLER
# ==========================================

def lambda_handler(event, context):

    try:

        # Parse request body
        try:
            body = json.loads(event.get("body") or "{}")
        except (json.JSONDecodeError, TypeError):
            return response(400, {
                "error": "Invalid JSON request body"
            })

        if not isinstance(body, dict):
            return response(400, {
                "error": "Request body must be a JSON object"
            })

        # Get input fields
        full_name = body.get("full_name")
        phone = body.get("phone")
        email = body.get("email")
        procedure_type = body.get("procedure_type")
        department = body.get("department")
        attachments = body.get("attachments", [])

        # Validate required fields
        valid, error = validate_required_fields(body)

        if not valid:
            return response(400, {
                "error": error
            })

        # Normalize text fields
        full_name = full_name.strip()
        phone = phone.strip()
        email = email.strip()
        procedure_type = procedure_type.strip()
        department = department.strip()

        # Validate email
        if not validate_email(email):
            return response(400, {
                "error": "Invalid email format"
            })

        # Validate phone
        if not validate_phone(phone):
            return response(400, {
                "error": "Phone must contain 9 to 15 digits"
            })

        # Validate attachments
        valid, error = validate_attachments(attachments)

        if not valid:
            return response(400, {
                "error": error
            })

        # Verify actual files on S3
        for file in attachments:

            valid, error = check_s3_object(
                file["s3_key"].strip()
            )

            if not valid:
                return response(400, {
                    "error": error
                })

        # ==================================
        # 7. CREATE DOSSIER
        # ==================================

        dossier_code = "HS-" + uuid.uuid4().hex[:12].upper()

        submitted_at = datetime.now(
            timezone.utc
        ).isoformat()

        status = "SUBMITTED"

        dossier_item = {
            "dossier_code": dossier_code,
            "full_name": full_name,
            "phone": phone,
            "email": email,
            "procedure_type": procedure_type,
            "department": department,
            "attachments": attachments,
            "status": status,
            "submitted_at": submitted_at,
            "updated_at": submitted_at
        }

        # ==================================
        # 8. SAVE DOSSIER
        # ==================================

        dossiers_table.put_item(
            Item=dossier_item,
            ConditionExpression="attribute_not_exists(dossier_code)"
        )

        # ==================================
        # 9. SAVE PROCESSING LOG
        # ==================================

        event_id = (
            submitted_at
            + "#"
            + uuid.uuid4().hex[:6]
        )

        logs_table.put_item(
            Item={
                "dossier_code": dossier_code,
                "event_id": event_id,
                "action": "SUBMIT",
                "old_status": "NONE",
                "new_status": "SUBMITTED",
                "description": "Dossier submitted successfully",
                "actor": "CITIZEN",
                "timestamp": submitted_at
            }
        )

        # ==================================
        # 10. START STEP FUNCTIONS
        # ==================================

        workflow_started = False
        execution_arn = None

        if STATE_MACHINE_ARN:

            result = sfn.start_execution(
                stateMachineArn=STATE_MACHINE_ARN,
                name=dossier_code,
                input=json.dumps({
                    "dossier_code": dossier_code,
                    "email": email,
                    "status": status,
                    "submitted_at": submitted_at
                })
            )

            workflow_started = True
            execution_arn = result.get("executionArn")

        else:
            print(
                "STATE_MACHINE_ARN is not configured. "
                "Step Functions execution was skipped."
            )

        # ==================================
        # 11. SUCCESS RESPONSE
        # ==================================

        return response(200, {
            "message": "Dossier submitted successfully",
            "dossier_code": dossier_code,
            "status": status,
            "submitted_at": submitted_at,
            "workflow_started": workflow_started,
            "execution_arn": execution_arn
        })

    except Exception as e:

        print(f"Error submitting dossier: {str(e)}")

        return response(500, {
            "error": "Unable to submit dossier"
        })
