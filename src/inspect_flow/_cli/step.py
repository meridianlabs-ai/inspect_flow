from __future__ import annotations

import collections.abc
import inspect
import types
from pathlib import Path
from typing import Any, Union, cast, get_args, get_origin

import click
import griffe
from inspect_ai._util.module import load_module
from inspect_ai._util.registry import registry_find, registry_info

from inspect_flow._cli.options import output_options, store_click_option
from inspect_flow._steps.step import STEP_TYPE, WrappedStepFunction
from inspect_flow._store.store import store_factory
from inspect_flow._types.flow_types import FlowSpec, FlowStoreConfig
from inspect_flow._util.path_util import find_auto_includes
from inspect_flow._util.util import maybe_json
from inspect_flow.api import init, run_step


def _discover_steps() -> list[tuple[str, WrappedStepFunction]]:
    """Load _flow.py files and return all registered @step functions."""
    import inspect_flow._steps  # noqa: F401

    for flow_file in find_auto_includes(str(Path.cwd())):
        load_module(Path(flow_file))
    steps = cast(
        list[WrappedStepFunction], registry_find(lambda info: info.type == STEP_TYPE)
    )
    return [(registry_info(s).name.split("/")[-1], s) for s in steps]


def _discover_steps_from_file(
    file_path: str,
) -> list[tuple[str, WrappedStepFunction]]:
    """Load a Python file and return all @step functions defined in it."""
    path = Path(file_path)
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()
    if not path.exists():
        raise click.BadParameter(f"File not found: {file_path}")
    load_module(path)
    steps = cast(
        list[WrappedStepFunction], registry_find(lambda info: info.type == STEP_TYPE)
    )
    result = []
    for s in steps:
        original = getattr(s, "_step_func", s)
        try:
            source_file = Path(inspect.getfile(original)).resolve()
        except (TypeError, OSError):
            continue
        if source_file == path:
            result.append((registry_info(s).name.split("/")[-1], s))
    return result


def _file_step_group(
    file_path: str, steps: list[tuple[str, WrappedStepFunction]]
) -> click.Group:
    """Create a Click Group for steps loaded from a specific file."""
    step_map = dict(steps)

    class FileStepGroup(click.Group):
        def list_commands(self, ctx: click.Context) -> list[str]:
            return sorted(step_map.keys())

        def get_command(
            self, ctx: click.Context, cmd_name: str
        ) -> click.Command | None:
            func = step_map.get(cmd_name)
            if func:
                return _step_to_command(cmd_name, func)
            return None

    return FileStepGroup(name=file_path, help=f"Steps from {file_path}")


class StepGroup(click.Group):
    """Click group that lazily discovers @step-decorated functions as subcommands."""

    def list_commands(self, ctx: click.Context) -> list[str]:
        return sorted(name for name, _ in _discover_steps())

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        # file.py@step_name — direct command from file
        if "@" in cmd_name:
            file_path, step_name = cmd_name.rsplit("@", 1)
            if file_path.endswith(".py"):
                for name, func in _discover_steps_from_file(file_path):
                    if name == step_name:
                        return _step_to_command(name, func)
                return None

        # file.py — group of steps from file
        if cmd_name.endswith(".py"):
            steps = _discover_steps_from_file(cmd_name)
            if steps:
                return _file_step_group(cmd_name, steps)
            return None

        # Normal registry lookup
        for name, func in _discover_steps():
            if name == cmd_name:
                return _step_to_command(name, func)
        return None


_COMMON_OPTION_NAMES = {
    "store",
    "filter",
    "exclude",
    "recursive",
    "dry_run",
    "display",
    "log_level",
    "help",
}


class _SectionedCommand(click.Command):
    """Click command that renders options in two sections.

    Step-specific options appear under "Options" and shared flow options
    (--store, --filter, --display, etc.) under "Common Options".
    """

    def format_options(
        self, ctx: click.Context, formatter: click.HelpFormatter
    ) -> None:
        step_opts: list[tuple[str, str]] = []
        common_opts: list[tuple[str, str]] = []
        for param in self.get_params(ctx):
            rv = param.get_help_record(ctx)
            if rv is None:
                continue
            if param.name in _COMMON_OPTION_NAMES:
                common_opts.append(rv)
            else:
                step_opts.append(rv)
        if step_opts:
            with formatter.section("Options"):
                formatter.write_dl(step_opts)
        if common_opts:
            with formatter.section("Common Options"):
                formatter.write_dl(common_opts)


def _parse_arg_help(doc: str) -> dict[str, str]:
    import logging

    griffe_logger = logging.getLogger("griffe")
    prev_level = griffe_logger.level
    griffe_logger.setLevel(logging.ERROR)
    try:
        parsed = griffe.Docstring(doc, parser="google")
        result: dict[str, str] = {}
        for section in parsed.parsed:
            if isinstance(section, griffe.DocstringSectionParameters):
                for param in section.value:
                    result[param.name] = param.description
    finally:
        griffe_logger.setLevel(prev_level)
    return result


def _step_to_command(name: str, func: WrappedStepFunction) -> click.Command:
    """Convert a @step function into a click.Command."""
    original = getattr(func, "_step_func", func)
    # eval_str resolves stringized annotations (from __future__ import
    # annotations) so the annotation-based checks below see real types.
    try:
        sig = inspect.signature(original, eval_str=True)
    except NameError:
        # Annotations referencing TYPE_CHECKING-only imports can't be
        # resolved; fall back to stringized annotations. Options degrade to
        # str, so callable params are not filtered from the CLI here.
        sig = inspect.signature(original)
    params: list[click.Parameter] = []
    doc = inspect.getdoc(original) or ""
    arg_help = _parse_arg_help(doc)

    # Click decorators (@click.option) accumulate on __click_params__ in
    # bottom-up order. Reverse to get declaration order for help display.
    custom_params: list[click.Parameter] = list(
        reversed(getattr(original, "__click_params__", []))
    )
    custom_names = {p.name for p in custom_params if p.name is not None}

    # Skip the first parameter (logs: list[EvalLog]) — provided via PATH arg.
    # Skip params added as common options below, params already covered by custom
    # decorators, and callables (Python-only, not expressible on the CLI).
    candidates = [
        p
        for p in list(sig.parameters.values())[1:]
        if p.name not in _COMMON_OPTION_NAMES and p.name not in custom_names
    ]
    step_params = [p for p in candidates if not _is_callable(p.annotation)]
    required_python_only = [
        p.name
        for p in candidates
        if _is_callable(p.annotation) and p.default is inspect.Parameter.empty
    ]
    dict_params: set[str] = set()
    for param in step_params:
        option_name = f"--{param.name.replace('_', '-')}"
        annotation = (
            param.annotation if param.annotation != inspect.Parameter.empty else str
        )
        help_text = arg_help.get(param.name)

        has_default = param.default is not inspect.Parameter.empty
        default = param.default if has_default else None
        required = not has_default

        if annotation is bool:
            params.append(
                click.Option(
                    [option_name],
                    is_flag=True,
                    default=default if has_default else False,
                    help=help_text,
                )
            )
        elif _is_list_of_str(annotation):
            params.append(
                click.Option(
                    [option_name],
                    multiple=True,
                    type=str,
                    default=default or (),
                    required=required,
                    help=help_text,
                )
            )
        elif _is_dict_of_str(annotation):
            dict_params.add(param.name)
            params.append(
                click.Option(
                    [option_name],
                    multiple=True,
                    type=str,
                    default=default or (),
                    required=required,
                    help=help_text,
                )
            )
        else:
            params.append(
                click.Option(
                    [option_name],
                    type=_annotation_to_click_type(annotation),
                    default=default,
                    required=required,
                    help=help_text,
                )
            )

    # Add PATH argument first, then custom click options (in declaration order)
    params.insert(
        0,
        click.Argument(["path"], nargs=-1, required=False, type=click.Path()),
    )
    params.extend(custom_params)
    params.append(
        store_click_option(
            help="Resolve logs from a store. Use --store for the default store or --store PATH for a specific one.",
        )
    )
    params.append(
        click.Option(
            ["--filter"],
            type=str,
            multiple=True,
            help="Log filter. Only process logs that pass. Accepts a registered name, `file.py@name`, or a name defined in `_flow.py`. Can be used multiple times (all must pass).",
        )
    )
    params.append(
        click.Option(
            ["--exclude"],
            type=str,
            multiple=True,
            help="Log filter. Exclude logs that pass. Accepts a registered name, `file.py@name`, or a name defined in `_flow.py`. Can be used multiple times.",
        )
    )
    params.append(
        click.Option(
            ["--recursive/--no-recursive"],
            default=True,
            help="Recurse into directories (default: true). No effect when --store is used.",
        )
    )
    params.append(
        click.Option(
            ["--dry-run"],
            is_flag=True,
            default=False,
            help="Preview changes without writing to disk.",
        )
    )

    help_text = doc.split("\n\n")[0] if doc else ""

    def callback(path: tuple[str, ...], **kwargs: Any) -> None:
        if required_python_only:
            raise click.UsageError(
                f"Step '{name}' has required Python-only parameter(s) "
                f"({', '.join(required_python_only)}) and cannot be run from the CLI."
            )
        for dp in dict_params:
            if dp in kwargs:
                kwargs[dp] = _parse_key_value_pairs(kwargs[dp])
        init(log_level=kwargs.pop("log_level"), display=kwargs.pop("display"))
        store = kwargs.pop("store", None)
        if path and store:
            raise click.UsageError("PATH and --store are mutually exclusive.")
        if not path and not store:
            raise click.UsageError("Either PATH or --store is required.")
        if store:
            flow_store = store_factory(
                FlowSpec(store=FlowStoreConfig(path=str(store), read=True, write=True)),
                base_dir=".",
                create=False,
            )
            if not flow_store:
                raise click.UsageError(f"Could not open store at {store}")
            logs: list[str] = list(flow_store.get_logs())
        else:
            flow_store = None
            logs = list(path)
        run_step(func, logs, store=flow_store, expand_paths=not store, **kwargs)

    output_options(callback)
    params.extend(reversed(getattr(callback, "__click_params__", [])))

    return _SectionedCommand(
        name=name,
        params=params,
        callback=callback,
        help=help_text,
    )


def _annotation_to_click_type(annotation: object) -> type:
    members = [a for a in _union_args(annotation) if a is not type(None)]
    if len(members) == 1:
        annotation = members[0]
    if annotation is str or annotation is inspect.Parameter.empty:
        return str
    if annotation is int:
        return int
    if annotation is float:
        return float
    if annotation is bool:
        return bool
    return str


def _union_args(annotation: object) -> tuple[object, ...]:
    """Members of a union annotation, or () if not a union.

    Unions that accept str also return () — such params stay plain str
    options (e.g. scan's ScannersSpec, `Sequence[...] | dict[...] | str`).
    """
    if get_origin(annotation) in (Union, types.UnionType):
        args = get_args(annotation)
        if str not in args:
            return args
    return ()


def _is_callable(annotation: object) -> bool:
    if get_origin(annotation) is collections.abc.Callable:
        return True
    return any(_is_callable(a) for a in _union_args(annotation))


def _is_dict_of_str(annotation: object) -> bool:
    if get_origin(annotation) is dict:
        return True
    return any(_is_dict_of_str(a) for a in _union_args(annotation))


def _is_list_of_str(annotation: object) -> bool:
    if get_origin(annotation) is list and get_args(annotation) == (str,):
        return True
    return any(_is_list_of_str(a) for a in _union_args(annotation))


def _parse_key_value_pairs(values: tuple[str, ...]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for item in values:
        if "=" not in item:
            raise click.BadParameter(f"Expected key=value format, got: {item}")
        key, value = item.split("=", 1)
        result[key] = maybe_json(value)
    return result


@click.group(
    "step",
    cls=StepGroup,
    help="""\
Run workflow steps on eval logs.

Steps are discovered from built-in steps, _flow.py files in the current
directory tree, and Python entry points.

You can also load steps from an arbitrary Python file:

    flow step file.py --help          List steps in a file

    flow step file.py STEP [ARGS]     Run a step from a file

    flow step file.py@STEP [ARGS]     Shorthand for the above
""",
)
def step_command() -> None:
    pass
