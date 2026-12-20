# Copyright (C) 2026 Sheldon McGrandle
# SPDX-License-Identifier: GPL-2.0-only
"""Tests for the do-until command-line interface."""

import datetime as dt
import tomllib
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from do_until import cli
from do_until.do import CommandNotFoundError
from do_until.output import Output


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help(flag: str) -> None:
    """Root help works with -h and --help and emits no ANSI."""
    result = CliRunner().invoke(cli.main, [flag], prog_name="do-until")
    assert result.exit_code == 0
    assert "Usage:" in result.output
    assert "\x1b" not in result.output


def test_version_matches_pyproject() -> None:
    """--version reports the static version from pyproject.toml."""
    pyproject_path = Path(__file__).parents[1] / "pyproject.toml"
    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    expected = f"do-until, version {pyproject['project']['version']}"
    result = CliRunner().invoke(
        cli.main,
        ["--version"],
        prog_name="do-until",
    )
    assert result.exit_code == 0
    assert expected in result.stdout
    assert "\x1b" not in result.output


def test_runs_command(monkeypatch: pytest.MonkeyPatch) -> None:
    """A valid TIME and COMMAND are passed to run_cmd."""
    stop_at = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: stop_at)
    captured: dict[str, object] = {}

    def fake_run_cmd(
        cmd: tuple[str, ...],
        stop: dt.datetime,
        *,
        output: Output,
    ) -> None:
        """Record the arguments passed to run_cmd."""
        captured["cmd"] = cmd
        captured["stop_at"] = stop
        captured["output"] = output

    monkeypatch.setattr(cli, "run_cmd", fake_run_cmd)
    result = CliRunner().invoke(
        cli.main,
        ["--color", "never", "5s", "echo", "hi"],
        prog_name="do-until",
    )
    assert result.exit_code == 0
    assert captured["cmd"] == ("echo", "hi")
    assert captured["stop_at"] == stop_at
    assert isinstance(captured["output"], Output)


def test_parse_time_uses_expected_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_parse_time passes the timezone and future-date settings."""
    expected = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
    captured: dict[str, object] = {}

    def fake_parse(
        text: str,
        *,
        settings: dict[str, object],
    ) -> dt.datetime:
        """Record settings and return a fixed datetime."""
        captured["text"] = text
        captured["settings"] = settings
        return expected

    monkeypatch.setattr(cli.dateparser, "parse", fake_parse)
    assert cli._parse_time("5s") == expected  # noqa: SLF001
    assert captured["text"] == "5s"
    settings = captured["settings"]
    assert isinstance(settings, dict)
    assert settings["PREFER_DATES_FROM"] == "future"
    assert settings["TO_TIMEZONE"] == "UTC"
    assert settings["RETURN_AS_TIMEZONE_AWARE"] is True
    assert settings["TIMEZONE"] is not None


def test_invalid_time_exits_nonzero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An invalid TIME reports an error on stderr and exits 1."""
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: None)
    result = CliRunner().invoke(
        cli.main,
        ["--color", "never", "nonsense", "true"],
        prog_name="do-until",
    )
    assert result.exit_code == 1
    assert 'Time is an invalid time specification, "nonsense"' in result.stderr
    assert result.stdout == ""


def test_past_time_exits_nonzero(monkeypatch: pytest.MonkeyPatch) -> None:
    """A TIME in the past reports an error on stderr and exits 1."""
    past = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=5)
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: past)
    result = CliRunner().invoke(
        cli.main,
        ["--color", "never", "2000-01-01", "true"],
        prog_name="do-until",
    )
    assert result.exit_code == 1
    assert "Time is in the past" in result.stderr
    assert 'Try using "in"' in result.stderr
    assert result.stdout == ""


def test_missing_command_exits_nonzero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing command is escaped, reported on stderr, and exits 1."""
    stop_at = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: stop_at)

    def fake_run_cmd(
        _cmd: tuple[str, ...],
        _stop: dt.datetime,
        *,
        output: Output,
    ) -> None:
        """Raise a missing-command error containing markup characters."""
        del output
        message = "missing [red]cmd"
        raise CommandNotFoundError(message)

    monkeypatch.setattr(cli, "run_cmd", fake_run_cmd)
    result = CliRunner().invoke(
        cli.main,
        ["--color", "never", "5s", "missing"],
        prog_name="do-until",
    )
    assert result.exit_code == 1
    assert 'Command not found: "missing [red]cmd"' in result.stderr
    assert "\x1b" not in result.output
    assert result.stdout == ""


def test_keyboard_interrupt_exits_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ctrl-C exits cleanly with status 0."""
    stop_at = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: stop_at)

    def fake_run_cmd(
        _cmd: tuple[str, ...],
        _stop: dt.datetime,
        *,
        output: Output,
    ) -> None:
        """Simulate a keyboard interrupt."""
        del output
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run_cmd", fake_run_cmd)
    result = CliRunner().invoke(
        cli.main,
        ["5s", "true"],
        prog_name="do-until",
    )
    assert result.exit_code == 0


def test_markup_is_escaped(monkeypatch: pytest.MonkeyPatch) -> None:
    """User-provided markup is displayed literally."""
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: None)
    result = CliRunner().invoke(
        cli.main,
        ["--color", "never", "[red]bad", "true"],
        prog_name="do-until",
    )
    assert result.exit_code == 1
    assert "[red]bad" in result.stderr
    assert "\x1b" not in result.output


@pytest.mark.parametrize(
    ("args", "expect_ansi"),
    [
        (["--color", "always"], True),
        (["--color", "never"], False),
        (["--color", "auto"], False),
    ],
)
def test_color_modes(
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    *,
    expect_ansi: bool,
) -> None:
    """--color controls ANSI output in captured streams."""
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("TERM", raising=False)
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: None)
    result = CliRunner().invoke(
        cli.main,
        [*args, "bad", "true"],
        prog_name="do-until",
    )
    assert result.exit_code == 1
    assert ("\x1b[" in result.stderr) is expect_ansi


def test_force_color_beats_no_color(monkeypatch: pytest.MonkeyPatch) -> None:
    """FORCE_COLOR takes precedence over NO_COLOR in auto mode."""
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: None)
    result = CliRunner().invoke(
        cli.main,
        ["bad", "true"],
        prog_name="do-until",
    )
    assert result.exit_code == 1
    assert "\x1b[" in result.stderr


def test_color_callback_sets_click_color(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The eager color callback matches Click's color setting."""
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("TERM", raising=False)
    ctx = click.Context(cli.main)
    cli._color_callback(ctx, cli.main.params[1], "always")  # noqa: SLF001
    assert ctx.color is True
    cli._color_callback(ctx, cli.main.params[1], "never")  # noqa: SLF001
    assert ctx.color is False
    cli._color_callback(ctx, cli.main.params[1], "auto")  # noqa: SLF001
    assert ctx.color is None
    monkeypatch.setenv("FORCE_COLOR", "1")
    cli._color_callback(ctx, cli.main.params[1], "auto")  # noqa: SLF001
    assert ctx.color is True
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("FORCE_COLOR")
    cli._color_callback(ctx, cli.main.params[1], "auto")  # noqa: SLF001
    assert ctx.color is False


def test_no_color_disables_ansi(monkeypatch: pytest.MonkeyPatch) -> None:
    """NO_COLOR disables ANSI output in auto mode."""
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: None)
    result = CliRunner().invoke(
        cli.main,
        ["bad", "true"],
        prog_name="do-until",
    )
    assert result.exit_code == 1
    assert "\x1b[" not in result.stderr


def test_dumb_term_disables_ansi(monkeypatch: pytest.MonkeyPatch) -> None:
    """TERM=dumb disables ANSI output in auto mode."""
    monkeypatch.setenv("TERM", "dumb")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(cli, "_parse_time", lambda _spec: None)
    result = CliRunner().invoke(
        cli.main,
        ["bad", "true"],
        prog_name="do-until",
    )
    assert result.exit_code == 1
    assert "\x1b[" not in result.stderr


def test_app_group_uses_base_classes() -> None:
    """AppGroup creates AppCommand and AppGroup children."""

    @click.group(cls=cli.AppGroup)
    def root() -> None:
        """Root group."""

    @root.command()  # ty: ignore[dynamic-function-decorator-return]
    def child() -> None:
        """Child command."""

    @root.group()  # ty: ignore[dynamic-function-decorator-return]
    def sub() -> None:
        """Subgroup."""

    assert isinstance(child, cli.AppCommand)
    assert isinstance(sub, cli.AppGroup)
    assert child.context_settings["help_option_names"] == ["-h", "--help"]
