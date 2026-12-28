"""A shared workflow step must not run without a live activity marker."""
import os
import tempfile
import types
import unittest
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import fixture_config  # noqa: E402,I001,RUF100

os.environ["PR_CHAIN_CONFIG"] = fixture_config.path()

import chain_engine  # noqa: E402,RUF100
from shared_activity import Activity  # noqa: E402,RUF100


class UnpublishedActivity(unittest.TestCase):
    def test_a_step_does_not_run_when_its_live_marker_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            activity = Activity(work)
            owner = types.SimpleNamespace(kind="pr", number=7, generation="active")
            called = []
            ctx = types.SimpleNamespace(
                pc=types.SimpleNamespace(
                    LIM={"max_steps": 10}, STOPFILE=types.SimpleNamespace(exists=lambda: False),
                    cap_stop=lambda _pr: None, log=lambda *_args: None,
                ),
                pr=7, limits={}, counts=defaultdict(int), node=None, shared=types.SimpleNamespace(owner=owner),
                a=None, why="",
            )
            nodes = {"work": {"kind": "agent", "do": "activity_write_probe", "next": {"ok": "DONE"}}}
            ends = {"DONE": {}, "RECOVERY-RETRY": {}}
            with (patch.object(chain_engine.shared_steps, "before_node", return_value=True),
                  patch.object(chain_engine, "_finish", side_effect=lambda _ctx, status, _end: status),
                  patch.object(chain_engine.shared_activity, "write_json_atomic", side_effect=OSError("write failed")),
                  patch.dict(chain_engine.chain_steps.STEPS, {"activity_write_probe": lambda *_args: called.append(True) or "ok"})):
                result = chain_engine._run_nodes(ctx, None, "work", nodes, ends, activity)
            self.assertEqual(result, "RECOVERY-RETRY")
            self.assertEqual(called, [], "the workflow handler ran without a published live marker")


if __name__ == "__main__":
    raise SystemExit(unittest.main())
