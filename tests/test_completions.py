# Copyright (C) 2026 Sheldon McGrandle
# SPDX-License-Identifier: GPL-2.0-only
"""Tests for bash completion generation and installation."""

import re
import shlex
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import click
import pytest
from click.testing import CliRunner

from do_until import cli, completions


def _function_name(prog_name: str) -> str:
    """Return the completion function name for prog_name."""
    safe = re.sub(r"[^a-zA-Z0-9_]", "_", prog_name)
    return f"_{safe}_complete"


def _write_script(
    tmp_path: Path,
    command: click.Command | click.Group,
    prog_name: str = "my-app",
) -> Path:
    """Generate a completion script and write it to tmp_path."""
    script = completions.generate_bash(command, prog_name, "1.2.3")
    path = tmp_path / "completion.bash"
    path.write_text(script, encoding="utf-8")
    return path


def _run_completion(
    script: Path,
    prog_name: str,
    words: list[str],
    cword: int,
    *,
    cwd: Path | None = None,
    prelude: str = "",
) -> list[str]:
    """Source a completion script in bash and return COMPREPLY."""
    quoted_words = " ".join(shlex.quote(word) for word in words)
    command = (
        f"source {shlex.quote(str(script))}\n"
        f"{prelude}\n"
        f"COMP_WORDS=({quoted_words})\n"
        f"COMP_CWORD={cword}\n"
        f"{_function_name(prog_name)}\n"
        "if (( ${#COMPREPLY[@]} > 0 )); then\n"
        "    printf '%s\\n' \"${COMPREPLY[@]}\"\n"
        "fi\n"
    )
    result = subprocess.run(
        ["bash", "-c", command],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.splitlines()


def test_destination_precedence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Completion destination follows the documented precedence."""
    first = tmp_path / "first"
    second = tmp_path / "second"
    xdg = tmp_path / "xdg"
    home = tmp_path / "home"
    monkeypatch.setenv("BASH_COMPLETION_USER_DIR", f":{first}:{second}")
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))
    monkeypatch.setenv("HOME", str(home))
    expected = first / "bash-completion" / "completions" / "do-until.bash"
    assert completions.completion_path("do-until") == expected.absolute()

    monkeypatch.setenv("BASH_COMPLETION_USER_DIR", "::")
    expected = xdg / "bash-completion" / "completions" / "do-until.bash"
    assert completions.completion_path("do-until") == expected.absolute()

    monkeypatch.delenv("BASH_COMPLETION_USER_DIR")
    monkeypatch.delenv("XDG_DATA_HOME")
    expected = (
        home
        / ".local"
        / "share"
        / "bash-completion"
        / "completions"
        / "do-until.bash"
    )
    assert completions.completion_path("do-until") == expected.absolute()


def test_install_creates_parents_and_overwrites(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Installation creates missing directories and replaces old files."""
    monkeypatch.delenv("BASH_COMPLETION_USER_DIR", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    destination = completions.install_bash_completion(
        cli.main,
        "do-until",
        "0.3.0",
    )
    assert destination.is_file()
    assert stat.S_IMODE(destination.stat().st_mode) == 0o644
    captured = capsys.readouterr()
    assert captured.out == f"{destination}\n"
    assert "source " in captured.err
    assert "macOS" in captured.err
    assert "zsh is not supported" in captured.err
    destination.write_text("old", encoding="utf-8")
    completions.install_bash_completion(cli.main, "do-until", "0.3.0")
    assert destination.read_text(encoding="utf-8").startswith(
        "# Bash completion for do-until 0.3.0",
    )


def test_install_cleans_up_on_write_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A failed atomic replace removes the temporary file."""
    monkeypatch.delenv("BASH_COMPLETION_USER_DIR", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    def fail_replace(_self: Path, _target: Path) -> None:
        """Raise an OSError during replacement."""
        message = "boom"
        raise OSError(message)

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError, match="boom"):
        completions.install_bash_completion(cli.main, "do-until", "0.3.0")
    parent = tmp_path / "bash-completion" / "completions"
    assert list(parent.glob(".*")) == []


def test_cli_completions(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """do-until --completions writes the file and prints only its path."""
    monkeypatch.delenv("BASH_COMPLETION_USER_DIR", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    result = CliRunner().invoke(
        cli.main,
        ["--completions"],
        prog_name="do-until",
    )
    expected = tmp_path / "bash-completion" / "completions" / "do-until.bash"
    assert result.exit_code == 0
    assert result.stdout.strip() == str(expected)
    assert "\x1b" not in result.output
    assert expected.is_file()
    assert "source " in result.stderr


def test_bash_version_warnings(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Missing and old bash versions produce warnings but still write."""
    monkeypatch.delenv("BASH_COMPLETION_USER_DIR", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(completions, "_bash_version", lambda: None)
    completions.install_bash_completion(cli.main, "do-until", "0.3.0")
    assert "bash was not found" in capsys.readouterr().err

    monkeypatch.setattr(completions, "_bash_version", lambda: (3, 2))
    completions.install_bash_completion(cli.main, "do-until", "0.3.0")
    assert "older than 4.4" in capsys.readouterr().err


def test_bash_version_helper(monkeypatch: pytest.MonkeyPatch) -> None:
    """_bash_version handles missing, failing, and invalid bash output."""
    monkeypatch.setattr(completions.shutil, "which", lambda _name: None)
    assert completions._bash_version() is None  # noqa: SLF001

    monkeypatch.setattr(completions.shutil, "which", lambda _name: "/bin/bash")

    def raise_os_error(*_args: object, **_kwargs: object) -> object:
        """Simulate an OSError starting bash."""
        message = "nope"
        raise OSError(message)

    monkeypatch.setattr(completions.subprocess, "run", raise_os_error)
    assert completions._bash_version() is None  # noqa: SLF001

    monkeypatch.setattr(
        completions.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout=""),
    )
    assert completions._bash_version() is None  # noqa: SLF001

    monkeypatch.setattr(
        completions.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="bad"),
    )
    assert completions._bash_version() is None  # noqa: SLF001

    monkeypatch.setattr(
        completions.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="5.2"),
    )
    assert completions._bash_version() == (5, 2)  # noqa: SLF001


def test_generated_script_syntax_and_header(tmp_path: Path) -> None:
    """Generated scripts pass bash -n and include the header."""
    script = _write_script(tmp_path, cli.main, "do-until")
    text = script.read_text(encoding="utf-8")
    assert text.startswith("# Bash completion for do-until 1.2.3\n")
    assert "do not edit" in text
    assert "complete -o nosort -o bashdefault -o default -F" in text
    result = subprocess.run(
        ["bash", "-n", str(script)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_option_and_choice_completion(tmp_path: Path) -> None:
    """The generated script completes options and choice values."""
    script = _write_script(tmp_path, cli.main, "do-until")
    options = _run_completion(script, "do-until", ["do-until", "--"], 1)
    assert {"--help", "--version", "--color", "--completions"} <= set(options)
    short = _run_completion(script, "do-until", ["do-until", "-"], 1)
    assert "-h" in short
    choices = _run_completion(
        script,
        "do-until",
        ["do-until", "--color", ""],
        2,
    )
    assert set(choices) == {"auto", "always", "never"}
    equals = _run_completion(
        script,
        "do-until",
        ["do-until", "--color=a"],
        1,
    )
    assert set(equals) == {"auto", "always"}


def test_no_option_completion_after_double_dash(tmp_path: Path) -> None:
    """Options are not offered after a standalone --."""
    script = _write_script(tmp_path, cli.main, "do-until")
    assert (
        _run_completion(script, "do-until", ["do-until", "--", "--"], 2) == []
    )


def _fake_group() -> click.Group:
    """Build a command tree with subcommands and varied option types."""

    @click.group()
    @click.option("--verbose", "-v", is_flag=True)
    @click.option("--secret", is_flag=True, hidden=True)
    @click.option(
        "--pair",
        type=(click.Choice(["x", "y"]), click.Path(file_okay=False)),
    )
    @click.option("--tag", multiple=True, type=click.Choice(["red", "blue"]))
    @click.option("--count", "-c", count=True)
    def root() -> None:
        """Root command."""

    @root.command()
    @click.option("--child-flag", is_flag=True)
    def run() -> None:
        """Run child."""

    @root.command()
    def status() -> None:
        """Status child."""

    @root.command(hidden=True)
    def secret() -> None:
        """Hidden child."""

    return root


def test_subcommand_completion_and_hidden_items(tmp_path: Path) -> None:
    """Subcommands are dispatched and hidden items are excluded."""
    script = _write_script(tmp_path, _fake_group())
    subcommands = _run_completion(script, "my-app", ["my-app", ""], 1)
    assert set(subcommands) == {"run", "status"}
    options = _run_completion(script, "my-app", ["my-app", "--"], 1)
    assert "--verbose" in options
    assert "--secret" not in options
    child_options = _run_completion(
        script,
        "my-app",
        ["my-app", "run", "--"],
        2,
    )
    assert "--child-flag" in child_options
    assert "--verbose" not in child_options


def test_tuple_and_directory_option_completion(tmp_path: Path) -> None:
    """Tuple and Path option values complete per position."""
    script = _write_script(tmp_path, _fake_group())
    first = _run_completion(
        script,
        "my-app",
        ["my-app", "--pair", ""],
        2,
    )
    assert set(first) == {"x", "y"}
    (tmp_path / "onedir").mkdir()
    (tmp_path / "afile.txt").write_text("", encoding="utf-8")
    second = _run_completion(
        script,
        "my-app",
        ["my-app", "--pair", "x", ""],
        3,
        cwd=tmp_path,
    )
    assert {name.rstrip("/") for name in second} == {"onedir"}
    tags = _run_completion(
        script,
        "my-app",
        ["my-app", "--tag", ""],
        2,
    )
    assert set(tags) == {"red", "blue"}


def test_positional_and_path_completion(tmp_path: Path) -> None:
    """Positional argument types are tracked including variadic args."""

    @click.command()
    @click.argument("first", type=click.Choice(["one", "two"]))
    @click.argument("second", type=click.Choice(["three", "four"]))
    def positions() -> None:
        """Positional command."""

    script = _write_script(tmp_path, positions)
    assert set(
        _run_completion(script, "my-app", ["my-app", ""], 1),
    ) == {"one", "two"}
    assert set(
        _run_completion(script, "my-app", ["my-app", "one", ""], 2),
    ) == {"three", "four"}
    assert (
        _run_completion(
            script,
            "my-app",
            ["my-app", "one", "three", ""],
            3,
        )
        == []
    )

    @click.command()
    @click.option(
        "--input",
        type=click.Path(file_okay=True, dir_okay=False),
    )
    @click.option("--reader", type=click.File("r"))
    @click.argument("folder", type=click.Path(file_okay=False))
    def paths() -> None:
        """Path command."""

    (tmp_path / "onedir").mkdir(exist_ok=True)
    (tmp_path / "afile.txt").write_text("", encoding="utf-8")
    path_script = _write_script(tmp_path, paths)
    results = _run_completion(
        path_script,
        "my-app",
        ["my-app", ""],
        1,
        cwd=tmp_path,
    )
    assert {name.rstrip("/") for name in results} == {"onedir"}
    files = _run_completion(
        path_script,
        "my-app",
        ["my-app", "--input", ""],
        2,
        cwd=tmp_path,
    )
    assert "afile.txt" in {name.rstrip("/") for name in files}
    reader_files = _run_completion(
        path_script,
        "my-app",
        ["my-app", "--reader", ""],
        2,
        cwd=tmp_path,
    )
    assert "afile.txt" in {name.rstrip("/") for name in reader_files}
    filedir = _run_completion(
        path_script,
        "my-app",
        ["my-app", ""],
        1,
        cwd=tmp_path,
        prelude='_filedir() { COMPREPLY=("from_filedir"); }',
    )
    assert filedir == ["from_filedir"]


def test_variadic_and_quoted_choices(tmp_path: Path) -> None:
    """Variadic arguments keep their type and odd choices are quoted."""

    @click.command()
    @click.argument("items", nargs=-1, type=click.Choice(["alpha", "beta"]))
    def variadic() -> None:
        """Variadic command."""

    script = _write_script(tmp_path, variadic)
    assert set(
        _run_completion(script, "my-app", ["my-app", "alpha", ""], 2),
    ) == {"alpha", "beta"}

    @click.command()
    @click.option("--odd", type=click.Choice(["a b", "it's"]))
    def odd() -> None:
        """Command with shell-special choices."""

    odd_script = _write_script(tmp_path, odd)
    values = _run_completion(
        odd_script,
        "my-app",
        ["my-app", "--odd", ""],
        2,
    )
    assert set(values) == {"a b", "it's"}
