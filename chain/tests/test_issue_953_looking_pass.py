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
    def starts(self, minutes, *, working=False, working_after_first_auto=False, external_idle_pass=False, threads=3,
               activity_write_failure=False, activity_unavailable=False, external_live_pass=False,
               external_scan_unavailable=False, external_activity_contract=True):
        """Run the real loop on a stand-in clock. No job ever ends. Returns what started, in order."""
        with tempfile.TemporaryDirectory(prefix="looking-pass-") as directory:
            root = Path(directory)
            work = root / "work"
            work.mkdir()
            if activity_write_failure:
                (work / "active-runs").write_text("blocks directory creation")
            (root / "board.json").write_text(json.dumps({"threads": threads}))
            with patch.dict(os.environ, {"PR_CHAIN_CONFIG": fixture_config.path(), "KIT_WORK": str(work),
                                         "PR_CHAIN_WT_ROOT": str(root / "wt"), "KIT_REPO": "org/app"}):
                loader = importlib.machinery.SourceFileLoader("loop953", str(ROOT / "bin/pr-chain-loop"))
                loop = importlib.util.module_from_spec(importlib.util.spec_from_loader("loop953", loader))
                loader.exec_module(loop)
            clock = types.SimpleNamespace(now=1_000_000.0)
            end, started, passes = clock.now + minutes * 60, [], []
            spawn_times = []

            def spawn(_log, *args, **_kwargs):
                started.append(args[0])
                spawn_times.append((args[0], clock.now))
                pid = os.getpid() if activity_write_failure and args[0] == "resume" else 1000 + len(started)
                child = types.SimpleNamespace(poll=lambda: None, returncode=None, pid=pid)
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
                active = external_live_pass or working or (working_after_first_auto and started.count("auto") > 0)
                live_pids = ([900] if external_live_pass else []) + passes[:1]
                return iter([{"kind": "pr", "number": 7, "pid": pid} for pid in live_pids] if active else [])

            activity = loop.shared_activity
            if activity_write_failure:
                with patch.object(activity, "write_json_atomic", side_effect=OSError("read-only work directory")):
                    activity.Activity(work).update(
                        types.SimpleNamespace(kind="pr", number=7, generation="test"), "build"
                    )
            loop.shared_activity = types.SimpleNamespace(
                Activity=activity.Activity,
                live_runs=live_runs,
                activity_store_available=lambda _work: not activity_unavailable,
            )
            loop.nap, loop.poll_budget, loop.start_pause, loop.backoff_until = nap, lambda: None, lambda: 0, lambda _slot: 0
            loop.chains_out = lambda: int(external_idle_pass or external_live_pass or external_scan_unavailable) + sum(
                kind != "batch-step" for kind in started
            )
            loop.spawn_logged_current = spawn
            contract = " --activity-contract=1" if external_activity_contract else ""
            process_list = types.SimpleNamespace(
                stdout=(f"900 /usr/bin/python -B /kit/bin/pr-chain resume{contract} --repo org/app\n"
                        if external_idle_pass or external_live_pass else "")
            )
            scan_patch = (patch.object(loop.subprocess, "run", side_effect=OSError("process list unavailable"))
                          if external_scan_unavailable else patch.object(loop.subprocess, "run", return_value=process_list))
            with scan_patch, patch("builtins.print"):
                loop.main()
            self.spawn_times = spawn_times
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

    def test_an_idle_pass_left_by_a_loop_restart_does_not_hold_a_thread(self):
        started = self.starts(10, external_idle_pass=True)
        self.assertEqual(started.count("auto"), 3, started)
        self.assertEqual(started.count("resume"), 0, started)

    def test_an_unverified_external_pass_keeps_capacity_when_its_marker_store_breaks(self):
        started = self.starts(1, external_idle_pass=True, external_activity_contract=False, activity_write_failure=True)
        self.assertEqual(started.count("auto"), 2, f"an unverified external pass keeps its thread: {started}")
        self.assertEqual(started.count("resume"), 0, f"an unverified external pass blocks another pass: {started}")

    def test_a_live_pass_left_by_a_previous_loop_counts_towards_the_two_pass_limit(self):
        started = self.starts(4, external_live_pass=True)
        self.assertEqual(started.count("resume"), 1, f"one external pass plus one local pass is the limit: {started}")

    def test_a_recent_external_pass_observes_the_180_second_start_interval(self):
        self.starts(4, external_live_pass=True)
        starts = [at for name, at in self.spawn_times if name == "resume"]
        self.assertTrue(starts, "the second pass should eventually start while the first stays live")
        self.assertGreaterEqual(starts[0] - 1_000_000.0, 180, f"second pass started too soon: {starts}")

    def test_an_unverified_external_pass_does_not_allow_another_pass(self):
        started = self.starts(0.1, external_scan_unavailable=True)
        self.assertEqual(started.count("resume"), 0, f"unknown external activity must not start a pass: {started}")

    def test_a_live_pass_still_holds_a_thread_when_its_activity_cannot_be_written(self):
        started = self.starts(1 / 6, working=True, activity_write_failure=True)
        self.assertEqual(started.count("auto"), 2, started)

    def test_an_idle_pass_leaves_all_threads_when_activity_cannot_be_probed(self):
        started = self.starts(10, activity_write_failure=True)
        self.assertEqual(started.count("auto"), 3, started)
        self.assertEqual(started.count("resume"), 1, f"no second pass without a live run: {started}")

    def test_unrecordable_live_pass_keeps_its_thread_and_does_not_allow_a_second_pass(self):
        started = self.starts(10, activity_write_failure=True, activity_unavailable=True)
        self.assertEqual(started.count("auto"), 2, f"unknown activity must hold a thread: {started}")
        self.assertEqual(started.count("resume"), 1, f"unknown activity must not permit a second pass: {started}")

    def test_a_working_pass_stays_visible_when_the_activity_directory_is_blocked(self):
        with tempfile.TemporaryDirectory(prefix="blocked-activity-") as directory:
            root = Path(directory)
            work = root / "work"
            work.mkdir()
            (work / "active-runs").write_text("blocks directory creation")
            with patch.dict(os.environ, {"PR_CHAIN_CONFIG": fixture_config.path(), "KIT_WORK": str(work),
                                         "PR_CHAIN_WT_ROOT": str(root / "wt"), "KIT_REPO": "org/app"}):
                loader = importlib.machinery.SourceFileLoader("loop953_blocked", str(ROOT / "bin/pr-chain-loop"))
                loop = importlib.util.module_from_spec(importlib.util.spec_from_loader("loop953_blocked", loader))
                loader.exec_module(loop)
            loop.WORK = work
            activity = loop.shared_activity.Activity(work)
            activity.update(types.SimpleNamespace(kind="pr", number=7, generation="working"), "build")
            child = types.SimpleNamespace(pid=os.getpid())
            looking, working = loop.resume_activity({"resume": (child, None, 0)})
            self.assertNotIn(child.pid, looking, f"a working pass was counted as looking: {looking}")
            self.assertIn(child.pid, working, f"a working pass must keep its thread: {working}")
            activity.clear()

    def test_a_live_pass_with_an_unreadable_activity_directory_keeps_its_thread(self):
        with tempfile.TemporaryDirectory(prefix="unreadable-activity-") as directory:
            root = Path(directory)
            work = root / "work"
            work.mkdir()
            with patch.dict(os.environ, {"PR_CHAIN_CONFIG": fixture_config.path(), "KIT_WORK": str(work),
                                         "PR_CHAIN_WT_ROOT": str(root / "wt"), "KIT_REPO": "org/app"}):
                loader = importlib.machinery.SourceFileLoader("loop953_unreadable", str(ROOT / "bin/pr-chain-loop"))
                loop = importlib.util.module_from_spec(importlib.util.spec_from_loader("loop953_unreadable", loader))
                loader.exec_module(loop)
            loop.WORK = work
            activity = loop.shared_activity.Activity(work)
            activity.update(types.SimpleNamespace(kind="pr", number=7, generation="unreadable"), "build")
            marker_dir = work / "active-runs"
            marker_dir.chmod(0)
            original_glob = Path.glob

            def hidden_unreadable_directory(path, pattern):
                if path == marker_dir:
                    return iter(())  # pathlib's glob can suppress a directory read error as an empty result.
                return original_glob(path, pattern)

            child = types.SimpleNamespace(pid=os.getpid())
            try:
                with patch.object(Path, "glob", hidden_unreadable_directory):
                    looking, working = loop.resume_activity({"resume": (child, None, 0)})
                self.assertIn(child.pid, working, f"an unreadable live marker must hold capacity: {working}")
                self.assertIn(child.pid, looking, f"unknown activity must block another resume pass: {looking}")
            finally:
                marker_dir.chmod(0o700)
                activity.clear()

    def test_a_live_pass_stays_visible_if_its_primary_marker_directory_is_replaced(self):
        with tempfile.TemporaryDirectory(prefix="replaced-activity-") as directory:
            root = Path(directory)
            work = root / "work"
            work.mkdir()
            with patch.dict(os.environ, {"PR_CHAIN_CONFIG": fixture_config.path(), "KIT_WORK": str(work),
                                         "PR_CHAIN_WT_ROOT": str(root / "wt"), "KIT_REPO": "org/app"}):
                loader = importlib.machinery.SourceFileLoader("loop953_replaced", str(ROOT / "bin/pr-chain-loop"))
                loop = importlib.util.module_from_spec(importlib.util.spec_from_loader("loop953_replaced", loader))
                loader.exec_module(loop)
            loop.WORK = work
            activity = loop.shared_activity.Activity(work)
            activity.update(types.SimpleNamespace(kind="pr", number=7, generation="replaced"), "build")
            marker_dir = work / "active-runs"
            activity.path.unlink()
            marker_dir.rmdir()
            marker_dir.write_text("directory replaced while the pass was active")
            child = types.SimpleNamespace(pid=os.getpid())
            try:
                looking, working = loop.resume_activity({"resume": (child, None, 0)})
                self.assertIn(child.pid, working, f"a live pass must keep its thread: {working}")
                self.assertNotIn(child.pid, looking, f"a live pass must not look idle: {looking}")
            finally:
                activity.clear()


if __name__ == "__main__":
    unittest.main()
