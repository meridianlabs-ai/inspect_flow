import json
import os
import subprocess
from pathlib import Path
from unittest.mock import DEFAULT, MagicMock, patch

import fsspec
import pytest
from botocore.client import BaseClient
from click.testing import CliRunner
from fsspec.registry import known_implementations
from inspect_ai import Task
from inspect_ai._util.error import PrerequisiteError
from inspect_ai.model import GenerateConfig
from inspect_flow import FlowSpec
from inspect_flow._api.api import RunResult, init, load_spec, run
from inspect_flow._config.load import ConfigOptions, int_load_spec
from inspect_flow._config.write import write_config_file
from inspect_flow._display.display import DEFAULT_DISPLAY_TYPE
from inspect_flow._launcher.launch import launch
from inspect_flow._launcher.venv import _create_venv
from inspect_flow._runner.cli import runner
from inspect_flow._runner.run import LaunchResult
from inspect_flow._types.flow_types import FlowModel, FlowOptions, FlowTask
from inspect_flow._util.constants import DEFAULT_LOG_LEVEL
from inspect_flow._util.subprocess_util import RUN_RESULT_FILE_ENV, read_run_result
from inspect_flow.api import SpecNotPortableError
from rich.console import Console

from tests.conftest import MockVenvSubprocess, mock_call_arg

CREATE_VENV_RUN_CALLS = 4

_TASK = "tests/local_eval/src/local_eval/noop.py@noop"


def test_launch_inproc() -> None:
    with (
        patch("inspect_flow._launcher.inproc.run_eval_set") as mock_run_eval_set,
        patch("subprocess.run") as mock_run,
    ):
        mock_run_eval_set.return_value = LaunchResult(success=True, logs=[])
        mock_run.return_value = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="mocked output"
        )

        launch(
            spec=FlowSpec(execution_type="inproc", log_dir="logs", tasks=["task_name"]),
            base_dir=".",
        )

    assert mock_run.call_count == 2
    mock_run_eval_set.assert_called_once()


def test_launch_venv(mock_venv_subprocess: MockVenvSubprocess) -> None:
    launch(
        spec=FlowSpec(execution_type="venv", log_dir="logs", tasks=["task_name"]),
        base_dir=".",
    )

    # subprocess.run is called for venv setup (uv sync, pip install, etc.)
    assert mock_venv_subprocess.run.call_count == CREATE_VENV_RUN_CALLS

    # subprocess.Popen is called once to launch the Python process
    mock_venv_subprocess.popen.assert_called_once()
    args = mock_venv_subprocess.popen.call_args.args[0]
    assert len(args) == 13
    assert str(args[0]).endswith("/.venv/bin/python")
    assert args[1] == str(
        (
            Path(__file__).parents[1] / "src" / "inspect_flow" / "_runner" / "cli.py"
        ).resolve()
    )
    assert args[2] == "run"
    assert args[3] == "--file"
    assert "flow.yaml" in args[4]
    assert args[5] == "--spec-fd"
    assert args[6].isdigit()
    assert args[7] == "--base-dir"
    assert args[8] == Path.cwd().as_posix()
    assert args[9] == "--log-level"
    assert args[10] == DEFAULT_LOG_LEVEL
    assert args[11] == "--display"
    assert args[12] == DEFAULT_DISPLAY_TYPE


def test_launch_venv_reports_child_exit_before_spec_read(
    mock_venv_subprocess: MockVenvSubprocess, tmp_path: Path
) -> None:
    # the mock child never reads the spec, so writing it fails with a broken pipe
    mock_venv_subprocess.popen.return_value.returncode = 1
    with pytest.raises(subprocess.CalledProcessError):
        launch(
            spec=FlowSpec(
                execution_type="venv",
                log_dir=str(tmp_path / "logs"),
                tasks=[FlowTask(name="task_name")],
            ),
            base_dir=".",
        )

    mock_venv_subprocess.popen.return_value.wait.assert_called_once()


def test_launch_venv_keeps_credentials_off_disk(
    mock_venv_subprocess: MockVenvSubprocess, tmp_path: Path
) -> None:
    secrets = ["secret-key", "secret-pass", "secret-token", "secret-header"]
    model = FlowModel(
        name="mockllm/model",
        api_key="secret-key",
        base_url="https://u:secret-pass@example.com/v1",
        model_args={"auth_token": "secret-token"},
        config=GenerateConfig(extra_headers={"Authorization": "Bearer secret-header"}),
    )
    on_disk: list[str] = []
    spec_fds: list[int] = []

    def start_child(args: list[str], **kwargs: object) -> object:
        on_disk.append(Path(args[args.index("--file") + 1]).read_text())
        # keep the spec pipe's read end open, as the child does
        spec_fds.append(os.dup(int(args[args.index("--spec-fd") + 1])))
        return DEFAULT

    mock_venv_subprocess.popen.side_effect = start_child
    launch(
        spec=FlowSpec(
            execution_type="venv",
            log_dir=str(tmp_path / "logs"),
            tasks=[FlowTask(name="task_name", model=model)],
        ),
        base_dir=".",
    )

    # what the parent wrote before starting the child
    [flow_yaml] = on_disk
    assert "<redacted>" in flow_yaml
    assert not any(secret in flow_yaml for secret in secrets)
    # what the child reads instead
    [spec_fd] = spec_fds
    with open(spec_fd) as spec_file:
        spec_text = spec_file.read()
    assert all(secret in spec_text for secret in secrets)


@pytest.mark.parametrize("child_success", [True, False])
def test_launch_venv_returns_subprocess_success(
    mock_venv_subprocess: MockVenvSubprocess, child_success: bool
) -> None:
    # The child writes its success flag to the per-run result file before exiting;
    # the parent reads it back and returns it (with empty logs, in the child).
    def write_result() -> None:
        env = mock_venv_subprocess.popen.call_args.kwargs["env"]
        Path(env[RUN_RESULT_FILE_ENV]).write_text(json.dumps({"ok": child_success}))

    mock_venv_subprocess.popen.return_value.wait.side_effect = write_result

    success, logs = launch(
        spec=FlowSpec(execution_type="venv", log_dir="logs", tasks=["task_name"]),
        base_dir=".",
    )

    assert success is child_success
    assert logs == []


def test_launch_venv_missing_result_raises(
    mock_venv_subprocess: MockVenvSubprocess,
) -> None:
    # Child exits cleanly but never writes a result; the parent must not silently
    # report success or failure.
    mock_venv_subprocess.popen.return_value.wait.side_effect = None
    with pytest.raises(RuntimeError, match="without reporting a result"):
        launch(
            spec=FlowSpec(execution_type="venv", log_dir="logs", tasks=["task_name"]),
            base_dir=".",
        )


@pytest.mark.parametrize("eval_set_success", [True, False])
def test_runner_run_writes_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, eval_set_success: bool
) -> None:
    spec = FlowSpec(
        log_dir=str(tmp_path / "logs"),
        store="none",
        tasks=[FlowTask(name=_TASK, model="mockllm/mock-llm")],
    )
    config_file = write_config_file(spec)
    result_path = tmp_path / "run_result.json"
    monkeypatch.setenv(RUN_RESULT_FILE_ENV, str(result_path))

    with patch(
        "inspect_flow._runner.cli.run_eval_set",
        return_value=LaunchResult(success=eval_set_success, logs=[]),
    ):
        result = CliRunner().invoke(
            runner,
            ["run", "--file", config_file, "--base-dir", "."],
            catch_exceptions=False,
        )

    assert result.exit_code == 0
    assert read_run_result(str(result_path)).ok is eval_set_success


@pytest.mark.parametrize("is_complete", [True, False])
def test_runner_check_writes_is_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, is_complete: bool
) -> None:
    spec = FlowSpec(
        log_dir=str(tmp_path / "logs"),
        store="none",
        tasks=[FlowTask(name=_TASK, model="mockllm/mock-llm")],
    )
    config_file = write_config_file(spec)
    result_path = tmp_path / "run_result.json"
    monkeypatch.setenv(RUN_RESULT_FILE_ENV, str(result_path))

    with patch(
        "inspect_flow._runner.cli.check_eval_set",
        return_value=MagicMock(is_complete=is_complete),
    ):
        result = CliRunner().invoke(
            runner,
            ["check", "--file", config_file, "--base-dir", "."],
            catch_exceptions=False,
        )

    assert result.exit_code == 0
    assert read_run_result(str(result_path)).ok is is_complete


def test_env(
    mock_venv_subprocess: MockVenvSubprocess,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("myenv1", raising=False)
    monkeypatch.delenv("myenv2", raising=False)

    launch(
        spec=FlowSpec(
            execution_type="venv",
            log_dir="logs",
            tasks=["task_name"],
            env={"myenv1": "value1", "myenv2": "value2"},
        ),
        base_dir=".",
    )

    assert mock_venv_subprocess.run.call_count == CREATE_VENV_RUN_CALLS
    mock_venv_subprocess.popen.assert_called_once()
    env = mock_venv_subprocess.popen.call_args.kwargs["env"]
    assert env["myenv1"] == "value1"
    assert env["myenv2"] == "value2"


def test_env_inproc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("myenv1", raising=False)
    monkeypatch.delenv("myenv2", raising=False)

    with patch(
        "inspect_flow._launcher.inproc.run_eval_set",
        return_value=LaunchResult(success=True, logs=[]),
    ):
        launch(
            spec=FlowSpec(
                execution_type="inproc",
                log_dir="logs",
                tasks=["task_name"],
                env={"myenv1": "value1", "myenv2": "value2"},
            ),
            base_dir=".",
        )
    assert os.environ["myenv1"] == "value1"
    assert os.environ["myenv2"] == "value2"


def test_s3(mock_s3: BaseClient, mock_venv_subprocess: MockVenvSubprocess) -> None:
    log_dir = "s3://test-bucket/flow-logs"
    with patch("inspect_flow._launcher.venv._create_venv") as mock_create_venv:
        launch(
            spec=FlowSpec(
                execution_type="venv",
                log_dir=log_dir,
                tasks=["task_name"],
            ),
            base_dir=".",
        )
    mock_create_venv.assert_called_once()
    assert mock_call_arg(_create_venv, mock_create_venv, "spec").log_dir == log_dir
    mock_venv_subprocess.popen.assert_called_once()


def test_config_relative_log_dir(mock_venv_subprocess: MockVenvSubprocess) -> None:
    with patch("inspect_flow._launcher.venv._create_venv") as mock_create_venv:
        spec = load_spec("./tests/config/e2e_test_flow.py")
        spec.execution_type = "venv"
        assert spec.log_dir
        expected_log_dir = Path("./tests/config/") / spec.log_dir
        launch(
            spec=spec,
            base_dir="./tests/config/",
        )

    mock_create_venv.assert_called_once()
    assert spec.log_dir
    assert (
        mock_call_arg(_create_venv, mock_create_venv, "spec").log_dir
        == expected_log_dir.resolve().as_posix()
    )
    mock_venv_subprocess.popen.assert_called_once()


def test_relative_bundle_dir(mock_venv_subprocess: MockVenvSubprocess) -> None:
    with patch("inspect_flow._launcher.venv._create_venv") as mock_create_venv:
        spec = int_load_spec(
            "./tests/config/e2e_test_flow.py",
            options=ConfigOptions(
                overrides=[
                    "options.bundle_dir=bundle_dir",
                    "options.bundle_url_mappings.bundle_dir=http://example.com/bundle",
                ]
            ),
        )
        spec.execution_type = "venv"
        launch(
            spec=spec,
            base_dir="tests/config/",
        )

    mock_create_venv.assert_called_once()
    spec = mock_call_arg(_create_venv, mock_create_venv, "spec")
    absolute_path = Path("tests/config/bundle_dir").resolve().as_posix()
    assert spec.options
    assert spec.options.bundle_dir == absolute_path
    assert spec.options.bundle_url_mappings
    assert absolute_path in spec.options.bundle_url_mappings
    mock_venv_subprocess.popen.assert_called_once()


def test_relative_log_convert_dir(mock_venv_subprocess: MockVenvSubprocess) -> None:
    with patch("inspect_flow._launcher.venv._create_venv") as mock_create_venv:
        launch(
            spec=FlowSpec(
                execution_type="venv",
                log_dir="logs",
                options=FlowOptions(log_convert=["atif"], log_convert_dir="converted"),
            ),
            base_dir="tests/config/",
        )

    spec = mock_call_arg(_create_venv, mock_create_venv, "spec")
    assert spec.options
    assert (
        spec.options.log_convert_dir
        == Path("tests/config/converted").resolve().as_posix()
    )


@pytest.mark.parametrize(
    ("base_dir", "convert_dir", "expected"),
    [
        ("memory://data/cfg", "converted", "memory://data/cfg/converted"),
        (".", "memory://data/out", "memory://data/out"),
        (".", "memory://", "memory://"),
    ],
)
def test_remote_log_convert_dir(
    tmp_path: Path, base_dir: str, convert_dir: str, expected: str
) -> None:
    fs = fsspec.filesystem("memory")
    try:
        result = _run_with_log_convert(tmp_path, convert_dir, base_dir)
        assert result.success
        assert len(fs.find(expected)) == 2  # per sample
    finally:
        fs.store.clear()
        fs.pseudo_dirs[:] = [""]


def test_unavailable_log_convert_dir_keeps_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setitem(
        known_implementations,
        "missingfs",
        {"class": "missing_fsspec_package.MissingFS", "err": "Install missingfs"},
    )
    result = _run_with_log_convert(tmp_path, "missingfs://bucket/out", ".")

    assert result.success
    assert result.logs[0].status == "success"
    assert "Install missingfs" in caplog.text


def _run_with_log_convert(tmp_path: Path, convert_dir: str, base_dir: str) -> RunResult:
    return run(
        FlowSpec(
            log_dir=str(tmp_path / "logs"),
            store=None,
            options=FlowOptions(log_convert=["atif"], log_convert_dir=convert_dir),
            tasks=[
                FlowTask(
                    name=str(Path(_TASK).resolve()),
                    model="mockllm/mock-llm",
                    scorer="inspect_ai/exact",
                )
            ],
        ),
        base_dir=base_dir,
    )


def test_relative_bundle_url_mappings_embed_viewer(
    recording_console: Console, tmp_path: Path
) -> None:
    launch(
        spec=FlowSpec(
            execution_type="inproc",
            log_dir="logs/viewer_test",
            store=None,
            options=FlowOptions(
                embed_viewer=True,
                bundle_url_mappings={"logs": "http://example.com/view"},
            ),
            tasks=[FlowTask(name=str(Path(_TASK).resolve()), model="mockllm/mock-llm")],
        ),
        base_dir=tmp_path.as_posix(),
        dry_run=True,
    )

    out = recording_console.export_text()
    assert "Viewer: http://example.com/view/viewer_test/" in out


def test_bundle_dir(mock_venv_subprocess: MockVenvSubprocess) -> None:
    with patch("inspect_flow._launcher.venv._create_venv") as mock_create_venv:
        spec = int_load_spec(
            "./tests/config/e2e_test_flow.py",
            options=ConfigOptions(
                overrides=[
                    "options.bundle_dir=bundle_dir",
                ]
            ),
        )
        spec.execution_type = "venv"
        launch(
            spec=spec,
            base_dir="tests/config/",
        )

    mock_create_venv.assert_called_once()
    spec = mock_call_arg(_create_venv, mock_create_venv, "spec")
    absolute_path = Path("tests/config/bundle_dir").resolve().as_posix()
    assert spec.options
    assert spec.options.bundle_dir == absolute_path
    mock_venv_subprocess.popen.assert_called_once()


def test_259_dot_env(mock_venv_subprocess: MockVenvSubprocess) -> None:
    spec = FlowSpec(
        execution_type="venv",
        log_dir="logs",
        tasks=[
            "local_eval/noop",
        ],
    )

    # init with directory loads .env into os.environ and the venv subprocess env
    init(display="plain", dotenv_base_dir="./tests/config/")
    with patch("inspect_flow._launcher.venv._create_venv") as mock_create_venv:
        run(spec=spec, base_dir="./tests/config/")
    mock_create_venv.assert_called_once()
    launch_env = mock_call_arg(_create_venv, mock_create_venv, "env")
    assert launch_env["TEST_ENV_VAR"] == "test_value"
    assert os.environ["TEST_ENV_VAR"] == "test_value"

    # init with a file path uses the file's parent directory
    del os.environ["TEST_ENV_VAR"]
    init(display="plain", dotenv_base_dir="./tests/config/mock_flow.py")
    assert os.environ["TEST_ENV_VAR"] == "test_value"

    # init with dotenv_base_dir=None skips .env loading
    del os.environ["TEST_ENV_VAR"]
    init(display="plain", dotenv_base_dir=None)
    mock_venv_subprocess.popen.reset_mock()
    with patch("inspect_flow._launcher.venv._create_venv") as mock_create_venv:
        run(spec=spec, base_dir="./tests/config/")
    mock_create_venv.assert_called_once()
    launch_env = mock_call_arg(_create_venv, mock_create_venv, "env")
    assert "TEST_ENV_VAR" not in launch_env


def test_no_log_dir() -> None:
    spec = FlowSpec()
    with pytest.raises(ValueError) as e:
        launch(
            spec=spec,
            base_dir=".",
        )
    assert "log_dir must be set" in str(e.value)


def test_venv_not_portable_error() -> None:
    # Detailed portability coverage lives in tests/test_portable.py; venv mode
    # must surface the same error with the inproc escape hatch appended.
    spec = FlowSpec(execution_type="venv", log_dir="logs", tasks=[Task()])
    with pytest.raises(SpecNotPortableError) as e:
        launch(spec=spec, base_dir=".")
    assert "already-instantiated Task object" in str(e.value)
    assert "'inproc' execution type" in str(e.value)


def test_relative_scanner_path(mock_venv_subprocess: MockVenvSubprocess) -> None:
    with patch("inspect_flow._launcher.venv._create_venv") as mock_create_venv:
        spec = int_load_spec(
            "./tests/config/e2e_test_flow.py",
            options=ConfigOptions(overrides=["options.scanner=scanners.yaml"]),
        )
        spec.execution_type = "venv"
        launch(
            spec=spec,
            base_dir="tests/config/",
        )

    mock_create_venv.assert_called_once()
    spec = mock_call_arg(_create_venv, mock_create_venv, "spec")
    assert spec.options
    assert (
        spec.options.scanner == Path("tests/config/scanners.yaml").resolve().as_posix()
    )
    mock_venv_subprocess.popen.assert_called_once()


def test_missing_scanner_path_fails_at_launch() -> None:
    # A typo'd scanner config path fails before the venv is built
    spec = FlowSpec(
        execution_type="venv",
        log_dir="logs",
        options=FlowOptions(scanner="no_such_scanners.yaml"),
        tasks=["local_eval/noop"],
    )
    with pytest.raises(PrerequisiteError, match="does not exist"):
        launch(spec=spec, base_dir="tests/config/")


def test_flow_process_error(mock_venv_subprocess: MockVenvSubprocess) -> None:
    spec = FlowSpec(
        execution_type="venv",
        log_dir="logs",
        tasks=[
            "local_eval/noop",
        ],
    )

    mock_venv_subprocess.popen.return_value.returncode = 123

    with (
        patch("inspect_flow._launcher.venv._create_venv") as mock_create_venv,
        pytest.raises(subprocess.CalledProcessError) as e,
    ):
        launch(spec=spec, base_dir="./tests/config/")
    mock_create_venv.assert_called_once()
    assert e.value.returncode == 123
