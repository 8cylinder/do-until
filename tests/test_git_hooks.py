# Copyright (C) 2026 Sheldon McGrandle
# SPDX-License-Identifier: GPL-2.0-only
"""Tests for the repository's gitleaks pre-commit hook."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
HOOK = ROOT / ".githooks" / "pre-commit"


def _setup_bin(tmp_path: Path) -> Path:
    """Create a PATH directory with cat, head, and bash available."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("bash", "cat", "head"):
        target = shutil.which(name)
        assert target is not None
        (bin_dir / name).symlink_to(target)
    return bin_dir


def _write_gitleaks(
    bin_dir: Path,
    *,
    version: str,
    exit_code: int = 0,
) -> None:
    """Install a stub gitleaks into bin_dir."""
    stub = bin_dir / "gitleaks"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        "set -eu\n"
        'if [[ "${1:-}" == "version" ]]; then\n'
        f'    echo "v{version}"\n'
        "    exit 0\n"
        "fi\n"
        'if [[ -n "${STUB_LOG:-}" ]]; then\n'
        '    printf "%s\\n" "$@" > "$STUB_LOG"\n'
        "fi\n"
        f"exit {exit_code}\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)


def _run_hook(
    bin_dir: Path,
    *,
    log: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the pre-commit hook with a controlled PATH."""
    bash = shutil.which("bash")
    assert bash is not None
    env = dict(os.environ)
    env["PATH"] = str(bin_dir)
    if log is not None:
        env["STUB_LOG"] = str(log)
    return subprocess.run(
        [bash, str(HOOK)],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def test_hook_syntax_and_executable() -> None:
    """The hook parses and has the executable bit set."""
    bash = shutil.which("bash")
    assert bash is not None
    result = subprocess.run(
        [bash, "-n", str(HOOK)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert os.access(HOOK, os.X_OK)


def test_missing_gitleaks(tmp_path: Path) -> None:
    """A missing gitleaks exits 1 and prints install instructions."""
    bin_dir = _setup_bin(tmp_path)
    result = _run_hook(bin_dir)
    assert result.returncode == 1
    assert "gitleaks is not installed" in result.stderr
    assert "https://github.com/gitleaks/gitleaks#installing" in result.stderr


def test_old_gitleaks(tmp_path: Path) -> None:
    """An old gitleaks exits 1 and names the minimum version."""
    bin_dir = _setup_bin(tmp_path)
    _write_gitleaks(bin_dir, version="8.16.0")
    result = _run_hook(bin_dir)
    assert result.returncode == 1
    assert "8.19" in result.stderr
    assert "found: 8.16.0" in result.stderr


def test_modern_gitleaks_runs_staged_scan(tmp_path: Path) -> None:
    """A supported gitleaks scans staged changes with the right flags."""
    bin_dir = _setup_bin(tmp_path)
    _write_gitleaks(bin_dir, version="8.30.1")
    log = tmp_path / "args.txt"
    result = _run_hook(bin_dir, log=log)
    assert result.returncode == 0
    assert log.read_text(encoding="utf-8").splitlines() == [
        "git",
        "--staged",
        "--redact",
        "--no-banner",
        "--verbose",
    ]


def test_gitleaks_failure_propagates(tmp_path: Path) -> None:
    """A failing gitleaks scan fails the hook."""
    bin_dir = _setup_bin(tmp_path)
    _write_gitleaks(bin_dir, version="8.30.1", exit_code=1)
    log = tmp_path / "args.txt"
    result = _run_hook(bin_dir, log=log)
    assert result.returncode == 1
    assert log.is_file()


@pytest.mark.parametrize("version", ["8.19.0", "9.0.0"])
def test_minimum_version_accepted(tmp_path: Path, version: str) -> None:
    """The minimum supported version and newer majors are accepted."""
    bin_dir = _setup_bin(tmp_path)
    _write_gitleaks(bin_dir, version=version)
    result = _run_hook(bin_dir)
    assert result.returncode == 0
