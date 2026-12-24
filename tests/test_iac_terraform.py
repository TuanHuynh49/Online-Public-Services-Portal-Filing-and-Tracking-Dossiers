import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
IAC_DIR = REPO_ROOT / "iac"

FORBIDDEN_RESOURCES = (
    "aws_iam_role",
    "aws_iam_user",
    "aws_iam_group",
    "aws_iam_policy",
    "aws_iam_role_policy",
    "aws_iam_role_policy_attachment",
    "aws_nat_gateway",
    "aws_vpn_connection",
)


class TestIacTerraformGovernance(unittest.TestCase):
    def setUp(self):
        self.tf_files = sorted(IAC_DIR.glob("*.tf"))
        self.assertGreater(len(self.tf_files), 0, "No .tf files found in iac/")
        self.combined_tf = "\n".join(f.read_text(encoding="utf-8") for f in self.tf_files)

    def test_no_forbidden_iam_or_networking_resources(self):
        for forbidden in FORBIDDEN_RESOURCES:
            pattern = rf'resource\s+"{forbidden}"'
            self.assertIsNone(
                re.search(pattern, self.combined_tf),
                f"Forbidden resource '{forbidden}' found in iac/ (violates AWS Learner Lab rules)",
            )

    def test_no_hardcoded_12_digit_aws_account_ids(self):
        files_to_check = list(self.tf_files) + [IAC_DIR / "terraform.tfvars.example"]
        for path in files_to_check:
            if not path.exists():
                continue
            content = path.read_text(encoding="utf-8")
            matches = re.findall(r"(?<![0-9])[0-9]{12}(?![0-9])", content)
            self.assertEqual(
                matches,
                [],
                f"Hardcoded 12-digit AWS Account ID found in {path.name}: {matches}",
            )

    def test_default_tags_and_lab_role_variable_used(self):
        providers = (IAC_DIR / "providers.tf").read_text(encoding="utf-8")
        self.assertIn("default_tags", providers)
        self.assertIn('Project = "Online-Public-Services-Portal"', providers)
        self.assertIn("Owner   = var.owner_tag", providers)

        compute = (IAC_DIR / "compute.tf").read_text(encoding="utf-8")
        self.assertGreaterEqual(compute.count("var.lab_role_arn"), 6)

    def test_cloudwatch_log_groups_dashboard_and_alarms_defined(self):
        monitoring = (IAC_DIR / "monitoring.tf").read_text(encoding="utf-8")
        expected_log_groups = (
            "/aws/lambda/osp-upload-url",
            "/aws/lambda/osp-submit",
            "/aws/lambda/osp-track",
            "/aws/lambda/osp-update-status",
            "/aws/lambda/osp-review-decision",
            "/aws/vendedlogs/states/osp-dossier-workflow",
        )
        for lg in expected_log_groups:
            self.assertIn(lg, monitoring)

        self.assertGreaterEqual(monitoring.count("retention_in_days = var.log_retention_days"), 6)
        self.assertIn('dashboard_name = "osp-portal-dashboard"', monitoring)
        for alarm in ("OspLambdaErrorsAlarm", "OspStepFunctionsFailedAlarm", "OspApiGateway5xxAlarm"):
            self.assertIn(alarm, monitoring)
        self.assertGreaterEqual(monitoring.count('treat_missing_data  = "notBreaching"'), 3)


if __name__ == "__main__":
    unittest.main()
