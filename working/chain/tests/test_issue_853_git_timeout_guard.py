"""Keep the one-second Git timeout tests sensitive to slower-than-configured runs."""

from __future__ import annotations

import importlib.util
import subprocess
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
TEST_FILE = ROOT / "chain" / "tests" / "test_issue_524_shared_git_timeout.py"
SPEC = importlib.util.spec_from_file_location("issue_524_timeout_test", TEST_FILE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_checked_timeout_rejects_an_eleven_second_communicate() -> None:
    clock = [0.0]
    communicate = subprocess.Popen.communicate

    def virtual_slow_communicate(proc: subprocess.Popen[str], *args: object, **kwargs: object) -> object:
        if kwargs.get("timeout") == 1:
            clock[0] += 11
            raise subprocess.TimeoutExpired(proc.args, kwargs["timeout"])
        return communicate(proc, *args, **kwargs)

    case = MODULE.GitHangTest("test_checked_call_raises_refstore_error_when_git_hangs")
    result = unittest.TestResult()
    with mock.patch.object(subprocess.Popen, "communicate", virtual_slow_communicate), \
            mock.patch.object(MODULE.time, "monotonic", lambda: clock[0]):
        case.run(result)
    assert len(result.failures) == 1, result.errors + result.failures
    assert "not less than 10" in result.failures[0][1]


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-q"]))
