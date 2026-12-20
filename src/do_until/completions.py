# Copyright (C) 2026 Sheldon McGrandle
# SPDX-License-Identifier: GPL-2.0-only
"""Generate and install static bash completion scripts."""

import os
import re
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import click

if TYPE_CHECKING:
    from collections.abc import Sequence

    from click.types import ParamType

_MIN_BASH_VERSION = (4, 4)

_BASH_RUNTIME = r"""_do_until_complete_spec() {
    local _s_func="$1"
    local _s_cur="$2"
    COMPREPLY=()
    if [[ -n "$_s_func" ]] && declare -F "$_s_func" >/dev/null 2>&1; then
        "$_s_func" "$_s_cur"
    fi
}

_do_until_complete_options() {
    local _o_cur="$1"
    local _o_name
    for _o_name in "${_opt_order[@]}"; do
        if [[ "$_o_name" == "$_o_cur"* ]]; then
            COMPREPLY+=("$_o_name")
        fi
    done
}

_do_until_complete_command() {
    local _c_start="$1"
    local _c_i
    local _c_word
    local _c_opt
    local _c_idx
    local _c_slots
    local _c_after_dd=0
    local _c_pos=0
    local _c_pending_opt=-1
    local _c_pending_slot=0
    local _c_pending_left=0
    local _c_cur

    for ((_c_i = _c_start; _c_i < COMP_CWORD; _c_i++)); do
        _c_word="${COMP_WORDS[_c_i]}"

        if (( _c_pending_left > 0 )); then
            _c_pending_left=$((_c_pending_left - 1))
            _c_pending_slot=$((_c_pending_slot + 1))
            if (( _c_pending_left == 0 )); then
                _c_pending_opt=-1
                _c_pending_slot=0
            fi
            continue
        fi

        if (( ! _c_after_dd )) && [[ "$_c_word" == "--" ]]; then
            _c_after_dd=1
            continue
        fi

        if (( ! _c_after_dd )) && [[ "$_c_word" == --* ]]; then
            _c_opt="${_c_word}"
            if [[ "$_c_word" == *=* ]]; then
                _c_opt="${_c_word%%=*}"
            fi
            if [[ -n "${_opt_lookup[$_c_opt]+x}" ]]; then
                _c_idx="${_opt_lookup[$_c_opt]}"
                if [[ "${_opt_kinds[$_c_idx]}" == "value" ]]; then
                    _c_slots="${_opt_slots[$_c_idx]}"
                    if [[ "$_c_word" == *=* ]]; then
                        _c_slots=$((_c_slots - 1))
                        _c_pending_slot=1
                    else
                        _c_pending_slot=0
                    fi
                    if (( _c_slots > 0 )); then
                        _c_pending_opt=$_c_idx
                        _c_pending_left=$_c_slots
                    fi
                fi
            fi
            continue
        fi

        if (( ! _c_after_dd )) &&
            [[ "$_c_word" == -* && "$_c_word" != "-" ]]; then
            if [[ -n "${_opt_lookup[$_c_word]+x}" ]]; then
                _c_idx="${_opt_lookup[$_c_word]}"
                if [[ "${_opt_kinds[$_c_idx]}" == "value" ]]; then
                    _c_slots="${_opt_slots[$_c_idx]}"
                    if (( _c_slots > 0 )); then
                        _c_pending_opt=$_c_idx
                        _c_pending_slot=0
                        _c_pending_left=$_c_slots
                    fi
                fi
            fi
            continue
        fi

        if (( ${#_subcommands[@]} > 0 )) &&
            [[ -n "${_subcommands[$_c_word]+x}" ]]; then
            "${_subcommands[$_c_word]}" "$((_c_i + 1))"
            return 0
        fi

        _c_pos=$((_c_pos + 1))
    done

    _c_cur="${COMP_WORDS[COMP_CWORD]}"
    COMPREPLY=()

    if (( ! _c_after_dd )) && [[ "$_c_cur" == --*=* ]]; then
        _c_opt="${_c_cur%%=*}"
        if [[ -n "${_opt_lookup[$_c_opt]+x}" ]]; then
            _c_idx="${_opt_lookup[$_c_opt]}"
            if [[ "${_opt_kinds[$_c_idx]}" == "value" ]]; then
                local _c_val="${_c_cur#*=}"
                local _c_key="${_c_idx}:0"
                local _c_spec="${_slot_specs[$_c_key]-}"
                _do_until_complete_spec "$_c_spec" "$_c_val"
                compopt -o nospace 2>/dev/null || true
                return 0
            fi
        fi
    fi

    if (( _c_pending_opt >= 0 )); then
        local _c_pkey="${_c_pending_opt}:${_c_pending_slot}"
        local _c_pspec="${_slot_specs[$_c_pkey]-}"
        _do_until_complete_spec "$_c_pspec" "$_c_cur"
        return 0
    fi

    if (( ! _c_after_dd )) && [[ "$_c_cur" == -* ]]; then
        _do_until_complete_options "$_c_cur"
        return 0
    fi

    local _c_name
    for _c_name in "${!_subcommands[@]}"; do
        if [[ "$_c_name" == "$_c_cur"* ]]; then
            COMPREPLY+=("$_c_name")
        fi
    done

    if (( ${#_arg_specs[@]} > 0 )); then
        local _c_arg_index=$_c_pos
        if (( _arg_variadic >= 0 && _c_arg_index >= _arg_variadic )); then
            _c_arg_index=$_arg_variadic
        fi
        if (( _c_arg_index < ${#_arg_specs[@]} )); then
            local _c_aspec="${_arg_specs[$_c_arg_index]}"
            if [[ -n "$_c_aspec" ]]; then
                _do_until_complete_spec "$_c_aspec" "$_c_cur"
            fi
        fi
    fi
}
"""


def _bash_single_quote(value: str) -> str:
    """Return value quoted as a single-quoted bash word."""
    return "'" + value.replace("'", "'\\''") + "'"


class _CompletionSpecs:
    """Registry of generated value-completion bash functions."""

    def __init__(self) -> None:
        """Create an empty spec registry."""
        self._keys: dict[tuple[object, ...], str] = {}
        self._functions: list[str] = []

    def _add(self, key: tuple[object, ...], body: str) -> str:
        """Register a completion function for key, deduplicating by body."""
        existing = self._keys.get(key)
        if existing is not None:
            return existing
        name = f"_do_until_spec_{len(self._functions)}"
        self._keys[key] = name
        self._functions.append(
            f'{name}() {{\n    local _v_cur="$1"\n{body}}}\n',
        )
        return name

    def choice(self, choices: Sequence[str], *, case_sensitive: bool) -> str:
        """Return a spec that completes the given choices."""
        key = ("choice", tuple(choices), case_sensitive)
        quoted = " ".join(_bash_single_quote(choice) for choice in choices)
        match = (
            '_v_choice == "$_v_cur"*'
            if case_sensitive
            else '${_v_choice,,} == "${_v_cur,,}"*'
        )
        body = (
            "    local _v_choice\n"
            f"    local -a _v_choices=({quoted})\n"
            '    for _v_choice in "${_v_choices[@]}"; do\n'
            f"        if [[ {match} ]]; then\n"
            '            COMPREPLY+=("$_v_choice")\n'
            "        fi\n"
            "    done\n"
        )
        return self._add(key, body)

    def files(self, *, directories_only: bool) -> str:
        """Return a spec that completes files or directories."""
        if directories_only:
            key = ("dirs",)
            filedir = "_filedir -d"
            fallback = "compgen -d"
        else:
            key = ("files",)
            filedir = "_filedir"
            fallback = "compgen -f"
        body = (
            "    if declare -F _filedir >/dev/null 2>&1; then\n"
            f"        {filedir}\n"
            "    else\n"
            f'        mapfile -t COMPREPLY < <({fallback} -- "$_v_cur")\n'
            "    fi\n"
        )
        return self._add(key, body)

    def script(self) -> str:
        """Return all generated spec functions."""
        return "\n".join(self._functions)


def _path_spec(specs: _CompletionSpecs, param_type: click.Path) -> str:
    """Return a completion spec for a Click Path parameter type."""
    if not param_type.file_okay and param_type.dir_okay:
        return specs.files(directories_only=True)
    if param_type.file_okay:
        return specs.files(directories_only=False)
    if param_type.dir_okay:
        return specs.files(directories_only=True)
    return ""


def _spec_for_type(
    specs: _CompletionSpecs,
    param_type: ParamType[object, object],
) -> str:
    """Return the completion spec name for a Click parameter type."""
    if isinstance(param_type, click.Choice):
        return specs.choice(
            [str(choice) for choice in param_type.choices],
            case_sensitive=bool(param_type.case_sensitive),
        )
    if isinstance(param_type, click.Path):
        return _path_spec(specs, param_type)
    if isinstance(param_type, click.File):
        return specs.files(directories_only=False)
    return ""


def _type_specs(
    specs: _CompletionSpecs,
    param_type: ParamType[object, object],
    slots: int,
) -> list[str]:
    """Return one completion spec name per value slot."""
    if isinstance(param_type, click.Tuple):
        return [
            _spec_for_type(specs, sub_type) for sub_type in param_type.types
        ]
    spec = _spec_for_type(specs, param_type)
    return [spec] * max(slots, 1)


@dataclass
class _CommandMetadata:
    """Completion metadata extracted from one Click command."""

    opt_order: list[str] = field(default_factory=list)
    opt_kinds: list[str] = field(default_factory=list)
    opt_slots: list[int] = field(default_factory=list)
    opt_lookup: list[tuple[str, int]] = field(default_factory=list)
    slot_specs: dict[tuple[int, int], str] = field(default_factory=dict)
    arg_specs: list[str] = field(default_factory=list)
    arg_variadic: int = -1


class _ScriptBuilder:
    """Build bash completion functions for a Click command tree."""

    def __init__(self, prog_name: str) -> None:
        """Create a builder with function names derived from prog_name."""
        safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", prog_name)
        self._safe_name = safe_name or "app"
        self._specs = _CompletionSpecs()
        self._next_id = 0
        self._functions: list[str] = []

    @property
    def complete_function(self) -> str:
        """Return the root dispatcher function name."""
        return f"_{self._safe_name}_complete"

    @property
    def specs_script(self) -> str:
        """Return the generated value-completion functions."""
        return self._specs.script()

    def add_command(
        self,
        command: click.Command | click.Group,
        parent_ctx: click.Context | None = None,
    ) -> str:
        """Generate a completion function for command and its children."""
        command_id = self._next_id
        self._next_id += 1
        func_name = f"_{self._safe_name}_cmd_{command_id}"
        ctx = click.Context(command, parent=parent_ctx, info_name=command.name)
        params = list(command.get_params(ctx))
        help_option = command.get_help_option(ctx)
        if help_option is not None and help_option not in params:
            params.append(help_option)
        subcommands = self._child_functions(command, ctx)
        metadata = self._collect_metadata(params)
        self._functions.append(
            self._render_command(func_name, metadata, subcommands),
        )
        return func_name

    def _child_functions(
        self,
        command: click.Command | click.Group,
        ctx: click.Context,
    ) -> dict[str, str]:
        """Generate functions for visible child commands of a group."""
        subcommands: dict[str, str] = {}
        if isinstance(command, click.Group):
            for name, child in sorted(command.commands.items()):
                if not child.hidden:
                    subcommands[name] = self.add_command(child, ctx)
        return subcommands

    def _collect_metadata(
        self,
        params: Sequence[click.Parameter],
    ) -> _CommandMetadata:
        """Extract option and argument completion metadata from parameters."""
        metadata = _CommandMetadata()
        for param in params:
            if getattr(param, "hidden", False):
                continue
            if isinstance(param, click.Option):
                self._add_option(metadata, param)
            elif isinstance(param, click.Argument):
                self._add_argument(metadata, param)
        return metadata

    def _add_option(
        self,
        metadata: _CommandMetadata,
        param: click.Option,
    ) -> None:
        """Add one Click option's completion metadata."""
        names = [*param.opts, *param.secondary_opts]
        if not names:
            return
        is_flag = bool(param.is_flag or param.count)
        opt_id = len(metadata.opt_kinds)
        slots = 0 if is_flag else max(int(param.nargs), 1)
        if not is_flag:
            specs = _type_specs(self._specs, param.type, slots)
            for slot_index, spec_name in enumerate(specs):
                if spec_name:
                    metadata.slot_specs[(opt_id, slot_index)] = spec_name
        metadata.opt_order.extend(names)
        metadata.opt_kinds.append("flag" if is_flag else "value")
        metadata.opt_slots.append(slots)
        metadata.opt_lookup.extend((name, opt_id) for name in names)

    def _add_argument(
        self,
        metadata: _CommandMetadata,
        param: click.Argument,
    ) -> None:
        """Add one Click positional argument's completion metadata."""
        if param.nargs == -1:
            metadata.arg_variadic = len(metadata.arg_specs)
            metadata.arg_specs.append(
                _type_specs(self._specs, param.type, 1)[0],
            )
            return
        count = max(int(param.nargs), 1)
        metadata.arg_specs.extend(_type_specs(self._specs, param.type, count))

    def _render_command(
        self,
        func_name: str,
        metadata: _CommandMetadata,
        subcommands: dict[str, str],
    ) -> str:
        """Render a bash function for one command."""
        lines = [f"{func_name}() {{", '    local _cmd_start="$1"']
        lines.append(
            "    local -a _opt_order=("
            + " ".join(_bash_single_quote(name) for name in metadata.opt_order)
            + ")",
        )
        lines.append(
            "    local -a _opt_kinds=("
            + " ".join(_bash_single_quote(kind) for kind in metadata.opt_kinds)
            + ")",
        )
        lines.append(
            "    local -a _opt_slots=("
            + " ".join(str(slots) for slots in metadata.opt_slots)
            + ")",
        )
        lines.append("    local -A _opt_lookup=()")
        lines.extend(
            f"    _opt_lookup[{_bash_single_quote(name)}]={opt_id}"
            for name, opt_id in metadata.opt_lookup
        )
        lines.append("    local -A _slot_specs=()")
        lines.extend(
            f"    _slot_specs[{_bash_single_quote(f'{opt_id}:{slot}')}]="
            f"{_bash_single_quote(spec)}"
            for (opt_id, slot), spec in sorted(metadata.slot_specs.items())
        )
        lines.append(
            "    local -a _arg_specs=("
            + " ".join(_bash_single_quote(spec) for spec in metadata.arg_specs)
            + ")",
        )
        lines.append(f"    local _arg_variadic={metadata.arg_variadic}")
        lines.append("    local -A _subcommands=()")
        lines.extend(
            f"    _subcommands[{_bash_single_quote(name)}]="
            f"{_bash_single_quote(child_func)}"
            for name, child_func in subcommands.items()
        )
        lines.append('    _do_until_complete_command "$_cmd_start"')
        lines.append("}")
        return "\n".join(lines)

    def script(self, root_func: str, prog_name: str) -> str:
        """Return the generated functions and completion registration."""
        functions = "\n".join(self._functions)
        return (
            f"{functions}\n\n"
            f"{self.complete_function}() {{\n"
            f"    {root_func} 1\n"
            "}\n"
            f"complete -o nosort -o bashdefault -o default -F "
            f"{self.complete_function} {shlex.quote(prog_name)}\n"
        )


def generate_bash(
    command: click.Command | click.Group,
    prog_name: str,
    version: str,
) -> str:
    """Return the complete bash completion script."""
    builder = _ScriptBuilder(prog_name)
    root_func = builder.add_command(command)
    safe_version = str(version).replace("\n", " ")
    safe_prog_name = prog_name.replace("\n", " ")
    header = (
        f"# Bash completion for {safe_prog_name} {safe_version}\n"
        "# Generated by the application; do not edit. This file is\n"
        "# overwritten when completions are generated again.\n"
    )
    specs = builder.specs_script
    body = builder.script(root_func, prog_name)
    return f"{header}\n{_BASH_RUNTIME}\n{specs}\n{body}"


def completion_path(prog_name: str) -> Path:
    """Return the path where bash completions should be installed."""
    base_dir: Path | None = None
    user_dirs = os.environ.get("BASH_COMPLETION_USER_DIR", "")
    for entry in user_dirs.split(":"):
        if entry:
            base_dir = Path(entry).expanduser()
            break
    if base_dir is None:
        xdg_data_home = os.environ.get("XDG_DATA_HOME", "")
        if xdg_data_home:
            base_dir = Path(xdg_data_home).expanduser()
        else:
            base_dir = Path("~/.local/share").expanduser()
    return (
        base_dir.absolute()
        / "bash-completion"
        / "completions"
        / f"{prog_name}.bash"
    )


def _bash_version() -> tuple[int, int] | None:
    """Return the installed bash major/minor version, if available."""
    bash = shutil.which("bash")
    if bash is None:
        return None
    command = 'printf "%s.%s" "${BASH_VERSINFO[0]}" "${BASH_VERSINFO[1]}"'
    try:
        result = subprocess.run(  # noqa: S603
            [bash, "-c", command],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    if result.returncode != 0:
        return None
    major, _, minor = result.stdout.partition(".")
    try:
        return int(major), int(minor)
    except ValueError:
        return None


def install_bash_completion(
    command: click.Command | click.Group,
    prog_name: str,
    version: str,
) -> Path:
    """Write the script, print its path, and return the path."""
    script = generate_bash(command, prog_name, version)
    destination = completion_path(prog_name)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=destination.parent,
        prefix=f".{destination.name}.",
        text=True,
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(script)
        tmp_path.chmod(0o644)
        tmp_path.replace(destination)
    except OSError:
        tmp_path.unlink(missing_ok=True)
        raise

    click.echo(str(destination))
    click.echo(
        f"To use it in this shell:\n  source {shlex.quote(str(destination))}",
        err=True,
    )
    click.echo(
        "macOS users need bash >= 4.4 (for example `brew install bash`); "
        "zsh is not supported.",
        err=True,
    )
    bash_version = _bash_version()
    if bash_version is None:
        click.echo(
            "warning: bash was not found; the completion script requires "
            "bash >= 4.4.",
            err=True,
        )
    elif bash_version < _MIN_BASH_VERSION:
        major, minor = bash_version
        click.echo(
            f"warning: bash {major}.{minor} is older than 4.4; the "
            "completion script requires bash >= 4.4.",
            err=True,
        )
    return destination
