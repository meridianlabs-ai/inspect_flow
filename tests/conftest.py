# Configure environment BEFORE any imports that might initialize Rich
# This prevents Rich from wrapping log output at narrow column widths
import os

os.environ["COLUMNS"] = "500"
os.environ["NO_COLOR"] = "1"

import importlib.util
import inspect
import json
import subprocess
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TypeVar, cast
from unittest.mock import MagicMock, patch

import boto3
import pytest
from botocore.client import BaseClient
from inspect_ai._util.logger import LogHandlerVar, _logHandler
from inspect_flow._util.constants import DEFAULT_LOG_LEVEL
from inspect_flow._util.logging import init_flow_logging
from inspect_flow._util.subprocess_util import RUN_RESULT_FILE_ENV
from rich.console import Console


def mock_call_arg(
    func: Callable[..., Any], mock: MagicMock, name: str, call_index: int = 0
) -> Any:
    """Get a mock call argument by parameter name, regardless of how it was passed."""
    call = mock.call_args_list[call_index]
    bound = inspect.signature(func).bind(*call.args, **call.kwargs)
    return bound.arguments[name]


@pytest.fixture(autouse=True)
def init_log_handler() -> Generator[None, None, None]:
    # Snapshot logger handler state so a test calling `init_flow_logging` without
    # an explicit `log_handler_var` can't permanently pollute global handlers
    # (and their display levels) for subsequent tests.
    import logging

    saved_global = _logHandler["handler"]
    saved_handlers = {
        name: list(logging.getLogger(name).handlers)
        for name in ("", "inspect_flow", "inspect_ai")
    }
    saved_levels = {
        name: logging.getLogger(name).level
        for name in ("", "inspect_flow", "inspect_ai")
    }

    log_handler: LogHandlerVar = {"handler": None}
    init_flow_logging(log_level=DEFAULT_LOG_LEVEL, log_handler_var=log_handler)
    # Route any in-test `init_flow_logging()` calls (which default to the global
    # `_logHandler`) at this test's fresh handler so they no-op cleanly.
    _logHandler["handler"] = log_handler["handler"]
    try:
        yield
    finally:
        _logHandler["handler"] = saved_global
        for name, handlers in saved_handlers.items():
            logging.getLogger(name).handlers = handlers
        for name, level in saved_levels.items():
            logging.getLogger(name).setLevel(level)


@pytest.fixture(autouse=True)
def reset_display_state() -> Generator[None, None, None]:
    # Re-sync the display/console globals after each test. Modules bind the
    # shared console via `from ..console import console`, so they must all point
    # at the canonical object; tests (e.g. recording_console combined with a real
    # eval) can leave them pointing at a stale recording console, which defeats
    # `console.quiet` suppression and leaks display output into --json stdout.
    import sys

    from inspect_flow._display import display as display_module
    from inspect_flow._util.console import console

    console_modules = (
        "inspect_flow._display.full",
        "inspect_flow._display.full_actions",
        "inspect_flow._display.plain",
        "inspect_flow._cli.store",
        "inspect_flow._steps.run",
        "inspect_flow._steps.context",
        "inspect_flow._steps.step",
    )
    try:
        yield
    finally:
        for name in console_modules:
            module = sys.modules.get(name)
            if module is not None and "console" in vars(module):
                vars(module)["console"] = console
        console.quiet = False
        display_module.set_display(None)
        display_module.set_display_type(display_module.DEFAULT_DISPLAY_TYPE)


@pytest.fixture(autouse=True)
def isolate_user_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure tests never touch real user data (store and flow data file)."""
    user_data = tmp_path / "user_data"
    monkeypatch.setattr(
        "platformdirs.user_data_dir",
        lambda *args, **kwargs: str(user_data),
    )


class MotoServer:
    """Moto S3 mock running in a separate process (avoids GIL deadlocks with Rust HTTP clients)."""

    def __init__(self) -> None:
        import socket
        import time
        import urllib.request

        with socket.socket() as sock:
            sock.bind(("", 0))
            port = sock.getsockname()[1]

        self._proc = subprocess.Popen(
            ["moto_server", "-p", str(port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.url = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                urllib.request.urlopen(self.url, timeout=0.5)
                break
            except Exception:
                time.sleep(0.1)

    def stop(self) -> None:
        self._proc.terminate()
        self._proc.wait()


def _set_moto_env(endpoint_url: str) -> None:
    """Set AWS env vars to route requests to the moto server.

    Called at session start and before each test, because Inspect AI's init_dotenv()
    overwrites env vars with .env values when running in VSCode (override=True).
    """
    os.environ["AWS_ENDPOINT_URL"] = endpoint_url
    os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
    os.environ["AWS_SESSION_TOKEN"] = ""
    os.environ["AWS_DEFAULT_REGION"] = "us-east-1"


@pytest.fixture(scope="session")
def moto_server() -> Generator[MotoServer, None, None]:
    server = MotoServer()
    _set_moto_env(server.url)

    yield server

    server.stop()


@pytest.fixture(scope="function")
def mock_s3(moto_server: MotoServer) -> Generator[BaseClient, None, None]:
    """Create and cleanup bucket for each test."""
    _set_moto_env(moto_server.url)
    s3_client = boto3.client("s3")
    s3_client.create_bucket(Bucket="test-bucket")

    yield s3_client

    # Cleanup after each test
    response = s3_client.list_objects_v2(Bucket="test-bucket")
    if "Contents" in response:
        objects = [{"Key": obj["Key"]} for obj in response["Contents"]]
        s3_client.delete_objects(Bucket="test-bucket", Delete={"Objects": objects})
    s3_client.delete_bucket(Bucket="test-bucket")


def pytest_addoption(parser: pytest.Parser):
    parser.addoption(
        "--runslow", action="store_true", default=False, help="run slow tests"
    )
    parser.addoption(
        "--runapi", action="store_true", default=False, help="run API tests"
    )
    parser.addoption(
        "--runflaky", action="store_true", default=False, help="run flaky tests"
    )


def pytest_configure(config: pytest.Config):
    config.addinivalue_line("markers", "slow: mark test as slow to run")
    config.addinivalue_line("markers", "api: mark test as requiring API access")
    config.addinivalue_line("markers", "flaky: mark test as flaky/unreliable")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]):
    if not config.getoption("--runslow"):
        skip_slow = pytest.mark.skip(reason="need --runslow option to run")
        for item in items:
            if "slow" in item.keywords:
                item.add_marker(skip_slow)

    if not config.getoption("--runapi"):
        skip_api = pytest.mark.skip(reason="need --runapi option to run")
        for item in items:
            if "api" in item.keywords:
                item.add_marker(skip_api)

    if not config.getoption("--runflaky"):
        skip_flaky = pytest.mark.skip(reason="need --runflaky option to run")
        for item in items:
            if "flaky" in item.keywords:
                item.add_marker(skip_flaky)


def skip_if_env_var(var: str, exists: bool = True):
    """
    Pytest mark to skip the test if the var environment variable is not defined.

    Use in combination with `pytest.mark.api` if the environment variable in
    question corresponds to a paid API. For example, see `skip_if_no_openai`.
    """
    condition = (var in os.environ.keys()) if exists else (var not in os.environ.keys())
    return pytest.mark.skipif(
        condition,
        reason=f"Test doesn't work without {var} environment variable defined.",
    )


F = TypeVar("F", bound=Callable[..., Any])


def skip_if_no_openai(func: F) -> F:
    return cast(
        F,
        pytest.mark.api(
            pytest.mark.skipif(
                importlib.util.find_spec("openai") is None
                or os.environ.get("OPENAI_API_KEY") is None,
                reason="Test requires both OpenAI package and OPENAI_API_KEY environment variable",
            )(func)
        ),
    )


def skip_if_no_anthropic(func: F) -> F:
    return cast(
        F, pytest.mark.api(skip_if_env_var("ANTHROPIC_API_KEY", exists=False)(func))
    )


def skip_if_github_action(func: F) -> F:
    return cast(F, skip_if_env_var("GITHUB_ACTIONS", exists=True)(func))


def skip_if_no_docker(func: F) -> F:
    try:
        is_docker_installed = (
            subprocess.run(
                ["docker", "--version"],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ).returncode
            == 0
        )
    except FileNotFoundError:
        is_docker_installed = False

    return cast(
        F,
        pytest.mark.skipif(
            not is_docker_installed,
            reason="Test doesn't work without Docker installed.",
        )(func),
    )


@pytest.fixture
def mock_eval_set() -> Generator[MagicMock, None, None]:
    """Mock eval_set with a valid return value for tests that don't run real evaluations."""
    with patch("inspect_flow._runner.run.eval_set") as mock:
        mock.return_value = (True, [])
        yield mock


@pytest.fixture
def recording_console() -> Generator[Console, None, None]:
    """Fixture that replaces the global Rich console with a recording console.

    Use `recording_console.export_text()` to get the captured output.
    """
    recording = Console(record=True, force_terminal=True)
    # Replace console on all logging handlers so logger.error() etc. are captured
    import logging

    from rich.logging import RichHandler

    rich_handlers = [
        h for h in logging.getLogger().handlers if isinstance(h, RichHandler)
    ]
    original_consoles = [(h, h.console) for h in rich_handlers]
    for h in rich_handlers:
        h.console = recording
    try:
        with (
            patch("inspect_flow._util.console.console", recording),
            patch("inspect_flow._display.full.console", recording),
            patch("inspect_flow._display.full_actions.console", recording),
            patch("inspect_flow._display.plain.console", recording),
            patch("inspect_flow._cli.store.console", recording),
            patch("inspect_flow._steps.run.console", recording),
            patch("inspect_flow._steps.context.console", recording),
            patch("inspect_flow._steps.step.console", recording),
        ):
            yield recording
    finally:
        for h, original in original_consoles:
            h.console = original


@dataclass
class MockVenvSubprocess:
    """Container for venv subprocess mocks."""

    run: MagicMock
    """Mock for subprocess.run (used for venv setup commands like uv sync, pip install)."""

    popen: MagicMock
    """Mock for subprocess.Popen (used for launching the Python process)."""


@pytest.fixture
def mock_venv_subprocess() -> Generator[MockVenvSubprocess, None, None]:
    """Mock subprocess.run and subprocess.Popen for venv launch tests.

    Also mocks os.read and os.write to handle the parent-child synchronization
    pipes. The pipes are real, so the parent closes them; with no child reading,
    the parent's write of the spec fails with a broken pipe, as when a child
    exits early.
    """
    import subprocess

    def mock_os_read(fd: int, n: int) -> bytes:  # noqa: ARG001
        # Return the expected synchronization byte for the child_ready pipe
        # The code expects b"r" from the child process
        return b"r"

    with (
        patch("subprocess.run") as mock_run,
        patch("subprocess.Popen") as mock_popen,
        patch("os.read", side_effect=mock_os_read),
        patch("os.write"),
    ):
        # Configure subprocess.run to return success
        mock_run.return_value = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="mocked output"
        )

        # Configure subprocess.Popen to return a mock process. By default the
        # fake child reports success by writing the per-run result file the
        # parent told it to use, so launch() returns cleanly.
        mock_process = MagicMock()

        def write_success_result() -> None:
            env = mock_popen.call_args.kwargs.get("env") or {}
            result_path = env.get(RUN_RESULT_FILE_ENV)
            if result_path:
                Path(result_path).write_text(json.dumps({"ok": True}))

        mock_process.wait.side_effect = write_success_result
        mock_process.returncode = 0
        mock_popen.return_value = mock_process

        yield MockVenvSubprocess(run=mock_run, popen=mock_popen)
