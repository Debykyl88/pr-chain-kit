"""Local board visibility for verified shared workflow runs."""
import json
import os
import socket
import time
import uuid
import fcntl
from contextlib import contextmanager, suppress
from pathlib import Path

from atomic import write_json_atomic
from recovery import process_start


@contextmanager
def run_lock(work, kind, number, *, allow_unlocked_read=False):
    path = work / "active-runs"
    try:
        path.mkdir(exist_ok=True)
    except FileExistsError:
        if not path.is_dir():
            yield
            return
    try:
        handle = (path / f".{kind}-{number}.lock").open("a")
    except PermissionError:
        if not allow_unlocked_read or not os.access(path, os.R_OK | os.X_OK):
            raise
        yield
        return
    with handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def host_session():
    host = socket.gethostname()
    try:
        return f"{host}:{Path('/proc/sys/kernel/random/boot_id').read_text().strip()}"
    except OSError:
        return host  # macOS process start timestamps already include the date


class Activity:
    def __init__(self, work):
        self.path = work / "active-runs" / f"{uuid.uuid4().hex}.json" if work is not None else None
        self.record = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.clear()

    def clear(self):
        if self.path is not None and self.record is not None:
            with suppress(OSError), run_lock(self.path.parent.parent, self.record["kind"], self.record["number"]):
                self.path.unlink(missing_ok=True)
        self.record = None

    def update(self, owner, node):
        if self.path is None or owner is None or owner.kind not in ("issue", "pr"):
            self.clear()
            return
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
            try:
                with run_lock(self.path.parent.parent, owner.kind, owner.number):
                    self.path.parent.mkdir(exist_ok=True)
                    write_json_atomic(self.path, record)
            except OSError:
                return  # board visibility cannot decide claim ownership
            self.record = record


def live_runs(work):
    host = host_session()
    for path in (work / "active-runs").glob("*.json"):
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
                yield record
        except (OSError, ValueError):
            continue
