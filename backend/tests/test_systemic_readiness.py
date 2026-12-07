"""Windows reader protocol controls; no domain services are substituted."""

import ctypes
import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

import pytest

from . import systemic_fixtures as fixtures
from .systemic_support import publish_ready

# Explicit opt-in: these controls require real Windows sharing semantics.
pytestmark = pytest.mark.integration


@contextmanager
def delete_access_handle(path):
    assert os.name == "nt", "C-01 requires real Windows sharing semantics"
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    # DELETE access, allowing other handles to share read/write/delete. CRT open
    # does not share DELETE and therefore cannot open this otherwise published file.
    handle = create(str(path), 0x00010000, 0x7, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        if not close(handle):
            raise ctypes.WinError(ctypes.get_last_error())


def reader(tmp_path):
    worker = fixtures.Worker({"root": str(tmp_path)}, "exclusive-queue")
    worker.process = Mock(pid=123)
    worker.process.poll.return_value = None
    worker.diagnostic = Mock(
        return_value={
            "pid": 123,
            "exit": None,
            "queue": 0,
            "events": "controlled readiness reader",
        }
    )
    return worker, tmp_path / "worker-exclusive-queue-123.ready"


def test_C01_real_windows_delete_handle_then_release(tmp_path, monkeypatch):
    worker, ready = reader(tmp_path)
    expected = {"pid": 123, "queue": worker.queue}
    publish_ready(ready, expected)
    before = ready.read_bytes()
    blocked = threading.Event()
    results, errors = [], []
    original = Path.read_text

    def observed(path, *args, **kwargs):
        try:
            return original(path, *args, **kwargs)
        except PermissionError:
            if path == ready:
                blocked.set()
            raise

    def read():
        try:
            results.append(worker.wait_ready(ready))
        except BaseException as error:
            errors.append(error)

    monkeypatch.setattr(Path, "read_text", observed)
    thread = threading.Thread(target=read, daemon=True)
    try:
        with delete_access_handle(ready):
            assert ready.exists(), "the old exists() check already succeeds"
            with pytest.raises(PermissionError):
                ready.read_text()  # exact old reader protocol fails under this handle
            blocked.clear()
            thread.start()
            assert blocked.wait(5), "corrected polling never attempted a blocked read"
            assert thread.is_alive() and not results and not errors
    finally:
        # Closing the real DELETE handle, without sleeps, releases the reader.
        if thread.ident is not None:
            thread.join(5)
    assert not thread.is_alive()
    assert errors == [] and results == [expected]
    assert ready.read_bytes() == before
    print(
        "C-01: old reader PermissionError; corrected reader waited and succeeded after CloseHandle"
    )


def test_C02_permanent_denial_reaches_existing_deadline(tmp_path, monkeypatch):
    worker, ready = reader(tmp_path)
    publish_ready(ready, {"pid": 123, "queue": worker.queue})
    calls = []

    def denied(*args, **kwargs):
        calls.append(True)
        raise PermissionError("permanent controlled denial")

    # Advance the existing 60-second clock deterministically, without waiting
    # or changing the production polling deadline.
    clock = iter((0, 1, 30, 59, 61, 62))
    with monkeypatch.context() as scoped:
        scoped.setattr(Path, "read_text", denied)
        scoped.setattr(fixtures.time, "monotonic", lambda: next(clock))
        scoped.setattr(fixtures.time, "sleep", lambda seconds: None)
        with pytest.raises(
            AssertionError, match="TIMEOUT worker ready; elapsed=62.00; last=None"
        ) as caught:
            worker.wait_ready(ready)
    assert len(calls) == 3
    assert "controlled readiness reader" in str(caught.value)
    assert "'pid': 123" in str(caught.value)
    assert worker.process.poll.call_count == 3
    print(
        "C-02: permanent denial timed out at the existing deadline with stage/PID/diagnostic"
    )


def test_C03_readable_invalid_json_is_not_transient(tmp_path, monkeypatch):
    worker, ready = reader(tmp_path)
    sleep = Mock(side_effect=AssertionError("invalid JSON must not wait"))
    monkeypatch.setattr(fixtures.time, "sleep", sleep)
    for invalid in ("{broken", ""):
        ready.write_text(invalid, encoding="utf-8")
        with pytest.raises(json.JSONDecodeError):
            worker.wait_ready(ready)
    sleep.assert_not_called()
    worker.process.poll.assert_not_called()
    print("C-03: malformed and empty JSON raised JSONDecodeError immediately")


def test_unexpected_exit_and_readiness_identity_remain_strict(tmp_path, monkeypatch):
    worker, ready = reader(tmp_path)
    worker.process.poll.return_value = 7
    with pytest.raises(AssertionError, match="ENV worker exited during worker ready"):
        worker.wait_ready(ready)
    worker.process.poll.return_value = None
    for payload in (
        {"pid": 124, "queue": worker.queue},
        {"pid": 123, "queue": "foreign"},
    ):
        publish_ready(ready, payload)
        with pytest.raises(AssertionError):
            worker.wait_ready(ready)
