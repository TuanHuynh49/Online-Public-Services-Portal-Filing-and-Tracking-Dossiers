
import json
import sys
import unittest
import importlib.util

from pathlib import Path
from unittest.mock import Mock, patch


# ==========================================
# LOAD LAMBDA MODULE WITH MOCK AWS RESOURCES
# ==========================================

LAMBDA_FILE = (
    Path(__file__).resolve().parents[1]
    / "lambda"
    / "track"
    / "lambda_function.py"
)


class TestTrackLambda(unittest.TestCase):

    def setUp(self):

        self.mock_dynamodb = Mock()
        self.mock_dossiers_table = Mock()
        self.mock_logs_table = Mock()

        self.mock_dynamodb.Table.side_effect = [
            self.mock_dossiers_table,
            self.mock_logs_table
        ]

        self.env = {
            "DOSSIERS_TABLE": "Dossiers",
            "LOGS_TABLE": "ProcessingLogs",
            "ALLOWED_ORIGIN": "https://example.com"
        }

        self.patcher_env = patch.dict(
            "os.environ",
            self.env,
            clear=False
        )

        self.patcher_env.start()

        self.patcher_boto = patch(
            "boto3.resource",
            return_value=self.mock_dynamodb
        )

        self.patcher_boto.start()

        # Reload Lambda module for each test
        sys.modules.pop("track_lambda", None)

        spec = importlib.util.spec_from_file_location(
            "track_lambda",
            LAMBDA_FILE
        )

        self.track = importlib.util.module_from_spec(spec)

        sys.modules["track_lambda"] = self.track

        spec.loader.exec_module(self.track)

        self.valid_code = "HS-ABCDEF123456"

        self.valid_dossier = {
            "dossier_code": self.valid_code,
            "full_name": "Nguyen Van A",
            "phone": "0901234567",
            "email": "test@example.com",
            "status": "SUBMITTED"
        }

    def tearDown(self):

        self.patcher_boto.stop()
        self.patcher_env.stop()

        sys.modules.pop("track_lambda", None)

    # ==========================================
    # HELPER
    # ==========================================

    def create_event(self, dossier_code=None):

        return {
            "pathParameters": {
                "dossier_code": dossier_code
            }
        }

    def get_body(self, result):

        return json.loads(result["body"])

    # ==========================================
    # TC-01: VALID DOSSIER
    # ==========================================

    def test_valid_dossier(self):

        self.mock_dossiers_table.get_item.return_value = {
            "Item": self.valid_dossier
        }

        self.mock_logs_table.query.return_value = {
            "Items": [
                {
                    "action": "SUBMIT",
                    "timestamp": "2026-12-22T10:00:00+00:00"
                }
            ]
        }

        result = self.track.lambda_handler(
            self.create_event(self.valid_code),
            None
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 200)

        self.assertEqual(
            body["message"],
            "Tra cứu hồ sơ thành công"
        )

        self.assertEqual(
            body["dossier"]["dossier_code"],
            self.valid_code
        )

        self.assertEqual(
            len(body["processing_history"]),
            1
        )

        self.mock_dossiers_table.get_item.assert_called_once()

        self.mock_logs_table.query.assert_called_once()

    # ==========================================
    # TC-02: DOSSIER NOT FOUND
    # ==========================================

    def test_dossier_not_found(self):

        self.mock_dossiers_table.get_item.return_value = {}

        result = self.track.lambda_handler(
            self.create_event(self.valid_code),
            None
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 404)

        self.assertEqual(
            body["message"],
            "Không tìm thấy hồ sơ"
        )

        self.mock_logs_table.query.assert_not_called()

    # ==========================================
    # TC-03: MISSING DOSSIER CODE
    # ==========================================

    def test_missing_dossier_code(self):

        result = self.track.lambda_handler(
            {"pathParameters": {}},
            None
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 400)

        self.assertEqual(
            body["message"],
            "Vui lòng cung cấp mã hồ sơ"
        )

        self.mock_dossiers_table.get_item.assert_not_called()

    # ==========================================
    # TC-04: PATH PARAMETERS MISSING
    # ==========================================

    def test_missing_path_parameters(self):

        result = self.track.lambda_handler(
            {},
            None
        )

        self.assertEqual(result["statusCode"], 400)

        self.mock_dossiers_table.get_item.assert_not_called()

    # ==========================================
    # TC-05: INVALID DOSSIER CODE
    # ==========================================

    def test_invalid_dossier_code(self):

        invalid_codes = [
            "ABC123",
            "HS-123",
            "HS-INVALID12345",
            "HS-ABCDEF12345678",
            "HS-ABCDEF12345G"
        ]

        for code in invalid_codes:

            with self.subTest(code=code):

                result = self.track.lambda_handler(
                    self.create_event(code),
                    None
                )

                body = self.get_body(result)

                self.assertEqual(result["statusCode"], 400)

                self.assertEqual(
                    body["message"],
                    "Mã hồ sơ không hợp lệ"
                )

        self.mock_dossiers_table.get_item.assert_not_called()

    # ==========================================
    # TC-06: INVALID PATH PARAMETERS TYPE
    # ==========================================

    def test_invalid_path_parameters_type(self):

        result = self.track.lambda_handler(
            {
                "pathParameters": ["invalid"]
            },
            None
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 400)

        self.assertEqual(
            body["message"],
            "Tham số đường dẫn không hợp lệ"
        )

    # ==========================================
    # TC-07: DOSSIER CODE IS NOT STRING
    # ==========================================

    def test_dossier_code_not_string(self):

        result = self.track.lambda_handler(
            self.create_event(123456),
            None
        )

        self.assertEqual(result["statusCode"], 400)

        self.mock_dossiers_table.get_item.assert_not_called()

    # ==========================================
    # TC-08: EMPTY PROCESSING HISTORY
    # ==========================================

    def test_empty_processing_history(self):

        self.mock_dossiers_table.get_item.return_value = {
            "Item": self.valid_dossier
        }

        self.mock_logs_table.query.return_value = {
            "Items": []
        }

        result = self.track.lambda_handler(
            self.create_event(self.valid_code),
            None
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 200)

        self.assertEqual(
            body["processing_history"],
            []
        )

    # ==========================================
    # TC-09: SORT PROCESSING HISTORY
    # ==========================================

    def test_processing_history_sorted(self):

        self.mock_dossiers_table.get_item.return_value = {
            "Item": self.valid_dossier
        }

        self.mock_logs_table.query.return_value = {
            "Items": [
                {
                    "action": "APPROVED",
                    "timestamp": "2026-12-22T12:00:00+00:00"
                },
                {
                    "action": "SUBMIT",
                    "timestamp": "2026-12-22T10:00:00+00:00"
                },
                {
                    "action": "REVIEW",
                    "timestamp": "2026-12-22T11:00:00+00:00"
                }
            ]
        }

        result = self.track.lambda_handler(
            self.create_event(self.valid_code),
            None
        )

        body = self.get_body(result)

        history = body["processing_history"]

        self.assertEqual(
            [item["action"] for item in history],
            ["SUBMIT", "REVIEW", "APPROVED"]
        )

    # ==========================================
    # TC-10: DYNAMODB PAGINATION
    # ==========================================

    def test_processing_history_pagination(self):

        self.mock_dossiers_table.get_item.return_value = {
            "Item": self.valid_dossier
        }

        self.mock_logs_table.query.side_effect = [
            {
                "Items": [
                    {
                        "action": "SUBMIT",
                        "timestamp": "2026-12-22T10:00:00+00:00"
                    }
                ],
                "LastEvaluatedKey": {
                    "dossier_code": self.valid_code,
                    "event_id": "event-001"
                }
            },
            {
                "Items": [
                    {
                        "action": "REVIEW",
                        "timestamp": "2026-12-22T11:00:00+00:00"
                    }
                ]
            }
        ]

        result = self.track.lambda_handler(
            self.create_event(self.valid_code),
            None
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 200)

        self.assertEqual(
            len(body["processing_history"]),
            2
        )

        self.assertEqual(
            self.mock_logs_table.query.call_count,
            2
        )

        second_call = self.mock_logs_table.query.call_args_list[1]

        self.assertIn(
            "ExclusiveStartKey",
            second_call.kwargs
        )

    # ==========================================
    # TC-11: DYNAMODB GET_ITEM ERROR
    # ==========================================

    def test_dynamodb_get_item_error(self):

        self.mock_dossiers_table.get_item.side_effect = Exception(
            "DynamoDB connection error"
        )

        result = self.track.lambda_handler(
            self.create_event(self.valid_code),
            None
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 500)

        self.assertEqual(
            body["message"],
            "Không thể tra cứu hồ sơ"
        )

    # ==========================================
    # TC-12: DYNAMODB QUERY ERROR
    # ==========================================

    def test_dynamodb_query_error(self):

        self.mock_dossiers_table.get_item.return_value = {
            "Item": self.valid_dossier
        }

        self.mock_logs_table.query.side_effect = Exception(
            "DynamoDB query error"
        )

        result = self.track.lambda_handler(
            self.create_event(self.valid_code),
            None
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 500)

        self.assertEqual(
            body["message"],
            "Không thể tra cứu hồ sơ"
        )

    # ==========================================
    # TC-13: RESPONSE CORS HEADERS
    # ==========================================

    def test_cors_headers(self):

        result = self.track.response(
            200,
            {"message": "Test"}
        )

        self.assertEqual(
            result["headers"]["Access-Control-Allow-Origin"],
            "https://example.com"
        )

        self.assertEqual(
            result["headers"]["Access-Control-Allow-Headers"],
            "Content-Type"
        )

        self.assertEqual(
            result["headers"]["Access-Control-Allow-Methods"],
            "OPTIONS,GET"
        )

    # ==========================================
    # TC-14: RESPONSE JSON STRUCTURE
    # ==========================================

    def test_response_json_structure(self):

        result = self.track.response(
            200,
            {
                "message": "Success",
                "dossier": self.valid_dossier
            }
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 200)

        self.assertIn("message", body)

        self.assertIn("dossier", body)

    # ==========================================
    # TC-15: STRIP TASK_TOKEN WHEN UNDER_REVIEW
    # ==========================================

    def test_strip_task_token_from_under_review_dossier(self):

        dossier_with_token = dict(
            self.valid_dossier,
            status="UNDER_REVIEW",
            task_token="AAAAKgAAAAI-secret-step-functions-token"
        )

        self.mock_dossiers_table.get_item.return_value = {
            "Item": dossier_with_token
        }

        self.mock_logs_table.query.return_value = {
            "Items": [
                {
                    "action": "ASSIGN_REVIEW",
                    "timestamp": "2026-12-22T10:00:02+00:00"
                }
            ]
        }

        result = self.track.lambda_handler(
            self.create_event(self.valid_code),
            None
        )

        body = self.get_body(result)

        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(body["dossier"]["status"], "UNDER_REVIEW")
        self.assertNotIn("task_token", body["dossier"])


if __name__ == "__main__":

    unittest.main(verbosity=2)
