# do-until

Run a command until a specific time.

This is the same functionality as `timeout`, but pretty: it shows a progress
bar that counts down until the TIME.

[GitHub repository](https://github.com/8cylinder/do-until)

[![CI](https://github.com/8cylinder/do-until/actions/workflows/ci.yml/badge.svg)](https://github.com/8cylinder/do-until/actions/workflows/ci.yml)
[![License: GPL-2.0-only](https://img.shields.io/badge/license-GPL--2.0--only-blue.svg)](LICENSE)

## Requirements

- Python >= 3.14.
- bash >= 4.4 for completions.
- bash-completion >= 2.18 for automatic completion loading.
- gitleaks >= 8.19 to commit; see the
  [gitleaks install instructions](https://github.com/gitleaks/gitleaks#installing).
- Linux and macOS. Windows is not supported.

## Installation

From source:

``` bash
git clone https://github.com/8cylinder/do-until.git
cd do-until
make sync
make install
```

`make install` installs the `do-until` command as an editable `uv` tool,
generates and installs bash completions, and builds and installs the man page.
All installation targets write to user-level directories and do not require
`sudo`.

## Quick start

``` bash
do-until 10s ping google.com
do-until 'in 1h' -- ping -h
do-until 'tomorrow 10:00' -- make test
```

Put `--` between TIME and COMMAND when COMMAND contains options such as `-h`,
`--help`, or `--version` that would otherwise be interpreted by `do-until`.

## Command reference

```
do-until [OPTIONS] TIME COMMAND...
```

`TIME` is a time specification, for example `in 1h`, `5s`, `1m 10s`,
`tomorrow 10:00`, `tomorrow at 9:00am`, or `2050-10-01 12:00`. `COMMAND` is
the command to run until that time.

Run `do-until --help` or `do-until -h` for the full option list. See
`man do-until` for the complete reference.

Options:

- `-h`, `--help`: Show help and exit.
- `--version`: Show the version and exit.
- `--color [auto|always|never]`: Control colored output (default: `auto`).
- `--completions`: Generate and install bash completions, print their path,
  and exit.

Options must appear before TIME. `--color=auto` respects `NO_COLOR`,
`FORCE_COLOR`, and `TERM=dumb`; `--color=always` forces color even in a pipe;
`--color=never` disables all ANSI styling.

## Bash completions

`do-until --completions` writes a static completion script and prints its
absolute path:

``` console
$ do-until --completions
/home/user/.local/share/bash-completion/completions/do-until.bash
```

The source instruction and any warnings are printed to stderr. Load the script
in the current shell with:

``` bash
source ~/.local/share/bash-completion/completions/do-until.bash
```

The destination is chosen in this order:

1. The first non-empty colon-separated entry in `BASH_COMPLETION_USER_DIR`.
2. `XDG_DATA_HOME`, if set and non-empty.
3. `~/.local/share`.

The script is written to
`bash-completion/completions/do-until.bash`. It is static; rerun
`do-until --completions` after changing commands or options.

Completions require bash >= 4.4. Automatic loading requires bash-completion
>= 2.18. On macOS, `/bin/bash` is version 3.2; install a newer bash, for
example with `brew install bash`. zsh is not supported.

## Man page

`make install` builds and installs the man page as `do-until.1` under the
user's man directory. View it with:

``` bash
man do-until
```

If the page is not found, add the installed man directory to `MANPATH`, for
example:

``` bash
export MANPATH="$HOME/.local/share/man:$MANPATH"
```

Installing with `uv tool install` alone does not install the man page. Build
it locally with `make man`.

## Development

Install dependencies with `make sync` and install the repository's secret
scanning git hook once per clone with `make hooks`.

Available targets:

- `make fmt`: Format code with Ruff.
- `make lint`: Lint and apply safe Ruff fixes.
- `make type`: Type-check with ty.
- `make test`: Run the test suite with branch coverage.
- `make man`: Build the man page.
- `make check`: Run formatting, lint, type, test, and man-page checks without
  modifying source files.
- `make secrets`: Scan repository history for secrets with gitleaks.
- `make build`: Build the wheel and sdist into `dist/`.
- `make ci`: Install locked dependencies, run `make check`, then run
  `make secrets`.

`make secrets` and the commit hook require gitleaks >= 8.19 to be installed.
The hook blocks commits containing secrets, but `git commit --no-verify`
bypasses it; CI runs `make secrets` as the enforceable gate. See the
[gitleaks install instructions](https://github.com/gitleaks/gitleaks#installing).

Run a single test with, for example:

``` bash
uv run pytest tests/test_cli.py -k version
```

## Contributing and issues

Report issues and contribute at
[github.com/8cylinder/do-until](https://github.com/8cylinder/do-until). Issue
reports are welcome at
[github.com/8cylinder/do-until/issues](https://github.com/8cylinder/do-until/issues).

## License

do-until is licensed under GPL-2.0-only. See [LICENSE](LICENSE).

Copyright (C) 2026 Sheldon McGrandle
