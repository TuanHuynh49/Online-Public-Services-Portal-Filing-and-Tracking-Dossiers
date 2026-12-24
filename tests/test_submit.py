
import json
import os
import unittest
import importlib.util

from pathlib import Path
from unittest.mock import Mock, patch
from botocore.exceptions import ClientError


# ==========================================
# 1. MOCK AWS SERVICES BEFORE IMPORTING LAMBDA
# ==========================================

mock_dynamodb = Mock()
mock_s3 = Mock()
mock_sfn = Mock()

mock_dossiers_table = Mock()
mock_logs_table = Mock()

mock_dynamodb.Table.side_effect = [
    mock_dossiers_table,
    mock_logs_table
]


def mock_boto3_client(service_name, *args, **kwargs):
    if service_name == "s3":
        return mock_s3

    if service_name == "stepfunctions":
        return mock_sfn

    raise ValueError(f"Unexpected AWS service: {service_name}")


env = {
    "DOSSIERS_TABLE": "Dossiers",
    "LOGS_TABLE": "ProcessingLogs",
    "BUCKET_NAME": "test-bucket",
    "ALLOWED_ORIGIN": "http://localhost:3000"
}


# ==========================================
# 2. IMPORT LAMBDA MODULE
# ==========================================

lambda_path = (
    Path(__file__).resolve().parent.parent
    / "lambda"
    / "submit"
    / "lambda_function.py"
)

with patch.dict(os.environ, env):
    with patch("boto3.resource", return_value=mock_dynamodb):
        with patch("boto3.client", side_effect=mock_boto3_client):

            spec = importlib.util.spec_from_file_location(
                "submit_lambda",
                lambda_path
            )

            submit_lambda = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(submit_lambda)


# ==========================================
# 3. TEST CLASS
# ==========================================

class TestSubmitLambda(unittest.TestCase):

    def setUp(self):

        # Reset DynamoDB mocks
        mock_dossiers_table.reset_mock()
        mock_logs_table.reset_mock()

        mock_dossiers_table.put_item.side_effect = None
        mock_logs_table.put_item.side_effect = None

        # Reset S3 mock
        mock_s3.reset_mock()
        mock_s3.head_object.side_effect = None
        mock_s3.head_object.return_value = {
            "ContentLength": 1024
        }

        # Reset Step Functions mock
        mock_sfn.reset_mock()
        mock_sfn.start_execution.side_effect = None
        mock_sfn.start_execution.return_value = {
            "executionArn": "arn:aws:states:us-east-1:123456789012:execution:test"
        }

        # Disable workflow by default
        submit_lambda.STATE_MACHINE_ARN = None

    # ======================================
    # HELPER FUNCTIONS
    # ======================================

    def valid_body(self):

        return {
            "full_name": "Nguyen Van Test",
            "phone": "0912345678",
            "email": "test@example.com",
            "procedure_type": "Business Registration",
            "department": "Department of Planning",
            "attachments": []
        }

    def make_event(self, body):

        return {
            "body": json.dumps(body)
        }

    def call_lambda(self, body):

        result = submit_lambda.lambda_handler(
            self.make_event(body),
            None
        )

        return result, json.loads(result["body"])

    def make_client_error(self, error_code):

        return ClientError(
            {
                "Error": {
                    "Code": error_code,
                    "Message": "Simulated AWS error"
                }
            },
            "HeadObject"
        )

    # ======================================
    # TC-01: VALID DOSSIER
    # ======================================

    def test_valid_submission(self):

        result, body = self.call_lambda(self.valid_body())

        self.assertEqual(result["statusCode"], 200)

        self.assertEqual(
            body["message"],
            "Dossier submitted successfully"
        )

        self.assertTrue(body["dossier_code"].startswith("HS-"))
        self.assertEqual(body["status"], "SUBMITTED")
        self.assertFalse(body["workflow_started"])
        self.assertIsNone(body["execution_arn"])

        mock_dossiers_table.put_item.assert_called_once()
        mock_logs_table.put_item.assert_called_once()

        mock_sfn.start_execution.assert_not_called()

    # ======================================
    # TC-02: MISSING REQUIRED FIELD
    # ======================================

    def test_missing_required_field(self):

        body = self.valid_body()
        del body["full_name"]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "full_name is required"
        )

        mock_dossiers_table.put_item.assert_not_called()

    # ======================================
    # TC-03: EMPTY REQUIRED FIELD
    # ======================================

    def test_empty_required_field(self):

        body = self.valid_body()
        body["department"] = "   "

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "department is required"
        )

    # ======================================
    # TC-04: INVALID EMAIL
    # ======================================

    def test_invalid_email(self):

        body = self.valid_body()
        body["email"] = "invalid-email"

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "Invalid email format"
        )

        mock_dossiers_table.put_item.assert_not_called()

    # ======================================
    # TC-05: INVALID PHONE
    # ======================================

    def test_invalid_phone(self):

        body = self.valid_body()
        body["phone"] = "09ABC123"

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "Phone must contain 9 to 15 digits"
        )

    # ======================================
    # TC-06: ATTACHMENTS NOT A LIST
    # ======================================

    def test_attachments_not_list(self):

        body = self.valid_body()
        body["attachments"] = "invalid"

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "attachments must be a list"
        )

    # ======================================
    # TC-07: TOO MANY ATTACHMENTS
    # ======================================

    def test_too_many_attachments(self):

        body = self.valid_body()

        body["attachments"] = [
            {
                "file_name": f"{i}.pdf",
                "s3_key": f"uploads/{i}.pdf"
            }
            for i in range(6)
        ]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "Maximum 5 attachments are allowed"
        )

        mock_s3.head_object.assert_not_called()

    # ======================================
    # TC-08: INVALID FILENAME
    # ======================================

    def test_path_traversal_filename(self):

        body = self.valid_body()

        body["attachments"] = [
            {
                "file_name": "../evil.pdf",
                "s3_key": "uploads/evil.pdf"
            }
        ]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "Invalid file_name"
        )

        mock_s3.head_object.assert_not_called()

    # ======================================
    # TC-09: INVALID FILE EXTENSION
    # ======================================

    def test_invalid_file_extension(self):

        body = self.valid_body()

        body["attachments"] = [
            {
                "file_name": "document.png",
                "s3_key": "uploads/document.png"
            }
        ]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "Only PDF attachments are allowed"
        )

    # ======================================
    # TC-10: INVALID S3 KEY
    # ======================================

    def test_invalid_s3_key(self):

        body = self.valid_body()

        body["attachments"] = [
            {
                "file_name": "document.pdf",
                "s3_key": "private/document.pdf"
            }
        ]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "Invalid S3 key path"
        )

        mock_s3.head_object.assert_not_called()

    # ======================================
    # TC-11: S3 OBJECT NOT FOUND
    # ======================================

    def test_s3_object_not_found(self):

        mock_s3.head_object.side_effect = (
            self.make_client_error("404")
        )

        body = self.valid_body()

        body["attachments"] = [
            {
                "file_name": "missing.pdf",
                "s3_key": "uploads/missing.pdf"
            }
        ]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "Attachment file does not exist on S3"
        )

        mock_dossiers_table.put_item.assert_not_called()

    # ======================================
    # TC-12: EMPTY S3 OBJECT
    # ======================================

    def test_empty_s3_object(self):

        mock_s3.head_object.return_value = {
            "ContentLength": 0
        }

        body = self.valid_body()

        body["attachments"] = [
            {
                "file_name": "empty.pdf",
                "s3_key": "uploads/empty.pdf"
            }
        ]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "Attachment file is empty"
        )

    # ======================================
    # TC-13: FILE EXCEEDS 5 MB
    # ======================================

    def test_file_exceeds_size_limit(self):

        mock_s3.head_object.return_value = {
            "ContentLength": 5 * 1024 * 1024 + 1
        }

        body = self.valid_body()

        body["attachments"] = [
            {
                "file_name": "large.pdf",
                "s3_key": "uploads/large.pdf"
            }
        ]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            response_body["error"],
            "Attachment exceeds the 5 MB limit"
        )

    # ======================================
    # TC-14: VALID S3 ATTACHMENT
    # ======================================

    def test_valid_s3_attachment(self):

        body = self.valid_body()

        body["attachments"] = [
            {
                "file_name": "document.pdf",
                "s3_key": "uploads/document.pdf"
            }
        ]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 200)

        mock_s3.head_object.assert_called_once_with(
            Bucket="test-bucket",
            Key="uploads/document.pdf"
        )

        mock_dossiers_table.put_item.assert_called_once()

    # ======================================
    # TC-15: VERIFY DYNAMODB DOSSIER
    # ======================================

    def test_dynamodb_dossier_saved_correctly(self):

        result, body = self.call_lambda(self.valid_body())

        saved_item = (
            mock_dossiers_table.put_item.call_args.kwargs["Item"]
        )

        self.assertEqual(
            saved_item["dossier_code"],
            body["dossier_code"]
        )

        self.assertEqual(
            saved_item["full_name"],
            "Nguyen Van Test"
        )

        self.assertEqual(
            saved_item["status"],
            "SUBMITTED"
        )

        self.assertIn("submitted_at", saved_item)
        self.assertIn("updated_at", saved_item)

    # ======================================
    # TC-16: VERIFY PROCESSING LOG
    # ======================================

    def test_processing_log_saved_correctly(self):

        self.call_lambda(self.valid_body())

        saved_log = (
            mock_logs_table.put_item.call_args.kwargs["Item"]
        )

        self.assertEqual(
            saved_log["action"],
            "SUBMIT"
        )

        self.assertEqual(
            saved_log["old_status"],
            "NONE"
        )

        self.assertEqual(
            saved_log["new_status"],
            "SUBMITTED"
        )

        self.assertEqual(
            saved_log["actor"],
            "CITIZEN"
        )

    # ======================================
    # TC-17: STEP FUNCTIONS STARTED
    # ======================================

    def test_step_functions_started(self):

        submit_lambda.STATE_MACHINE_ARN = (
            "arn:aws:states:us-east-1:123456789012:stateMachine:test"
        )

        result, body = self.call_lambda(self.valid_body())

        self.assertEqual(result["statusCode"], 200)
        self.assertTrue(body["workflow_started"])

        self.assertEqual(
            body["execution_arn"],
            "arn:aws:states:us-east-1:123456789012:execution:test"
        )

        mock_sfn.start_execution.assert_called_once()

    # ======================================
    # TC-18: DYNAMODB ERROR
    # ======================================

    def test_dynamodb_error(self):

        mock_dossiers_table.put_item.side_effect = Exception(
            "Simulated DynamoDB error"
        )

        result, response_body = self.call_lambda(
            self.valid_body()
        )

        self.assertEqual(result["statusCode"], 500)
        self.assertEqual(
            response_body["error"],
            "Unable to submit dossier"
        )

    # ======================================
    # TC-19: S3 ACCESS ERROR
    # ======================================

    def test_s3_access_error(self):

        mock_s3.head_object.side_effect = (
            self.make_client_error("AccessDenied")
        )

        body = self.valid_body()

        body["attachments"] = [
            {
                "file_name": "document.pdf",
                "s3_key": "uploads/document.pdf"
            }
        ]

        result, response_body = self.call_lambda(body)

        self.assertEqual(result["statusCode"], 500)
        self.assertEqual(
            response_body["error"],
            "Unable to submit dossier"
        )

    # ======================================
    # TC-20: INVALID JSON
    # ======================================

    def test_invalid_json(self):

        result = submit_lambda.lambda_handler(
            {"body": "{invalid json"},
            None
        )

        body = json.loads(result["body"])

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            body["error"],
            "Invalid JSON request body"
        )

    # ======================================
    # TC-21: JSON IS NOT AN OBJECT
    # ======================================

    def test_json_not_object(self):

        result = submit_lambda.lambda_handler(
            {"body": json.dumps([1, 2, 3])},
            None
        )

        body = json.loads(result["body"])

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            body["error"],
            "Request body must be a JSON object"
        )

    # ======================================
    # TC-22: CORS HEADERS
    # ======================================

    def test_cors_headers(self):

        result, body = self.call_lambda(self.valid_body())

        self.assertEqual(
            result["headers"]["Access-Control-Allow-Origin"],
            "http://localhost:3000"
        )

        self.assertIn(
            "POST",
            result["headers"]["Access-Control-Allow-Methods"]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
