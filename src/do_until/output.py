# Copyright (C) 2026 Sheldon McGrandle
# SPDX-License-Identifier: GPL-2.0-only
"""Console configuration for human-facing output."""

import os
from dataclasses import dataclass
from typing import Literal

from rich.console import Console

ColorSystem = Literal["auto", "standard", "256", "truecolor", "windows"]


@dataclass(frozen=True)
class Output:
    """Holds the stdout and stderr consoles for one invocation."""

    out: Console
    err: Console


def _console_settings(
    color: str,
) -> tuple[bool | None, bool | None, ColorSystem | None]:
    """Return Rich console settings for the requested color mode."""
    force_color = os.environ.get("FORCE_COLOR", "")
    no_color_env = os.environ.get("NO_COLOR", "")
    term = os.environ.get("TERM", "")
    if color == "always":
        return True, False, "auto"
    if color == "never":
        return False, True, None
    if force_color and force_color != "0":
        return True, False, "auto"
    if no_color_env or term == "dumb":
        return False, True, None
    return None, None, "auto"


def click_color_setting(color: str) -> bool | None:
    """Return the matching Click color setting for the chosen mode."""
    force_terminal, no_color, _color_system = _console_settings(color)
    if force_terminal is True:
        return True
    if no_color is True:
        return False
    return None


def create_output(color: str) -> Output:
    """Create stdout and stderr consoles for the chosen color mode."""
    force_terminal, no_color, color_system = _console_settings(color)
    out = Console(
        force_terminal=force_terminal,
        no_color=no_color,
        color_system=color_system,
        highlight=False,
    )
    err = Console(
        stderr=True,
        force_terminal=force_terminal,
        no_color=no_color,
        color_system=color_system,
        highlight=False,
    )
    return Output(out=out, err=err)
