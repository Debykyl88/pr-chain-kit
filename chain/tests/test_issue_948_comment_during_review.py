"""#948: comments added during a re-review reach the fixer before a new gate."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import chain_steps

PR = 948
OLD_HEAD = "a" * 40
NEW_HEAD = "b" * 40
SAVED = {
    "status": "AWAIT-HUMAN",
    "gate_head": OLD_HEAD,
    "gate_at": "2026-12-01T10:00:00Z",
    "gate_kind": "ui",
    "gate_comment": 77,
    "dismissed_feedback": ["answered-before-this-review"],
}
NOTE = ("2026-12-01T10:05:00Z", "Please fix the caption alignment.")


class CommentDuringRereviewTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.state_path = Path(scratch.name) / "STATE.json"
        self.state_path.write_text(json.dumps(SAVED))
        self.seed = Path(scratch.name) / "human.md"
        self.pc = SimpleNamespace(
            state_path=Mock(return_value=self.state_path),
            human_signal=Mock(return_value=("feedback", [NOTE])),
            prepare_shared_human_seed=Mock(return_value=self.seed),
            human_gate=Mock(return_value="AWAIT-HUMAN"),
            dependency_human_gate=Mock(),
        )
        self.ctx = SimpleNamespace(
            pc=self.pc,
            pr=PR,
            head=NEW_HEAD,
            ui=True,
            dep=SimpleNamespace(needs_human=False),
            a=SimpleNamespace(vision_ok=False),
            ui_vp="new-screenshots.md",
            summary_vp=None,
            vp=None,
        )

    def test_comment_during_review_reaches_fixer_before_new_screenshots(self):
        self.assertEqual(chain_steps.human_gate(self.ctx, {}), "feedback")

        self.assertEqual(self.ctx.seed, self.seed)
        self.pc.human_signal.assert_called_once_with(PR, SAVED)
        self.pc.prepare_shared_human_seed.assert_called_once_with(
            PR, {**SAVED, "gate_head": NEW_HEAD}, [NOTE]
        )
        self.pc.human_gate.assert_not_called()

    def test_no_new_comment_posts_the_screenshots_as_before(self):
        self.pc.human_signal.return_value = (None, None)

        self.assertEqual(chain_steps.human_gate(self.ctx, {}), "ended")

        self.pc.human_gate.assert_called_once_with(PR, NEW_HEAD, "new-screenshots.md", self.ctx.a)
        self.assertEqual(self.ctx.ended, "AWAIT-HUMAN")


if __name__ == "__main__":
    raise SystemExit(unittest.main())
