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
):
    os.environ["DOSSIERS_TABLE"] = "Dossiers"
    os.environ["ALLOWED_ORIGIN"] = allowed_origin
    os.environ["OFFICER_API_KEY"] = officer_api_key

    fake_boto3 = types.ModuleType("boto3")
    mock_dossiers_table = MagicMock()
    mock_dynamodb = MagicMock()
    mock_dynamodb.Table.return_value = mock_dossiers_table
    mock_sfn = MagicMock()
    fake_boto3.resource = MagicMock(return_value=mock_dynamodb)
    fake_boto3.client = MagicMock(return_value=mock_sfn)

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

    return module, mock_dossiers_table, mock_sfn


AUTH_HEADERS = {"X-Officer-Key": "test-officer-secret"}


class TestReviewDecisionLambda(unittest.TestCase):
    def test_approve_dossier_success(self):
        mod, dossiers_tbl, sfn_client = load_review_decision_module()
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
        mod, dossiers_tbl, sfn_client = load_review_decision_module()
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
        mod, dossiers_tbl, sfn_client = load_review_decision_module()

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
        mod, _, _ = load_review_decision_module()
        resp = mod.lambda_handler(
            {"requestContext": {"http": {"method": "OPTIONS"}}},
            None,
        )
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(resp["headers"]["Access-Control-Allow-Headers"], "Content-Type,X-Officer-Key")

    def test_duplicate_review_blocked_when_task_token_missing(self):
        mod, dossiers_tbl, sfn_client = load_review_decision_module()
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
        mod, dossiers_tbl, _ = load_review_decision_module()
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
        mod, _, _ = load_review_decision_module()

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


if __name__ == "__main__":
    unittest.main()

