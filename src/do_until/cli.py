# Copyright (C) 2026 Sheldon McGrandle
# SPDX-License-Identifier: GPL-2.0-only
"""do-until - CLI for running commands until a specified time."""

import datetime as dt
import importlib.metadata
from typing import Any, cast

import click
import dateparser
from rich.markup import escape

from . import completions
from .do import TZ, CommandNotFoundError, run_cmd
from .output import click_color_setting, create_output

__version__ = importlib.metadata.version("do-until")

CONTEXT_SETTINGS = {
    "help_option_names": ["-h", "--help"],
    "token_normalize_func": lambda x: x.lower(),
    "ignore_unknown_options": True,
}


class _HelpOptions:
    """Add -h as an alias for --help to Click commands and groups."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        context_settings = dict(kwargs.pop("context_settings", {}) or {})
        context_settings.setdefault("help_option_names", ["-h", "--help"])
        parent = cast("Any", super())
        parent.__init__(
            *args,
            context_settings=context_settings,
            **kwargs,
        )


class AppCommand(_HelpOptions, click.Command):
    """Base command with shared help option names."""


class AppGroup(_HelpOptions, click.Group):
    """Base group with shared help option names."""

    def command(self, *args: Any, **kwargs: Any) -> click.Command:  # noqa: ANN401
        """Create a subcommand using the shared command base class."""
        kwargs.setdefault("cls", AppCommand)
        return cast("click.Command", super().command(*args, **kwargs))

    def group(self, *args: Any, **kwargs: Any) -> click.Group:  # noqa: ANN401
        """Create a subgroup using the shared group base class."""
        kwargs.setdefault("cls", AppGroup)
        return cast("click.Group", super().group(*args, **kwargs))


def _color_callback(
    ctx: click.Context,
    _param: click.Parameter,
    value: str,
) -> str:
    """Apply the color setting before Click formats any errors."""
    ctx.color = click_color_setting(value)
    return value


def _parse_time(time_spec: str) -> dt.datetime | None:
    """Parse a user-supplied time specification into an aware datetime."""
    now = dt.datetime.now(TZ)
    tz = now.tzname()
    dateparser_settings = {
        "PREFER_DATES_FROM": "future",
        "TIMEZONE": tz,
        "TO_TIMEZONE": "UTC",
        "RETURN_AS_TIMEZONE_AWARE": True,
    }
    return dateparser.parse(time_spec, settings=dateparser_settings)


def _completions_callback(
    ctx: click.Context,
    _param: click.Parameter,
    value: bool,  # noqa: FBT001
) -> None:
    """Write bash completions and exit."""
    if not value or ctx.resilient_parsing:
        return
    completions.install_bash_completion(
        ctx.command,
        ctx.info_name or "do-until",
        __version__,
    )
    ctx.exit()


@click.command(cls=AppCommand, context_settings=CONTEXT_SETTINGS)
@click.version_option(package_name="do-until", prog_name="do-until")
@click.option(
    "--color",
    type=click.Choice(["auto", "always", "never"], case_sensitive=False),
    default="auto",
    show_default=True,
    callback=_color_callback,
    is_eager=True,
    help="Control colored output.",
)
@click.option(
    "--completions",
    is_flag=True,
    is_eager=True,
    expose_value=False,
    callback=_completions_callback,
    help="Write bash completions and exit.",
)
@click.argument("time", type=str)
@click.argument("command", nargs=-1, type=click.UNPROCESSED, required=True)
@click.pass_context
def main(
    ctx: click.Context,
    color: str,
    time: str,
    command: tuple[str, ...],
) -> None:
    """Run a command until a specified time.

    \b
    TIME is a time specification, e.g.
      "in 1h",
      "5s",
      "1m 10s",
      "tomorrow 10:00",
      "tomorrow at 9:00am",
      "2050-10-01 12:00"

    COMMAND is the command to run, e.g. "echo hello world".

    If the COMMAND uses an "-h", "--help" or "--version" option, that will
    trigger the help for this command.  To prevent that use a double dash
    between the TIME and the COMMAND,
    e.g.

    \b
    do-until "in 1h" -- echo hello world -h

    """  # noqa: D301
    output = create_output(color)
    now = dt.datetime.now(TZ)
    stop_at = _parse_time(time)
    if not stop_at:
        message = f'Time is an invalid time specification, "{time}"'
        output.err.print(f"[red]error:[/red] {escape(message)}")
        ctx.exit(1)

    if stop_at < now:
        output.err.print(
            "[red]error:[/red] Time is in the past, choose a future time.",
        )
        output.err.print(
            '[red]error:[/red] Try using "in", for example "in 1h".',
        )
        ctx.exit(1)

    try:
        run_cmd(command, stop_at, output=output)
    except CommandNotFoundError as exc:
        message = f'Command not found: "{exc.pretty_cmd}"'
        output.err.print(f"[red]error:[/red] {escape(message)}")
        ctx.exit(1)
    except KeyboardInterrupt:  # suppress the "Aborted!" message
        ctx.exit(0)
