"""#907: a fresh batch pass must include claims that arrive during a merge."""
import importlib.machinery
import importlib.util
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import fixture_config

ROOT = Path(__file__).resolve().parents[2]
os.environ["PR_CHAIN_CONFIG"] = fixture_config.path()
pc_loader = importlib.machinery.SourceFileLoader("prchain_907_batch_refresh", str(ROOT / "bin/pr-chain"))
pc = importlib.util.module_from_spec(importlib.util.spec_from_loader(pc_loader.name, pc_loader))
pc_loader.exec_module(pc)


class BatchRefresh(unittest.TestCase):
    def test_ready_pr_arriving_during_merge_is_in_the_next_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            pc_batch = Path(tmp) / "batch.json"
            pc_batch.write_text(json.dumps({"pr": 900, "heads": {}, "queue": [], "held": []}))
            states = {1: {"status": "BATCH-READY", "gate_head": "a" * 40}}
            planned = []
            scan_count = 0

            def scan_ready_claims(_authority, _batch, leave_queued=False):
                nonlocal scan_count
                scan_count += 1
                pc.SHARED_BATCH_VERIFIED = set(states)
                return [(number, states[number]) for number in sorted(states)]

            def finish_merge(_batch, *_args):
                states[2] = {"status": "BATCH-READY", "gate_head": "b" * 40}
                closed = {"pr": None, "queue": [], "held": []}
                pc.batch_save(closed)
                return closed, True

            args = types.SimpleNamespace()
            with (
                patch.object(pc.CFG, "land_mode", "batch"),
                patch.object(pc, "BATCH", pc_batch),
                patch.object(pc, "DRY", False),
                patch.object(pc, "_shared_batch_authority", return_value=object()),
                patch.object(pc, "_shared_batch_discover_open", return_value=None),
                patch.object(pc, "_shared_batch_open_members", side_effect=scan_ready_claims),
                patch.object(pc, "_shared_batch_activate"),
                patch.object(pc, "_shared_batch_finish_claims"),
                patch.object(pc, "batch_ready", side_effect=lambda: dict(states)),
                patch.object(pc, "batch_open_step", side_effect=finish_merge),
                patch.object(pc, "pr_info", side_effect=lambda number: {
                    "state": "OPEN", "headRefName": f"pr-{number}", "headRefOid": states[number]["gate_head"],
                    "baseRefName": pc.CFG.branch, "isDraft": False, "labels": [], "reviewDecision": "APPROVED",
                }),
                patch.object(pc, "branch_head", side_effect=lambda info: info["headRefOid"]),
                patch.object(pc, "exclusion", return_value=None),
                patch.object(pc, "batch_plan", side_effect=lambda _batch, _live, ready, *_args: planned.append(sorted(ready))),
                patch.object(pc, "with_lock", side_effect=lambda fn, **_kwargs: fn()),
            ):
                pc.batch_step(args, run_chains=False)
                self.assertEqual(planned, [], "the merge pass must defer planning until claims are checked again")

                pc.batch_step(args, run_chains=False)

            self.assertEqual(scan_count, 2)
            self.assertEqual(planned, [[1, 2]])


if __name__ == "__main__":
    raise SystemExit(unittest.main())
