"""Local board visibility for verified shared workflow runs."""
import json
import os
import socket
import time
import uuid
from contextlib import suppress
from pathlib import Path

from atomic import write_json_atomic
from recovery import process_start


def host_session():
    host = socket.gethostname()
    try:
        return f"{host}:{Path('/proc/sys/kernel/random/boot_id').read_text().strip()}"
    except OSError:
        return host  # macOS process start timestamps already include the date


class Activity:
    def __init__(self, work):
        marker = uuid.uuid4().hex
        self.path = work / "active-runs" / f"{marker}.json" if work is not None else None
        self.fallback_path = work / f"active-run-{marker}.json" if work is not None else None
        self.primary_path = self.path
        self.record = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.clear()

    def clear(self):
        if self.record is not None:
            for path in (self.primary_path, self.fallback_path):
                if path is not None:
                    with suppress(OSError):
                        path.unlink(missing_ok=True)
        self.record = None

    def update(self, owner, node):
        if self.path is None or owner is None or owner.kind not in ("issue", "pr"):
            self.clear()
            return True
        if self.record is None or self.record["generation"] != owner.generation:
            pid = os.getpid()
            record = {
                "kind": owner.kind, "number": owner.number, "generation": owner.generation,
                "started": time.time(), "host": host_session(),
                "pid": pid, "process_start": process_start(pid),
            }
        else:
            record = self.record.copy()
        record["node"] = node
        if record != self.record:
            primary_written = False
            fallback_written = False
            try:
                self.primary_path.parent.mkdir(exist_ok=True)
                write_json_atomic(self.primary_path, record)
                primary_written = True
            except OSError:
                pass
            # Keep a work-root copy so a later active-runs failure cannot hide this live run.
            try:
                write_json_atomic(self.fallback_path, record)
                fallback_written = True
            except OSError:
                pass
            if not fallback_written:
                return False
            self.path = self.primary_path if primary_written else self.fallback_path
            self.record = record
        return True


def _live_runs(work, *, strict):
    host = host_session()
    paths = []
    records = {}
    for directory, prefix in ((work / "active-runs", ""), (work, "active-run-")):
        try:
            paths.extend(path for path in directory.iterdir()
                         if path.name.endswith(".json") and (not prefix or path.name.startswith(prefix)))
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, ValueError):
            if strict:
                raise
    for path in paths:
        try:
            record = json.loads(path.read_text())
            if (isinstance(record, dict) and record.get("kind") in ("issue", "pr")
                    and type(record.get("number")) is int and record["number"] > 0
                    and type(record.get("started")) in (int, float)
                    and isinstance(record.get("node"), str)
                    and record.get("host") == host
                    and type(record.get("pid")) is int and record["pid"] > 1
                    and isinstance(record.get("process_start"), str)
                    and record["process_start"] == process_start(record["pid"])):
                prior = records.get(record["pid"])
                if prior is None or record["started"] >= prior["started"]:
                    records[record["pid"]] = record
        except (OSError, ValueError):
            if strict:
                raise
            continue
    yield from records.values()


def live_runs(work):
    yield from _live_runs(work, strict=False)


def live_runs_strict(work):
    """Yield verified runs or raise when marker storage cannot be read reliably."""
    yield from _live_runs(work, strict=True)


def activity_store_available(work):
    """Whether at least one location used by Activity can publish and enumerate a marker."""
    if work is None:
        return False
    marker = uuid.uuid4().hex
    pid = os.getpid()
    started = process_start(pid)
    if not isinstance(started, str):
        return False
    record = {
        "kind": "probe", "number": 1, "generation": marker, "started": time.time(), "host": host_session(),
        "pid": pid, "process_start": started, "node": "probe",
    }
    for path in (work / "active-runs" / f"{marker}.json", work / f"active-run-{marker}.json"):
        try:
            path.parent.mkdir(exist_ok=True)
            write_json_atomic(path, record)
            if json.loads(path.read_text()) == record and path in path.parent.glob(path.name):
                return True
        except (OSError, ValueError):
            pass
        finally:
            with suppress(OSError):
                path.unlink(missing_ok=True)
    return False
