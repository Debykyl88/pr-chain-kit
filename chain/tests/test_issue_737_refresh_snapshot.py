"""#737: an in-flight refresh must remain visible in the list response."""
import fixture_config  # noqa: I001
import importlib.machinery
import importlib.util
import os
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

with tempfile.TemporaryDirectory(prefix="board737-snapshot-") as tmp:
    work = Path(tmp) / "work"
    os.environ.update(PR_CHAIN_CONFIG=fixture_config.path(), KIT_WORK=str(work))
    loader = importlib.machinery.SourceFileLoader("board_issue_737_snapshot", str(ROOT / "bin/pr-chain-board"))
    board = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(board)
    board.WORK = work
    board.refresh_pick = lambda: None
    board.tok_maps = lambda: ({}, {})
    board.usd_maps = lambda: ({}, {})
    board.checks = lambda _checks: {"ok": 0, "fail": 0, "wait": 0}
    board.lock_info = lambda _n: None
    board.control_view = lambda _n: None

    def pull(title):
        return {
            "number": 737,
            "title": title,
            "author": {"login": "builder"},
            "headRefName": "fix/737",
            "isDraft": False,
            "state": "OPEN",
            "mergeStateStatus": "CLEAN",
            "reviewDecision": "APPROVED",
            "labels": [],
            "mergedAt": None,
            "closedAt": None,
            "updatedAt": "2026-12-29T12:00:00Z",
            "additions": 1,
            "deletions": 0,
            "changedFiles": 1,
            "statusCheckRollup": [],
            "headRefOid": "a" * 40,
        }

    board.gh_cache["list:open"] = (time.time() - 61, [pull("old pull request")])
    board.pr_rows = lambda _which: [pull("new pull request")]

    def wait_for_refresh(_number):
        deadline = time.monotonic() + 2
        while "list:open" in board.gh_busy and time.monotonic() < deadline:
            time.sleep(0.001)
        return None

    board.chain_state = wait_for_refresh
    result = board.pr_list("open")
    assert result["prs"][0]["title"] == "old pull request", result
    assert result["age"] >= 60 and result["refreshing"] is True, result

print("issue 737 refresh snapshot: PASS")
