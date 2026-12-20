# Command reference

```{eval-rst}
.. click:: do_until.cli:main
   :prog: do-until
   :nested: full
```

## FILES

- `~/.local/share/bash-completion/completions/do-until.bash` (or the path
  reported by `do-until --completions`): generated bash completion script.
- `~/.local/share/man/man1/do-until.1` (or under `XDG_DATA_HOME`): man page
  installed by `make install`.

## ENVIRONMENT

- `NO_COLOR`: disables color when `--color=auto`.
- `FORCE_COLOR`: enables color when `--color=auto`; takes precedence over
  `NO_COLOR`.
- `TERM=dumb`: disables color when `--color=auto`.
- `BASH_COMPLETION_USER_DIR`: first non-empty colon-separated entry overrides
  the completion destination.
- `XDG_DATA_HOME`: base data directory used for completions when
  `BASH_COMPLETION_USER_DIR` is unset or empty.

## NOTES

Bash completions require bash >= 4.4. Automatic loading requires
bash-completion >= 2.18. On macOS, `/bin/bash` is version 3.2; install a newer
bash such as with `brew install bash`. zsh is not supported.

## SEE ALSO

https://github.com/8cylinder/do-until
