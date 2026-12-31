import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "lambda" / "review_decision" / "lambda_function.py"


def load_review_decision_module(
    allowed_origin="http://osp-portal-web.s3-website-us-east-1.amazonaws.com",
    officer_api_key="test-officer-secret",
    attachments_bucket="osp-dossiers-test-bucket",
):
    os.environ["DOSSIERS_TABLE"] = "Dossiers"
    os.environ["ATTACHMENTS_BUCKET"] = attachments_bucket
    os.environ["ALLOWED_ORIGIN"] = allowed_origin
    os.environ["OFFICER_API_KEY"] = officer_api_key

    fake_boto3 = types.ModuleType("boto3")
    mock_dossiers_table = MagicMock()
    mock_dynamodb = MagicMock()
    mock_dynamodb.Table.return_value = mock_dossiers_table
    mock_sfn = MagicMock()
    mock_s3 = MagicMock()
    fake_boto3.resource = MagicMock(return_value=mock_dynamodb)
    fake_boto3.client = MagicMock(side_effect=lambda svc, **kw: mock_sfn if svc == "stepfunctions" else mock_s3)

    old_boto3 = sys.modules.get("boto3")
    sys.modules["boto3"] = fake_boto3
    try:
        spec = importlib.util.spec_from_file_location("osp_review_decision_test", MODULE_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        if old_boto3 is None:
            sys.modules.pop("boto3", None)
        else:
            sys.modules["boto3"] = old_boto3

    return module, mock_dossiers_table, mock_sfn, mock_s3


AUTH_HEADERS = {"X-Officer-Key": "test-officer-secret"}


class TestReviewDecisionLambda(unittest.TestCase):
    def test_approve_dossier_success(self):
        mod, dossiers_tbl, sfn_client, _ = load_review_decision_module()
        dossiers_tbl.get_item.return_value = {
            "Item": {"dossier_code": "HS-001", "status": "UNDER_REVIEW", "task_token": "tok-123"}
        }

        resp = mod.lambda_handler(
            {
                "headers": AUTH_HEADERS,
                "pathParameters": {"dossier_code": "HS-001"},
                "body": json.dumps(
                    {"decision": "APPROVED", "actor": "Officer Tran", "note": "All documents valid"}
                ),
            },
            None,
        )

        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(
            resp["headers"]["Access-Control-Allow-Origin"],
            "http://osp-portal-web.s3-website-us-east-1.amazonaws.com",
        )
        self.assertIn("X-Officer-Key", resp["headers"]["Access-Control-Allow-Headers"])
        body = json.loads(resp["body"])
        self.assertEqual(body["decision"], "APPROVED")
        sfn_client.send_task_success.assert_called_once()
        dossiers_tbl.update_item.assert_called_once_with(
            Key={"dossier_code": "HS-001"},
            UpdateExpression="REMOVE task_token",
        )

    def test_reject_dossier_success(self):
        mod, dossiers_tbl, sfn_client, _ = load_review_decision_module()
        dossiers_tbl.get_item.return_value = {
            "Item": {"dossier_code": "HS-002", "status": "UNDER_REVIEW", "task_token": "tok-456"}
        }

        resp = mod.lambda_handler(
            {
                "headers": {"x-officer-key": "test-officer-secret"},
                "pathParameters": {"dossier_code": "HS-002"},
                "body": json.dumps(
                    {"decision": "REJECTED", "actor": "Officer Le", "note": "Missing signed form"}
                ),
            },
            None,
        )

        self.assertEqual(resp["statusCode"], 200)
        sent_output = json.loads(sfn_client.send_task_success.call_args.kwargs["output"])
        self.assertEqual(sent_output["decision"], "REJECTED")
        self.assertEqual(sent_output["note"], "Missing signed form")

    def test_missing_or_invalid_officer_key_returns_401(self):
        mod, dossiers_tbl, sfn_client, _ = load_review_decision_module()

        missing_resp = mod.lambda_handler(
            {
                "pathParameters": {"dossier_code": "HS-001"},
                "body": json.dumps({"decision": "APPROVED", "actor": "Officer Tran"}),
            },
            None,
        )
        self.assertEqual(missing_resp["statusCode"], 401)
        self.assertIn("Unauthorized", json.loads(missing_resp["body"])["error"])

        wrong_resp = mod.lambda_handler(
            {
                "headers": {"X-Officer-Key": "wrong-key"},
                "pathParameters": {"dossier_code": "HS-001"},
                "body": json.dumps({"decision": "APPROVED", "actor": "Officer Tran"}),
            },
            None,
        )
        self.assertEqual(wrong_resp["statusCode"], 401)
        dossiers_tbl.get_item.assert_not_called()
        sfn_client.send_task_success.assert_not_called()

    def test_options_preflight_allows_officer_key_header(self):
        mod, _, _, _ = load_review_decision_module()
        resp = mod.lambda_handler(
            {"requestContext": {"http": {"method": "OPTIONS"}}},
            None,
        )
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(resp["headers"]["Access-Control-Allow-Headers"], "Content-Type,X-Officer-Key")
        self.assertIn("GET", resp["headers"]["Access-Control-Allow-Methods"])

    def test_duplicate_review_blocked_when_task_token_missing(self):
        mod, dossiers_tbl, sfn_client, _ = load_review_decision_module()
        dossiers_tbl.get_item.return_value = {"Item": {"dossier_code": "HS-001", "status": "APPROVED"}}

        resp = mod.lambda_handler(
            {
                "headers": AUTH_HEADERS,
                "pathParameters": {"dossier_code": "HS-001"},
                "body": json.dumps({"decision": "APPROVED", "actor": "Officer Tran"}),
            },
            None,
        )

        self.assertEqual(resp["statusCode"], 400)
        self.assertIn("not waiting for review", json.loads(resp["body"])["error"])
        sfn_client.send_task_success.assert_not_called()

    def test_missing_dossier_returns_404(self):
        mod, dossiers_tbl, _, _ = load_review_decision_module()
        dossiers_tbl.get_item.return_value = {}

        resp = mod.lambda_handler(
            {
                "headers": AUTH_HEADERS,
                "pathParameters": {"dossier_code": "HS-UNKNOWN"},
                "body": json.dumps({"decision": "APPROVED", "actor": "Officer Tran"}),
            },
            None,
        )

        self.assertEqual(resp["statusCode"], 404)
        self.assertIn("not found", json.loads(resp["body"])["error"])

    def test_invalid_json_and_invalid_inputs_return_400(self):
        mod, _, _, _ = load_review_decision_module()

        bad_json = mod.lambda_handler(
            {"headers": AUTH_HEADERS, "pathParameters": {"dossier_code": "HS-001"}, "body": "{not-valid-json"},
            None,
        )
        self.assertEqual(bad_json["statusCode"], 400)
        self.assertIn("Invalid JSON", json.loads(bad_json["body"])["error"])

        bad_decision = mod.lambda_handler(
            {
                "headers": AUTH_HEADERS,
                "pathParameters": {"dossier_code": "HS-001"},
                "body": json.dumps({"decision": "PENDING", "actor": "Officer Tran"}),
            },
            None,
        )
        self.assertEqual(bad_decision["statusCode"], 400)

        long_note = mod.lambda_handler(
            {
                "headers": AUTH_HEADERS,
                "pathParameters": {"dossier_code": "HS-001"},
                "body": json.dumps({"decision": "APPROVED", "actor": "Officer Tran", "note": "x" * 1001}),
            },
            None,
        )
        self.assertEqual(long_note["statusCode"], 400)

    def test_list_pending_dossiers_uses_gsi_and_strips_task_token(self):
        mod, dossiers_tbl, _, _ = load_review_decision_module()
        dossiers_tbl.query.return_value = {
            "Items": [
                {
                    "dossier_code": "HS-101",
                    "full_name": "Nguyen Van A",
                    "phone": "0901234567",
                    "email": "citizen@example.com",
                    "procedure_type": "Business License",
                    "department": "Department of Planning",
                    "status": "UNDER_REVIEW",
                    "updated_at": "2026-12-31T02:00:00+00:00",
                    "task_token": "secret-token-must-not-leak",
                    "attachments": [{"file_name": "license.pdf", "s3_key": "uploads/uuid-license.pdf"}],
                }
            ]
        }

        resp = mod.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET", "path": "/officer/dossiers"}},
                "headers": AUTH_HEADERS,
                "queryStringParameters": {"status": "UNDER_REVIEW"},
            },
            None,
        )

        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["status"], "UNDER_REVIEW")
        self.assertEqual(body["count"], 1)
        self.assertEqual(body["dossiers"][0]["full_name"], "Nguyen Van A")
        self.assertNotIn("task_token", body["dossiers"][0])
        q_kwargs = dossiers_tbl.query.call_args.kwargs
        self.assertEqual(q_kwargs["IndexName"], "status-updated_at-index")
        self.assertEqual(q_kwargs["ScanIndexForward"], False)

    def test_list_dossiers_requires_valid_key_and_status(self):
        mod, dossiers_tbl, _, _ = load_review_decision_module()

        unauth = mod.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET", "path": "/officer/dossiers"}},
                "headers": {},
            },
            None,
        )
        self.assertEqual(unauth["statusCode"], 401)
        dossiers_tbl.query.assert_not_called()

        bad_status = mod.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET", "path": "/officer/dossiers"}},
                "headers": AUTH_HEADERS,
                "queryStringParameters": {"status": "INVALID_STATE"},
            },
            None,
        )
        self.assertEqual(bad_status["statusCode"], 400)

    def test_get_attachment_presigned_url_success(self):
        mod, dossiers_tbl, _, s3_client = load_review_decision_module()
        dossiers_tbl.get_item.return_value = {
            "Item": {
                "dossier_code": "HS-101",
                "attachments": [{"file_name": "ho_so.pdf", "s3_key": "uploads/abc-ho_so.pdf"}],
            }
        }
        s3_client.generate_presigned_url.return_value = "https://s3.amazonaws.com/signed-pdf-url"

        resp = mod.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET", "path": "/dossiers/HS-101/attachment"}},
                "headers": AUTH_HEADERS,
                "pathParameters": {"dossier_code": "HS-101"},
            },
            None,
        )

        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["download_url"], "https://s3.amazonaws.com/signed-pdf-url")
        self.assertEqual(body["expires_in"], 300)
        self.assertEqual(body["file_name"], "ho_so.pdf")
        s3_client.generate_presigned_url.assert_called_once()
        call_args = s3_client.generate_presigned_url.call_args
        self.assertEqual(call_args.args[0], "get_object")
        self.assertEqual(call_args.kwargs["Params"]["Bucket"], "osp-dossiers-test-bucket")
        self.assertEqual(call_args.kwargs["Params"]["Key"], "uploads/abc-ho_so.pdf")

    def test_get_attachment_blocks_unauthenticated_and_missing(self):
        mod, dossiers_tbl, _, s3_client = load_review_decision_module()

        unauth = mod.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET", "path": "/dossiers/HS-101/attachment"}},
                "headers": {"X-Officer-Key": "wrong"},
                "pathParameters": {"dossier_code": "HS-101"},
            },
            None,
        )
        self.assertEqual(unauth["statusCode"], 401)
        s3_client.generate_presigned_url.assert_not_called()

        dossiers_tbl.get_item.return_value = {"Item": {"dossier_code": "HS-102", "attachments": []}}
        no_file = mod.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET", "path": "/dossiers/HS-102/attachment"}},
                "headers": AUTH_HEADERS,
                "pathParameters": {"dossier_code": "HS-102"},
            },
            None,
        )
        self.assertEqual(no_file["statusCode"], 404)
        s3_client.generate_presigned_url.assert_not_called()


if __name__ == "__main__":
    unittest.main()
