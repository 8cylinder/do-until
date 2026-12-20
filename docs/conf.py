# Copyright (C) 2026 Sheldon McGrandle
# SPDX-License-Identifier: GPL-2.0-only
"""Sphinx configuration for do-until documentation."""

from importlib.metadata import version as pkg_version

project = "do-until"
author = "Sheldon McGrandle"
release = pkg_version("do-until")

extensions = ["myst_parser", "sphinx_click"]
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}

root_doc = "index"
exclude_patterns = ["_build"]
man_pages = [
    (
        "cli",
        "do-until",
        "Run a command for a specific time period.",
        ["Sheldon McGrandle"],
        1,
    ),
]
