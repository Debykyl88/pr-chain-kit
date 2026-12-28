"""A failed process scan must keep an external resume pass unknown."""
import importlib.machinery
import importlib.util
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import fixture_config  # noqa: E402,I001,RUF100

ROOT = Path(__file__).resolve().parents[2]


class ProcessScanFailure(unittest.TestCase):
    def test_failed_initial_scan_does_not_offer_another_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory) / "work"
            with patch.dict(os.environ, {"PR_CHAIN_CONFIG": fixture_config.path(), "KIT_WORK": str(work),
                                         "KIT_REPO": "org/app"}):
                loader = importlib.machinery.SourceFileLoader("loop953_scan_failure", str(ROOT / "bin/pr-chain-loop"))
                loop = importlib.util.module_from_spec(importlib.util.spec_from_loader("loop953_scan_failure", loader))
                loader.exec_module(loop)
            loop.WORK = work
            failed_scan = types.SimpleNamespace(returncode=1, stdout="")
            with patch.object(loop.subprocess, "run", return_value=failed_scan):
                chain_count = loop.chains_out()
                looking, working = loop.resume_activity({}, chain_count is None or chain_count > 0)
                slot = loop.resume_slot({}, 0, 1000, lambda _slot: 0, looking, working)
            self.assertIsNone(slot, "a failed process scan cannot prove there is no older resume pass")


if __name__ == "__main__":
    raise SystemExit(unittest.main())
