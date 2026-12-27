"""#953: a resume pass that only looks holds no thread, and no second pass starts beside it."""
import fixture_config  # noqa: I001

import importlib.machinery
import importlib.util
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


class LookingPass(unittest.TestCase):
    def starts(self, minutes, *, working=False, working_after_first_auto=False, threads=3):
        """Run the real loop on a stand-in clock. No job ever ends. Returns what started, in order."""
        with tempfile.TemporaryDirectory(prefix="looking-pass-") as directory:
            root = Path(directory)
            work = root / "work"
            work.mkdir()
            (root / "board.json").write_text(json.dumps({"threads": threads}))
            with patch.dict(os.environ, {"PR_CHAIN_CONFIG": fixture_config.path(), "KIT_WORK": str(work),
                                         "PR_CHAIN_WT_ROOT": str(root / "wt"), "KIT_REPO": "org/app"}):
                loader = importlib.machinery.SourceFileLoader("loop953", str(ROOT / "bin/pr-chain-loop"))
                loop = importlib.util.module_from_spec(importlib.util.spec_from_loader("loop953", loader))
                loader.exec_module(loop)
            clock = types.SimpleNamespace(now=1_000_000.0)
            end, started, passes = clock.now + minutes * 60, [], []

            def spawn(_log, *args, **_kwargs):
                started.append(args[0])
                child = types.SimpleNamespace(poll=lambda: None, returncode=None, pid=1000 + len(started))
                if args[0] == "resume":
                    passes.append(child.pid)
                return child, 0

            def nap(seconds):
                clock.now += seconds

            loop.WORK, loop.CFG, loop.UPDATE_ROOT, loop.UPDATE_MODULE = work, root / "board.json", None, None
            loop.STOP = types.SimpleNamespace(exists=lambda: clock.now >= end)
            loop.time = types.SimpleNamespace(time=lambda: clock.now, sleep=nap, strftime=lambda *_a: "00:00:00",
                                              localtime=lambda *_a: None, monotonic=lambda: clock.now)
            def live_runs(_work):
                active = working or (working_after_first_auto and started.count("auto") > 0)
                return iter([{"kind": "pr", "number": 7, "pid": pid} for pid in passes[:1]] if active else [])

            loop.shared_activity = types.SimpleNamespace(live_runs=live_runs)
            loop.nap, loop.poll_budget, loop.start_pause, loop.backoff_until = nap, lambda: None, lambda: 0, lambda _slot: 0
            loop.chains_out = lambda: sum(kind != "batch-step" for kind in started)  # every process counts, as in `ps`
            loop.spawn_logged_current = spawn
            with patch("builtins.print"):
                loop.main()
            return started

    def test_a_pass_that_only_looks_leaves_every_thread_to_new_work(self):
        started = self.starts(10)
        self.assertEqual(started.count("auto"), 3, started)
        self.assertEqual(started.count("resume"), 1, f"no second pass beside one that only looks: {started}")

    def test_a_pass_that_works_on_a_pull_request_holds_a_thread(self):
        started = self.starts(10, working=True)
        self.assertEqual(started.count("resume"), 2, f"a second pass goes on with the rest (#388): {started}")
        self.assertEqual(started.count("auto"), 2, started)

    def test_a_pass_that_starts_work_while_filling_slots_uses_a_thread(self):
        started = self.starts(1 / 6, working_after_first_auto=True)
        self.assertEqual(started.count("auto"), 2, started)

    def test_a_pass_without_a_live_run_never_starts_a_second_pass(self):
        self.assertEqual(self.starts(29).count("resume"), 1)
        self.assertEqual(self.starts(32).count("resume"), 1, "a pass without a live run never permits a second pass")


if __name__ == "__main__":
    unittest.main()
