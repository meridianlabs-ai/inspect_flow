import os
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib
from logging import getLogger
from pathlib import Path
from typing import Any, Callable, List, Literal, Sequence

from inspect_ai._util.file import absolute_file_path, filesystem
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

from inspect_flow._config.portable import SpecNotPortableError, validate_portable_spec
from inspect_flow._config.write import config_to_yaml, write_config_file
from inspect_flow._display.display import display, get_display_type
from inspect_flow._display.run_action import RunAction
from inspect_flow._launcher.auto_dependencies import collect_auto_dependencies
from inspect_flow._launcher.freeze import write_flow_requirements
from inspect_flow._launcher.pip_string import get_pip_string
from inspect_flow._launcher.python_version import resolve_python_version
from inspect_flow._launcher.uv_settings import (
    config_file_arg,
    env_flag,
    user_config_file,
    uv_pinned_settings,
    uv_settings_env,
    warn_no_default_cooldown,
)
from inspect_flow._runner.cli import CHECK_ACTIONS, RUN_ACTIONS
from inspect_flow._runner.run import LaunchResult
from inspect_flow._types.flow_types import FlowSpec
from inspect_flow._util.console import path
from inspect_flow._util.logging import get_last_log_level
from inspect_flow._util.path_util import absolute_path_relative_to
from inspect_flow._util.subprocess_util import (
    CHILD_READY_FD_ENV,
    PARENT_ACK_FD_ENV,
    RUN_RESULT_FILE_ENV,
    SpawnResult,
    read_run_result,
    run_with_logging,
    write_and_close,
)

logger = getLogger(__name__)


def _venv_python(temp_dir: str) -> str:
    return str(Path(temp_dir) / ".venv" / "bin" / "python")


def venv_launch(spec: FlowSpec, base_dir: str, dry_run: bool) -> LaunchResult:
    # The eval logs live in the subprocess; only the success flag is signaled back
    # (via a per-run result file) on a clean exit. A crash raises in _venv_spawn.
    result = _venv_spawn(spec, base_dir=base_dir, subcommand="run", dry_run=dry_run)
    return LaunchResult(success=result.ok, logs=[])


def venv_dry_run_json(spec: FlowSpec, base_dir: str) -> dict[str, Any] | None:
    # The subprocess builds the JSON result and writes it to the result file.
    return _venv_spawn(
        spec, base_dir=base_dir, subcommand="run", dry_run=True, output_json=True
    ).json_result


def venv_check(spec: FlowSpec, base_dir: str, output_json: bool = False) -> SpawnResult:
    return _venv_spawn(
        spec,
        base_dir=base_dir,
        subcommand="check",
        dry_run=True,
        output_json=output_json,
    )


def _venv_spawn(
    spec: FlowSpec,
    base_dir: str,
    subcommand: str,
    dry_run: bool,
    output_json: bool = False,
) -> SpawnResult:
    action_keys = (
        list(RUN_ACTIONS.keys()) if subcommand == "run" else list(CHECK_ACTIONS.keys())
    )
    with tempfile.TemporaryDirectory() as temp_dir:
        with RunAction("env", info="venv") as action:
            try:
                validate_portable_spec(spec)
            except SpecNotPortableError as error:
                raise SpecNotPortableError(
                    error.violations,
                    hint="Alternatively, run using the 'inproc' execution type, which supports live objects.",
                ) from None
            run_path = (Path(__file__).parents[1] / "_runner" / "cli.py").absolute()
            base_dir = absolute_file_path(base_dir)
            run_args = ["--dry-run"] if dry_run and subcommand == "run" else []
            if output_json:
                run_args.append("--json")
            args = [
                "--base-dir",
                base_dir,
                "--log-level",
                get_last_log_level(),
                "--display",
                get_display_type(),
            ] + run_args

            env = os.environ.copy()
            if spec.env:
                env.update(**spec.env)

            # Set the virtual environment so that it will be created in the temp directory
            env["VIRTUAL_ENV"] = str(Path(temp_dir) / ".venv")

            _create_venv(
                base_dir=base_dir,
                spec=spec,
                temp_dir=temp_dir,
                env=env,
                dry_run=dry_run,
                action=action,
            )

            action.update(info="venv created")

            python_path = _venv_python(temp_dir)
            file = write_config_file(spec)
            spec_yaml = config_to_yaml(spec, redact=False).encode()

            action.update(
                info="Created venv and started flow process", status="success"
            )

        # Stop the parent display so the child inherits real terminal fds
        display().stop(remove_actions=action_keys)

        # Create pipes for bidirectional signaling with child process
        child_ready_r, child_ready_w = os.pipe()
        parent_ack_r, parent_ack_w = os.pipe()

        # Pass fd numbers to child via environment variables
        env[CHILD_READY_FD_ENV] = str(child_ready_w)
        env[PARENT_ACK_FD_ENV] = str(parent_ack_r)

        # The child reads the spec from a pipe: flow.yaml has its model
        # credentials redacted, and they must not be written to disk
        spec_r, spec_w = os.pipe()
        started = False

        # Per-run path (in temp_dir) the child writes its result flag to: the
        # success flag for `run`, the completeness flag for `check`. Either way an
        # incomplete result is data in this file, not a non-zero exit.
        result_path = Path(temp_dir) / "run_result.json"
        env[RUN_RESULT_FILE_ENV] = str(result_path)

        try:
            process = subprocess.Popen(
                [
                    python_path,
                    str(run_path),
                    subcommand,
                    "--file",
                    file,
                    "--spec-fd",
                    str(spec_r),
                    *args,
                ],
                env=env,
                pass_fds=(child_ready_w, parent_ack_r, spec_r),
            )
            started = True

            # Close the ends we don't use in parent
            os.close(spec_r)
            os.close(child_ready_w)
            os.close(parent_ack_r)

            # Wait for child to signal ready
            bytes = os.read(child_ready_r, 1)
            assert bytes == b"r", f"parent got bytes {bytes} instead of b'r'"
            os.close(child_ready_r)

            # Signal child to continue
            os.write(parent_ack_w, b"g")
            os.close(parent_ack_w)
        except BaseException:
            # the spec pipe holds credentials: close the ends still open
            if not started:
                os.close(spec_r)
            os.close(spec_w)
            raise

        # The child reads the spec once acknowledged
        try:
            write_and_close(spec_w, spec_yaml)
        except BrokenPipeError:
            # the child exited before reading it; its exit status is reported below
            pass

        # Wait for process to complete (must stay inside TemporaryDirectory context
        # so the venv remains on disk while the subprocess is running)
        process.wait()
        if process.returncode != 0:
            raise subprocess.CalledProcessError(
                returncode=process.returncode,
                cmd=process.args,
            )

        return read_run_result(str(result_path))


def _create_venv(
    spec: FlowSpec,
    base_dir: str,
    temp_dir: str,
    env: dict[str, str],
    dry_run: bool,
    action: RunAction,
) -> None:
    config_file = user_config_file(env)
    if config_file:
        warn_no_default_cooldown(config_file)
    dependency_file = _get_dependency_file(spec, base_dir=base_dir)
    if dependency_file:
        project_dir: str | None = str(Path(dependency_file[1]).parent)
    elif env.get("UV_PROJECT"):
        # uv would read a relative path from flow's temp dir, not the caller's.
        project_dir = os.path.abspath(env["UV_PROJECT"])
    elif filesystem(base_dir).is_local():
        # Without a dependency file, uv still reads the settings (a `uv.toml`)
        # where the spec is.
        project_dir = base_dir
    else:
        project_dir = None
    create_venv_func = _get_create_venv_with_base_dependencies(
        spec, dependency_file, project_dir, temp_dir=temp_dir, env=env, action=action
    )

    create_venv_func()

    explicit_dependencies: List[str] = []
    if spec.dependencies and spec.dependencies.additional_dependencies:
        if isinstance(spec.dependencies.additional_dependencies, str):
            explicit_dependencies.append(spec.dependencies.additional_dependencies)
        else:
            explicit_dependencies.extend(spec.dependencies.additional_dependencies)

    dependencies: List[str] = [
        _resolve_dependency(dep, base_dir=base_dir) for dep in explicit_dependencies
    ]

    auto_detect_dependencies = True
    if spec.dependencies and spec.dependencies.auto_detect_dependencies is False:
        auto_detect_dependencies = False

    # Packages copied from this (the host) environment, at the versions installed here.
    host_dependencies: List[str] = []
    if auto_detect_dependencies:
        host_dependencies.extend(
            collect_auto_dependencies(
                spec, exclude_packages=_explicit_dependency_names(explicit_dependencies)
            )
        )
    host_dependencies.append(get_pip_string("inspect-flow"))
    if not any(
        _spec_is_inspect_ai(d) for d in dependencies + host_dependencies
    ) and not _explicit_dependency_file_specifies_inspect_ai(spec, base_dir):
        # Ensure same version of inspect-ai is installed (supports -e installs)
        host_dependencies.append(get_pip_string("inspect-ai"))
    dependencies.extend(host_dependencies)

    install_env, install_args = uv_pinned_settings(
        env, str(Path(temp_dir) / "uv-install"), host_dependencies
    )
    _uv_pip_install(
        dependencies,
        temp_dir,
        _venv_python(temp_dir),
        install_env,
        _uv_project_args(project_dir) + install_args,
    )

    write_flow_requirements(spec, temp_dir, env, dry_run, python=_venv_python(temp_dir))


def _resolve_dependency(dependency: str, base_dir: str) -> str:
    if "://" in dependency or dependency.startswith(("git+", "hg+", "bzr+", "svn+")):
        return dependency
    if "/" in dependency:
        return absolute_path_relative_to(dependency, base_dir=base_dir)
    return dependency


def _explicit_dependency_names(dependencies: List[str]) -> set[str]:
    names: set[str] = set()
    for dependency in dependencies:
        try:
            names.add(canonicalize_name(Requirement(dependency).name))
        except InvalidRequirement:
            # Paths, URLs, and VCS specs have no parseable package name to match.
            continue
    return names


def _spec_is_inspect_ai(requirement: str) -> bool:
    try:
        return canonicalize_name(Requirement(requirement).name) == "inspect-ai"
    except InvalidRequirement:
        return False


def _file_specifies_inspect_ai(file_path: str) -> bool:
    if file_path.endswith("pyproject.toml"):
        with open(file_path, "rb") as f:
            data = tomllib.load(f)
        deps = data.get("project", {}).get("dependencies") or []
        return any(isinstance(d, str) and _spec_is_inspect_ai(d) for d in deps)
    with open(file_path) as f:
        for raw_line in f:
            # Drop an inline comment, options such as `--hash` and a trailing `\`.
            line = re.split(r"\s+(?:#|--)|\s*\\$", raw_line.strip())[0]
            if not line or line.startswith(("#", "-")):
                continue
            if _spec_is_inspect_ai(line):
                return True
    return False


def _explicit_dependency_file_specifies_inspect_ai(
    spec: FlowSpec, base_dir: str
) -> bool:
    if not spec.dependencies:
        return False
    df = spec.dependencies.dependency_file
    if not isinstance(df, str) or df in ("auto", "no_file"):
        return False
    file_path = absolute_path_relative_to(df, base_dir=base_dir)
    if not Path(file_path).exists():
        return False
    return _file_specifies_inspect_ai(file_path)


def _get_create_venv_with_base_dependencies(
    spec: FlowSpec,
    dependency_file: tuple[Literal["requirements.txt", "pyproject.toml"], str] | None,
    project_dir: str | None,
    temp_dir: str,
    env: dict[str, str],
    action: RunAction,
) -> Callable[..., None]:
    if not dependency_file:
        action.print("Dependency file: none")

        def create_venv_func() -> None:
            return _uv_venv(spec, temp_dir, env, action, project_dir)

        return create_venv_func

    file_type, file_path = dependency_file
    project_dir = str(Path(file_path).parent)
    action.print("Dependency file:", path(file_path))
    if file_type == "requirements.txt":

        def create_venv_func() -> None:
            _uv_venv(spec, temp_dir, env, action, project_dir)
            # Need to run in the directory containing the requirements.txt to handle relative paths
            _uv_pip_install(
                ["-r", file_path],
                project_dir,
                _venv_python(temp_dir),
                uv_settings_env(env, str(Path(temp_dir) / "uv-defaults")),
                _uv_project_args(project_dir),
            )

        return create_venv_func

    if not spec.python_version:
        spec.python_version = resolve_python_version(file_path)
    action.print(f"Python: {spec.python_version}")

    uv_args = [
        "--no-dev",
        "--python",
        spec.python_version,
        "--project",
        project_dir,
        "--active",
    ]
    sync_args = _uv_sync_args(spec)
    lock_mode = {"--locked", "--frozen"} & set(sync_args) or any(
        env_flag(env, name) for name in ("UV_LOCKED", "UV_FROZEN")
    )
    if not lock_mode and _has_lock(project_dir, temp_dir, env):
        # The lock fixes the runtime versions; the cooldown still applies to
        # build requirements, which it does not lock.
        uv_args.append("--frozen")
    uv_args.extend(sync_args)
    config_file = config_file_arg(sync_args)
    if config_file:
        warn_no_default_cooldown(config_file, "`uv sync`")

    def create_venv_func() -> None:
        run_with_logging(
            ["uv", "sync"] + uv_args,
            cwd=temp_dir,
            env=env
            if config_file
            else uv_settings_env(env, str(Path(temp_dir) / "uv-defaults")),
        )

    return create_venv_func


def _has_lock(project_dir: str, temp_dir: str, env: dict[str, str]) -> bool:
    if (Path(project_dir) / "uv.lock").exists():
        return True
    # A workspace member uses the lock at its workspace root.
    result = run_with_logging(
        ["uv", "workspace", "dir", "--project", project_dir, "--offline"],
        cwd=temp_dir,
        env=env,
        check=False,
        log_output=False,
    )
    root = result.stdout.strip()
    return result.returncode == 0 and (Path(root) / "uv.lock").exists()


def _uv_sync_args(spec: FlowSpec) -> Sequence[str]:
    if spec.dependencies and spec.dependencies.uv_sync_args:
        if isinstance(spec.dependencies.uv_sync_args, str):
            return shlex.split(spec.dependencies.uv_sync_args)
        else:
            return spec.dependencies.uv_sync_args
    return []


def _uv_venv(
    spec: FlowSpec,
    temp_dir: str,
    env: dict[str, str],
    action: RunAction,
    project_dir: str | None,
) -> None:
    spec.python_version = (
        spec.python_version
        or f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )
    action.print(f"Python: {spec.python_version}")

    run_with_logging(
        ["uv", "venv", ".venv", "--python", spec.python_version]
        + _uv_project_args(project_dir),
        cwd=temp_dir,
        # `uv venv` installs seed packages when UV_VENV_SEED is set.
        env=uv_settings_env(env, str(Path(temp_dir) / "uv-defaults")),
    )


def _uv_pip_install(
    args: List[str],
    cwd: str,
    python: str,
    env: dict[str, str],
    uv_args: List[str],
) -> None:
    """Install packages using 'uv pip install'."""
    # An explicit interpreter keeps uv's `python` and `system` settings from
    # choosing another environment, and its version keeps `python-version`
    # from choosing wheels for another interpreter.
    run_with_logging(
        ["uv", "pip", "install"]
        + args
        + ["--python", python]
        + _python_version_args(python, env)
        + uv_args,
        cwd=cwd,
        env=env,
    )


def _python_version_args(python: str, env: dict[str, str]) -> List[str]:
    # The full version: pyvenv.cfg can record only the minor version, and uv
    # would then resolve for x.y.0.
    if not Path(python).exists():
        return []
    result = run_with_logging(
        [python, "-c", "import sys; print('.'.join(map(str, sys.version_info[:3])))"],
        env=env,
        log_output=False,
    )
    return ["--python-version", result.stdout.strip()]


def _uv_project_args(project_dir: str | None) -> List[str]:
    # Lets uv find the dependency file's own settings (`[tool.uv]`, `uv.toml`).
    return ["--project", project_dir] if project_dir else []


def _get_dependency_file(
    spec: FlowSpec, base_dir: str
) -> tuple[Literal["requirements.txt", "pyproject.toml"], str] | None:
    if spec.dependencies and spec.dependencies.dependency_file == "no_file":
        return None

    if (
        not spec.dependencies
        or not spec.dependencies.dependency_file
        or spec.dependencies.dependency_file == "auto"
    ):
        return _search_dependency_file(base_dir=base_dir)

    file = absolute_path_relative_to(
        spec.dependencies.dependency_file, base_dir=base_dir
    )
    if not Path(file).exists():
        raise FileNotFoundError(f"Dependency file '{file}' does not exist.")
    if file.endswith("pyproject.toml"):
        return "pyproject.toml", file
    return "requirements.txt", file


def _search_dependency_file(
    base_dir: str,
) -> tuple[Literal["requirements.txt", "pyproject.toml"], str] | None:
    files: list[Literal["pyproject.toml", "requirements.txt"]] = [
        "pyproject.toml",
        "requirements.txt",
    ]

    # Walk up the directory tree starting from base_dir
    current_dir = Path(base_dir).resolve()
    found_file = None
    found_path = None
    while True:
        for file_name in files:
            file_path = current_dir / file_name
            if file_path.exists():
                if not found_file:
                    found_file = file_name
                    found_path = str(file_path)
                else:
                    logger.warning(
                        f"Multiple dependency files found when auto-detecting dependencies. "
                        f"Using '{found_file}' at '{found_path}' and ignoring "
                        f"'{file_name}' at '{file_path}'."
                    )

        # Move to parent directory
        if current_dir.parent == current_dir:
            break
        current_dir = current_dir.parent
    return (found_file, found_path) if found_file and found_path else None
