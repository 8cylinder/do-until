# Copyright (C) 2026 Sheldon McGrandle
# SPDX-License-Identifier: GPL-2.0-only
"""Tests for command execution and progress display."""

import datetime as dt
import io
from types import SimpleNamespace
from typing import Any, cast

import pytest
from rich.console import Console
from rich.progress import Progress

from do_until import do
from do_until.do import CommandNotFoundError
from do_until.output import Output


class FakeProcess:
    """Minimal subprocess stand-in for progress tests."""

    def __init__(
        self,
        *,
        stdout_text: str = "",
        stderr_text: str = "",
        returncode: int | None = None,
    ) -> None:
        """Create a fake process with the given streams and state."""
        self.stdout = io.StringIO(stdout_text)
        self.stderr = io.StringIO(stderr_text)
        self.returncode = returncode
        self.terminated = False

    def poll(self) -> int | None:
        """Return the fake process return code."""
        return self.returncode

    def terminate(self) -> None:
        """Record that terminate was called."""
        self.terminated = True


class FakeProgress:
    """Minimal Rich Progress stand-in."""

    def __init__(self) -> None:
        """Create fake progress state."""
        self.added: list[tuple[str, float]] = []
        self.updated: list[float] = []
        self.stopped = False

    def add_task(self, description: str, total: float) -> int:
        """Record a new task."""
        self.added.append((description, total))
        return 7

    def update(self, _task: int, *, completed: float) -> None:
        """Record a progress update."""
        self.updated.append(completed)

    def stop(self) -> None:
        """Record that progress stopped."""
        self.stopped = True


class FakeSelector:
    """Selector stand-in returning queued readable streams."""

    def __init__(self, streams: list[io.StringIO]) -> None:
        """Store streams and empty registration state."""
        self.streams = streams
        self.registered: list[io.StringIO] = []
        self.unregistered: list[io.StringIO] = []

    def register(self, fileobj: io.StringIO, _events: int) -> None:
        """Record a registered stream."""
        self.registered.append(fileobj)

    def unregister(self, fileobj: io.StringIO) -> None:
        """Record an unregistered stream."""
        self.unregistered.append(fileobj)

    def select(self, *, timeout: float) -> list[tuple[SimpleNamespace, int]]:
        """Return all queued streams as readable selector keys."""
        del timeout
        return [(SimpleNamespace(fileobj=stream), 0) for stream in self.streams]


def _output() -> tuple[Output, io.StringIO, io.StringIO]:
    """Return output consoles backed by in-memory strings."""
    out_buffer = io.StringIO()
    err_buffer = io.StringIO()
    out = Console(
        file=out_buffer,
        force_terminal=False,
        color_system=None,
        highlight=False,
    )
    err = Console(
        file=err_buffer,
        force_terminal=False,
        color_system=None,
        highlight=False,
    )
    return Output(out=out, err=err), out_buffer, err_buffer


def test_update_progress_prints_output_and_terminates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Output is routed by stream and the process ends at the deadline."""
    start = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
    stop_at = start + dt.timedelta(seconds=10)
    process = FakeProcess(stdout_text="hello [red]\n", stderr_text="oops\n")
    empty = io.StringIO("")
    selector = FakeSelector([process.stdout, process.stderr, empty])
    monkeypatch.setattr(do.selectors, "DefaultSelector", lambda: selector)
    monkeypatch.setattr(do, "_now", lambda: next(times))
    times = iter([start, stop_at])
    sleeps: list[float] = []
    monkeypatch.setattr(do.time, "sleep", sleeps.append)
    output, out_buffer, err_buffer = _output()
    progress = FakeProgress()

    do.update_progress(
        cast("Any", process),
        cast("Progress", progress),
        stop_at,
        "echo [red]",
        output,
    )

    assert "hello [red]" in out_buffer.getvalue()
    assert "oops" in err_buffer.getvalue()
    assert "Process terminated as the specified time was reached." in (
        err_buffer.getvalue()
    )
    assert empty in selector.unregistered
    assert process.terminated
    assert progress.stopped
    assert sleeps == [0.5]
    assert progress.added[0][0] == "[green]▶ echo \\[red]"


def test_update_progress_early_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    """An early process exit warns and does not terminate again."""
    start = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
    stop_at = start + dt.timedelta(seconds=10)
    process = FakeProcess(returncode=0)
    monkeypatch.setattr(do, "_now", lambda: start)
    monkeypatch.setattr(
        do.selectors,
        "DefaultSelector",
        lambda: FakeSelector([]),
    )
    output, _out_buffer, err_buffer = _output()
    progress = FakeProgress()

    do.update_progress(
        cast("Any", process),
        cast("Progress", progress),
        stop_at,
        "true",
        output,
    )

    assert "Process terminated before timer was reached." in (
        err_buffer.getvalue()
    )
    assert not process.terminated
    assert progress.stopped


def test_run_cmd_missing_command(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing executable raises CommandNotFoundError with a display form."""
    stop_at = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)

    def fail_get_process(_cmd: object) -> object:
        """Simulate an executable that does not exist."""
        raise FileNotFoundError

    monkeypatch.setattr(do, "get_process", fail_get_process)
    output, _out_buffer, _err_buffer = _output()
    with pytest.raises(CommandNotFoundError) as exc_info:
        do.run_cmd(("missing", "arg"), stop_at, output=output)
    assert exc_info.value.pretty_cmd == "missing arg"


def test_run_cmd_creates_progress_and_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """run_cmd starts progress and delegates to update_progress."""
    stop_at = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
    process = FakeProcess()
    monkeypatch.setattr(do, "get_process", lambda _cmd: process)
    captured: dict[str, object] = {}

    def fake_update_progress(
        proc: object,
        progress: object,
        stop: dt.datetime,
        pretty: str,
        output: Output,
    ) -> None:
        """Record update_progress arguments."""
        captured["process"] = proc
        captured["progress"] = progress
        captured["stop_at"] = stop
        captured["pretty"] = pretty
        captured["output"] = output

    monkeypatch.setattr(do, "update_progress", fake_update_progress)
    output, _out_buffer, _err_buffer = _output()
    do.run_cmd(("echo", "hi"), stop_at, output=output)
    assert captured["process"] is process
    assert isinstance(captured["progress"], Progress)
    assert captured["stop_at"] == stop_at
    assert captured["pretty"] == "echo hi"
    assert captured["output"] is output


def test_get_process_uses_pipes(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_process calls Popen with piped text streams."""
    captured: dict[str, object] = {}
    sentinel = object()

    def fake_popen(cmd: object, **kwargs: object) -> object:
        """Record Popen arguments and return a sentinel."""
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return sentinel

    monkeypatch.setattr(do.subprocess, "Popen", fake_popen)
    result = do.get_process(("echo", "hi"))
    assert result is sentinel
    assert captured["cmd"] == ("echo", "hi")
    assert captured["kwargs"] == {
        "stdout": do.subprocess.PIPE,
        "stderr": do.subprocess.PIPE,
        "shell": False,
        "text": True,
    }


def test_now_returns_datetime() -> None:
    """_now returns a timezone-aware current datetime."""
    now = do._now()  # noqa: SLF001
    assert isinstance(now, dt.datetime)
    assert now.tzinfo is not None
