"""A fallback activity marker must not leave the prior marker live after clear."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "chain"))
import shared_activity  # noqa: E402,RUF100


class ActivityClear(unittest.TestCase):
    def test_clear_removes_primary_marker_after_switching_to_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory) / "work"
            work.mkdir()
            activity = shared_activity.Activity(work)
            owner = types.SimpleNamespace(kind="pr", number=7, generation="one")
            activity.update(owner, "build")
            original_write = shared_activity.write_json_atomic

            def fail_primary(path, record):
                if path.parent.name == "active-runs":
                    raise OSError("primary marker store became unavailable")
                return original_write(path, record)

            owner.generation = "two"
            with patch.object(shared_activity, "write_json_atomic", side_effect=fail_primary):
                activity.update(owner, "review")
            activity.clear()
            self.assertEqual(list(shared_activity.live_runs(work)), [], "cleared activity left its earlier primary marker live")


if __name__ == "__main__":
    raise SystemExit(unittest.main())
