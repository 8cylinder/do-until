# Copyright (C) 2026 Sheldon McGrandle
# SPDX-License-Identifier: GPL-2.0-only
"""Run child commands while displaying a countdown progress bar."""

import datetime as dt
import selectors
import shlex
import subprocess
import time
from typing import IO, TYPE_CHECKING, cast

from rich.markup import escape
from rich.progress import Progress

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .output import Output

TZ: dt.tzinfo | None = dt.datetime.now().astimezone().tzinfo


class CommandNotFoundError(Exception):
    """Raised when the requested command cannot be executed."""

    def __init__(self, pretty_cmd: str) -> None:
        """Record the display form of the missing command."""
        super().__init__(pretty_cmd)
        self.pretty_cmd = pretty_cmd


def _now() -> dt.datetime:
    """Return the current time in the user's local timezone."""
    return dt.datetime.now(TZ)


def run_cmd(
    cmd: Sequence[str],
    stop_at: dt.datetime,
    *,
    output: Output,
) -> None:
    """Run a command until a specified time."""
    pretty_cmd = shlex.join(cmd)
    try:
        process = get_process(cmd)
    except FileNotFoundError as exc:
        raise CommandNotFoundError(pretty_cmd) from exc

    with Progress(transient=True, console=output.out) as progress:
        update_progress(process, progress, stop_at, pretty_cmd, output)


def update_progress(
    process: subprocess.Popen[str],
    progress: Progress,
    stop_at: dt.datetime,
    pretty_cmd: str,
    output: Output,
) -> None:
    """Update the progress bar until the specified time."""
    start = _now()
    total_time = (stop_at - start).total_seconds()
    task = progress.add_task(
        f"[green]▶ {escape(pretty_cmd)}",
        total=total_time,
    )

    selector = selectors.DefaultSelector()
    if process.stdout:
        selector.register(process.stdout, selectors.EVENT_READ)
    if process.stderr:
        selector.register(process.stderr, selectors.EVENT_READ)

    now = start
    while now < stop_at:
        if process.poll() is not None:
            progress.stop()
            output.err.print(
                "[yellow]warning:[/yellow] Process terminated before timer "
                "was reached.",
            )
            break

        for key, _ in selector.select(timeout=0.1):
            stream = cast("IO[str]", key.fileobj)
            line = stream.readline()
            if not line:
                selector.unregister(stream)
                continue
            console = output.err if stream is process.stderr else output.out
            console.print(escape(line.rstrip("\n")))

        elapsed = (now - start).total_seconds()
        progress.update(task, completed=elapsed)

        time.sleep(0.5)
        now = _now()
    else:
        process.terminate()
        progress.stop()
        output.err.print(
            "[yellow]warning:[/yellow] Process terminated as the specified "
            "time was reached.",
        )


def get_process(split_cmd: Sequence[str]) -> subprocess.Popen[str]:
    """Get the process for the given command."""
    return subprocess.Popen(  # noqa: S603
        split_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        text=True,
    )
