import os
import sys
import unittest
from pathlib import Path

SCRIPTS = (
    Path(__file__).resolve().parents[1]
    / "skills/observability-governance/chaos-code-risk-scan/scripts"
)
sys.path.insert(0, str(SCRIPTS))

import pr_comment  # noqa: E402


class CommentBodyTest(unittest.TestCase):
    def test_markdown_matches_rendered_comment(self):
        scan = {
            "identity": "ci-scan-chaos-operator-pr-3-202612101822",
            "status": "COMPLETED",
            "source": {
                "codeRepository": {
                    "repoURL": "https://github.com/harness/chaos-operator",
                    "commitSHA": "6a3ea6466ffd1111111111111111111111111111",
                }
            },
        }
        findings = {
            "findings": [
                {
                    "severity": "High",
                    "riskName": "HTTP calls to chaos-exporter have no client or per-call timeout",
                    "description": (
                        "Multiple serving-path goroutines call http.Get, http.Post, and "
                        "http.DefaultClient.Get against reportURL using bare http.Client{} instances."
                    ),
                    "codeLocations": [{"file": "pkg/statushub/server.go", "startLine": 68}],
                },
                {
                    "severity": "Medium",
                    "riskName": "Health endpoints mask dependency failures",
                    "description": "/healthz and /readyz always return HTTP 200.",
                    "codeLocations": [{"file": "pkg/utils/retry/retry.go", "startLine": 67}],
                },
            ]
        }
        os.environ["HARNESS_EXECUTION_URL"] = "https://saas.harness-test.com/ng/account/acc/pipelines/p/executions/e"
        os.environ["HARNESS_ORG_ID"] = "default"
        os.environ["HARNESS_PROJECT_ID"] = "demo"
        try:
            body = pr_comment.comment_body(
                scan, findings, coverage={"summary": {"actionable": 24}}, score=350
            )
        finally:
            os.environ.pop("HARNESS_EXECUTION_URL", None)
            os.environ.pop("HARNESS_ORG_ID", None)
            os.environ.pop("HARNESS_PROJECT_ID", None)

        self.assertTrue(body.startswith("# Harness CI Risk Scan\n\n---\n"))
        self.assertIn("Found **2** resilience risks in this pull request (**1** high, **1** medium)", body)
        self.assertIn("`pkg/statushub/server.go` and `pkg/utils/retry/retry.go`", body)
        self.assertIn("**RR Score:** 350.", body)
        self.assertIn("- **High** HTTP calls", body)
        self.assertNotIn("## Top risks", body)
        self.assertNotIn("## Other risks", body)
        self.assertNotIn("Health endpoints", body)
        self.assertIn("`http.Get`", body)
        self.assertIn("`http.Client{}`", body)
        self.assertIn("(lines 68).", body)
        self.assertIn(
            "[All CI Risk Scans](https://saas.harness-test.com/ng/account/acc/module/chaos/orgs/default/projects/demo/scans/ci-risk)",
            body,
        )
        self.assertIn("**Scan:** `ci-scan-chaos-operator-pr-3-202612101822` (COMPLETED)", body)
        self.assertIn(
            "**Commit:** [`6a3ea6466ffd`](https://github.com/harness/chaos-operator/commit/6a3ea6466ffd1111111111111111111111111111)",
            body,
        )

    def test_proxy_execution_url_and_five_critical_or_high_risks(self):
        findings = []
        for index in range(3):
            findings.append(
                {
                    "severity": "High",
                    "riskName": "High risk {}".format(index),
                    "description": "High detail {}.".format(index),
                }
            )
        for index in range(4):
            findings.append(
                {
                    "severity": "Critical",
                    "riskName": "Critical risk {}".format(index),
                    "description": "Critical detail {}.".format(index),
                }
            )
        findings.append(
            {
                "severity": "Low",
                "riskName": "Low risk that stays off the comment",
                "description": "Low detail.",
            }
        )
        os.environ["HARNESS_EXECUTION_URL"] = (
            "http://127.0.0.1:29986/proxy/saas-central-devspace.harness-test.com"
            "/ng/account/ae_g7zxbSDylIJBMAbibKg/module/chaos/orgs/default/projects/default_project/pipelines/p/executions/e"
        )
        os.environ["HARNESS_ORG_ID"] = "default"
        os.environ["HARNESS_PROJECT_ID"] = "default_project"
        try:
            body = pr_comment.comment_body({"source": {"codeRepository": {}}}, {"findings": findings})
        finally:
            os.environ.pop("HARNESS_EXECUTION_URL", None)
            os.environ.pop("HARNESS_ORG_ID", None)
            os.environ.pop("HARNESS_PROJECT_ID", None)

        self.assertIn(
            "[All CI Risk Scans](https://saas-central-devspace.harness-test.com/ng/account/"
            "ae_g7zxbSDylIJBMAbibKg/module/chaos/orgs/default/projects/default_project/scans/ci-risk)",
            body,
        )
        self.assertNotIn("127.0.0.1", body)
        self.assertNotIn("/proxy/", body)
        listed = [line for line in body.splitlines() if line.startswith("- **")]
        self.assertEqual(
            listed,
            [
                "- **Critical** Critical risk 0: Critical detail 0.",
                "- **Critical** Critical risk 1: Critical detail 1.",
                "- **Critical** Critical risk 2: Critical detail 2.",
                "- **Critical** Critical risk 3: Critical detail 3.",
                "- **High** High risk 0: High detail 0.",
            ],
        )
        self.assertNotIn("Low risk", body.split("**RR Score:**", 1)[-1])


if __name__ == "__main__":
    unittest.main()
