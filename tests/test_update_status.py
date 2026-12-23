import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "lambda" / "update_status" / "lambda_function.py"


def load_update_status_module(sns_topic_arn="arn:aws:sns:us-east-1:123456789012:DossierNotifications"):
    os.environ["DOSSIERS_TABLE"] = "Dossiers"
    os.environ["LOGS_TABLE"] = "ProcessingLogs"
    os.environ["SNS_TOPIC_ARN"] = sns_topic_arn

    fake_boto3 = types.ModuleType("boto3")
    mock_dossiers_table = MagicMock()
    mock_logs_table = MagicMock()
    mock_dynamodb = MagicMock()
    mock_dynamodb.Table.side_effect = lambda name: (
        mock_dossiers_table if name == "Dossiers" else mock_logs_table
    )
    mock_sns = MagicMock()
    fake_boto3.resource = MagicMock(return_value=mock_dynamodb)
    fake_boto3.client = MagicMock(return_value=mock_sns)

    old_boto3 = sys.modules.get("boto3")
    sys.modules["boto3"] = fake_boto3
    try:
        spec = importlib.util.spec_from_file_location("osp_update_status_test", MODULE_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        if old_boto3 is None:
            sys.modules.pop("boto3", None)
        else:
            sys.modules["boto3"] = old_boto3

    return module, mock_dossiers_table, mock_logs_table, mock_sns


class TestUpdateStatusLambda(unittest.TestCase):
    def test_update_status_with_task_token_and_sns(self):
        mod, dossiers_tbl, logs_tbl, sns_client = load_update_status_module()
        dossiers_tbl.update_item.return_value = {"Attributes": {"status": "RECEIVED"}}

        result = mod.lambda_handler(
            {
                "dossier_code": "HS-20261223-ABC123",
                "new_status": "UNDER_REVIEW",
                "action": "ASSIGN_REVIEW",
                "actor": "Reviewing Department",
                "note": "Dossier is under review by an officer",
                "email": "CITIZEN@EXAMPLE.COM",
                "task_token": "tok-xyz-123",
            },
            None,
        )

        self.assertEqual(result["dossier_code"], "HS-20261223-ABC123")
        self.assertEqual(result["old_status"], "RECEIVED")
        self.assertEqual(result["new_status"], "UNDER_REVIEW")

        # Kiểm tra task_token được lưu vào Dossiers
        update_kwargs = dossiers_tbl.update_item.call_args.kwargs
        self.assertIn("task_token = :t", update_kwargs["UpdateExpression"])
        self.assertEqual(update_kwargs["ExpressionAttributeValues"][":t"], "tok-xyz-123")

        # Kiểm tra ghi đủ 8 cột trong ProcessingLogs
        log_item = logs_tbl.put_item.call_args.kwargs["Item"]
        for key in ("dossier_code", "event_id", "action", "actor", "old_status", "new_status", "timestamp", "note"):
            self.assertIn(key, log_item)
        self.assertEqual(log_item["old_status"], "RECEIVED")
        self.assertEqual(log_item["new_status"], "UNDER_REVIEW")

        # Kiểm tra SNS publish với email đã chuẩn hóa chữ thường
        sns_client.publish.assert_called_once()
        sns_kwargs = sns_client.publish.call_args.kwargs
        self.assertEqual(sns_kwargs["MessageAttributes"]["email"]["StringValue"], "citizen@example.com")
        self.assertIn("HS-20261223-ABC123", sns_kwargs["Subject"])

    def test_sns_failure_does_not_break_workflow(self):
        mod, dossiers_tbl, logs_tbl, sns_client = load_update_status_module()
        dossiers_tbl.update_item.return_value = {"Attributes": {"status": "SUBMITTED"}}
        sns_client.publish.side_effect = RuntimeError("SNS service unavailable")

        result = mod.lambda_handler(
            {
                "dossier_code": "HS-20261223-0002",
                "new_status": "RECEIVED",
                "action": "INTAKE",
                "actor": "System",
                "note": "Queued for review",
                "email": "citizen@example.com",
            },
            None,
        )

        self.assertEqual(result["new_status"], "RECEIVED")
        dossiers_tbl.update_item.assert_called_once()
        logs_tbl.put_item.assert_called_once()

    def test_missing_or_invalid_status_raises_value_error(self):
        mod, _, _, _ = load_update_status_module()
        with self.assertRaises(ValueError):
            mod.lambda_handler({"new_status": "RECEIVED"}, None)
        with self.assertRaises(ValueError):
            mod.lambda_handler({"dossier_code": "HS-1", "new_status": "INVALID_STATE"}, None)


if __name__ == "__main__":
    unittest.main()
