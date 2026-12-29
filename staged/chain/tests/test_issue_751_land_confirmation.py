"""#751: a transient local confirmation failure does not make a merged PR a failed landing."""
import fixture_config  # noqa: I001
import atexit
import importlib.machinery
import importlib.util
import os
import pathlib
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "chain"))
shared_landing = importlib.import_module("shared_landing")

tmp = pathlib.Path(tempfile.mkdtemp(prefix="issue-751-land--prc")).resolve()
atexit.register(shutil.rmtree, tmp, True)
env_os = {k: v for k, v in os.environ.items() if not k.startswith(("KIT_", "PR_CHAIN_", "GH_", "GITHUB_"))}
os.environ.clear()
os.environ.update(env_os)
os.environ.update(PR_CHAIN_CONFIG=fixture_config.path(), KIT_WORK=str(tmp / "work"), PR_CHAIN_WT_ROOT=str(tmp / "wt"))
loader = importlib.machinery.SourceFileLoader("prchain", str(ROOT / "bin/pr-chain"))
pc = importlib.util.module_from_spec(importlib.util.spec_from_loader("prchain", loader))
loader.exec_module(pc)

HEAD = "b" * 40
MERGE = "a" * 40


def proc(stdout="", stderr="", returncode=0):
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


def helper_result():
    return proc(f"#751 MERGED by reviewer merge commit {MERGE}\n")


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class LandConfirmationTests(unittest.TestCase):
    def land(self, responses, *, wait=1, github_state="OPEN"):
        calls = []
        clock = Clock()

        def sh(*args, **_kwargs):
            calls.append(args)
            self.assertTrue(responses, f"unexpected command: {args!r}")
            return responses.pop(0)

        pc.DRY = False
        pc.CFG.merge_confirm_wait_seconds = wait
        with (mock.patch.object(shared_landing, "worker_context", return_value="{}"),
              mock.patch.object(pc, "pr_info", return_value={"author": {"login": "owner"}}),
              mock.patch.object(pc, "batch_pr_reason", return_value=None),
              mock.patch.object(pc, "ledger"),
              mock.patch.object(pc, "pr_state", return_value=github_state),
              mock.patch.object(pc, "sh", side_effect=sh),
              mock.patch.object(pc.time, "monotonic", side_effect=clock.monotonic),
              mock.patch.object(pc.time, "sleep", side_effect=clock.sleep)):
            result = pc.land(751, HEAD, "reviewer")
        return result, calls

    def test_transient_fetch_failure_is_retried_until_the_merge_is_visible(self):
        result, calls = self.land([
            helper_result(),
            proc(stderr="fatal: cannot lock ref", returncode=1),
            proc(),
            proc(),
            proc(stdout=f"{HEAD}\n"),
            proc(stdout="refs/heads/feature\n"),
        ])
        self.assertEqual(result, "MERGED")
        self.assertEqual(sum("fetch" in call for call in calls), 2)

    def test_a_late_base_update_is_seen_on_the_second_look(self):
        result, calls = self.land([
            helper_result(), proc(), proc(returncode=1),
            proc(), proc(), proc(stdout=f"{HEAD}\n"), proc(stdout="refs/heads/feature\n"),
        ])
        self.assertEqual(result, "MERGED")
        self.assertEqual(sum("fetch" in call for call in calls), 2)

    def test_permanent_confirmation_failure_keeps_scrubbed_command_error(self):
        private_path = f"{pc.CHECKOUT}/.git/refs/remotes/origin/main"
        result, calls = self.land([
            helper_result(),
            proc(stderr=f"fatal: cannot lock ref {private_path} token=ghp_secret123", returncode=1),
        ], wait=0)
        self.assertTrue(result.startswith("LAND-FAILED:"), result)
        self.assertIn("cannot lock ref", result)
        self.assertIn("[redacted]", result)
        self.assertNotIn(str(pc.CHECKOUT), result)
        self.assertEqual(sum("fetch" in call for call in calls), 1)

    def test_github_merged_state_is_not_returned_as_a_failed_landing(self):
        result, _calls = self.land([
            helper_result(), proc(stderr="fatal: cannot lock ref", returncode=1),
        ], wait=0, github_state="MERGED")
        self.assertEqual(result, "MERGED")

    def test_confirmation_wait_has_a_safe_default_and_validates_overrides(self):
        default = pc.config.Cfg()
        default.load({}, env={}, near=pc.config.UNSET, fallback=pc.config.UNSET, folder=pc.config.UNSET)
        self.assertEqual(default.merge_confirm_wait_seconds, 30.0)
        for value, expected in ((0, 0.0), (2.5, 2.5)):
            cfg = pc.config.Cfg()
            cfg.load({"land": {"merge_confirm_wait_seconds": value}}, env={}, near=pc.config.UNSET,
                     fallback=pc.config.UNSET, folder=pc.config.UNSET)
            self.assertEqual(cfg.merge_confirm_wait_seconds, expected)
        for value in (-1, 301, float("inf")):
            cfg = pc.config.Cfg()
            with self.assertRaises(SystemExit):
                cfg.load({"land": {"merge_confirm_wait_seconds": value}}, env={}, near=pc.config.UNSET,
                         fallback=pc.config.UNSET, folder=pc.config.UNSET)


if __name__ == "__main__":
    raise SystemExit(unittest.main())
