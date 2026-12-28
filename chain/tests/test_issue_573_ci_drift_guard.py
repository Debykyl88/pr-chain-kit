"""Regression coverage for CI test targets drifting away from README.md."""
import fixture_config  # noqa: F401,I001

import io
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class CiInventoryGuardTests(unittest.TestCase):
    def test_removed_ci_target_makes_the_readme_guard_fail(self):
        archive = subprocess.run(["git", "archive", "HEAD"], cwd=ROOT, capture_output=True, check=True).stdout
        env = dict(__import__("os").environ)
        with tempfile.TemporaryDirectory(prefix="issue-573-ci-drift-") as temporary:
            fixture = Path(temporary)
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as source:
                source.extractall(fixture)

            workflow = fixture / ".github/workflows/ci.yml"
            text = workflow.read_text(encoding="utf-8")
            self.assertIn("starter-pack/tests", text)
            workflow.write_text(text.replace("starter-pack/tests", "starter-pack/no-tests", 1), encoding="utf-8")
            subprocess.run(["git", "init", "--quiet"], cwd=fixture, env=env, check=True)
            subprocess.run(["git", "add", "-A"], cwd=fixture, env=env, check=True)

            result = subprocess.run(
                [sys.executable, "-B", "chain/tests/test_issue_573_readme_claims.py",
                 "ReadmeClaims.test_readme_test_inventory_covers_ci_targets"],
                cwd=fixture, env=env, text=True, capture_output=True, check=False,
            )

        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    raise SystemExit(unittest.main())
