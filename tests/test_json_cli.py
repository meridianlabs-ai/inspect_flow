import json
import warnings
from pathlib import Path
from typing import Any

from click.testing import CliRunner
from inspect_flow._cli.check import check_command
from inspect_flow._cli.config import config_command
from inspect_flow._cli.list import list_command
from inspect_flow._cli.run import run_command
from inspect_flow._cli.store import store_command
from inspect_flow._util.constants import EXIT_INCOMPLETE
from inspect_flow._util.subprocess_util import RUN_RESULT_FILE_ENV
from pydantic import ValidationError

from tests.conftest import MockVenvSubprocess

_NOOP_PATH = str(Path("tests/local_eval/src/local_eval/noop.py").resolve())
_TASK_ABS = f"{_NOOP_PATH}@noop"
_NOOP_SAMPLES = 2
_STORE_LOG_DIR = "tests/test_logs/logs1"


def _write_spec(tmp_path: Path, log_dir: str, task: str = _TASK_ABS) -> str:
    spec_file = tmp_path / "flow.yaml"
    spec_file.write_text(
        f"log_dir: {log_dir}\ntasks:\n  - name: {task}\n    model: mockllm/mock-llm\n"
    )
    return str(spec_file)


def _invoke_json(command: Any, args: list[str], expected_exit_code: int = 0) -> Any:
    result = CliRunner().invoke(command, args, catch_exceptions=False)
    assert result.exit_code == expected_exit_code, result.output
    return json.loads(result.output)


def test_config_json(tmp_path: Path) -> None:
    spec_file = _write_spec(tmp_path, str(tmp_path / "logs"))
    data = _invoke_json(config_command, [spec_file, "--json"])
    assert data["tasks"][0]["name"].endswith("noop.py@noop")


def test_config_json_redacts_model_credentials(tmp_path: Path) -> None:
    spec_file = tmp_path / "flow.yaml"
    spec_file.write_text(
        f"log_dir: {tmp_path / 'logs'}\n"
        f"tasks:\n  - name: {_TASK_ABS}\n"
        "    model:\n      name: mockllm/mock-llm\n      api_key: secret\n"
    )
    data = _invoke_json(config_command, [str(spec_file), "--json"])
    assert data["tasks"][0]["model"]["api_key"] == "<redacted>"


def test_override_of_set_field_redacts_credentials(
    tmp_path: Path, mock_venv_subprocess: MockVenvSubprocess
) -> None:
    # replacing a field that already has a value must keep its declared type,
    # whose serializer redacts it
    log_dir = tmp_path / "logs"
    spec_file = tmp_path / "flow.yaml"
    spec_file.write_text(
        f"log_dir: {log_dir}\n"
        "defaults:\n"
        "  config:\n    temperature: 0.5\n"
        "  task:\n"
        "    model_roles:\n      judge: mockllm/other\n"
        "    extra_args:\n      model:\n        region: x\n"
        f"tasks:\n  - name: {_TASK_ABS}\n    model: mockllm/mock-llm\n"
    )
    overrides = {
        "defaults.config": {"extra_headers": {"Authorization": "secret-header"}},
        "defaults.task.model_roles": {
            "judge": {"name": "mockllm/model", "api_key": "secret-role"}
        },
        "defaults.task.extra_args": {"model": {"auth_token": "secret-extra"}},
    }
    args = [str(spec_file)]
    for field, value in overrides.items():
        args += ["--set", f"{field}={json.dumps(value)}"]
    _mock_venv_json_result(mock_venv_subprocess, {"tasks": []})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        yaml_out = CliRunner().invoke(config_command, args, catch_exceptions=False)
        json_out = CliRunner().invoke(config_command, [*args, "--json"])
        # the venv parent writes flow.yaml before it starts the child
        _invoke_json(run_command, [*args, "--venv", "--dry-run", "--json"])
    written = [yaml_out.output, json_out.output, (log_dir / "flow.yaml").read_text()]
    for text in written:
        assert text.count("<redacted>") == 3
        assert "secret" not in text


def test_override_with_invalid_factory_args_fails(
    tmp_path: Path, mock_venv_subprocess: MockVenvSubprocess
) -> None:
    log_dir = tmp_path / "logs"
    spec_file = tmp_path / "flow.yaml"
    spec_file.write_text(
        f"log_dir: {log_dir}\n"
        "defaults:\n  model:\n    factory:\n      factory: mockllm/model\n"
        "      args:\n        a: 1\n"
        f"tasks:\n  - name: {_TASK_ABS}\n    model: mockllm/mock-llm\n"
    )
    args = [
        str(spec_file),
        "--set",
        'defaults.model.factory.args=[{"api_key": "secret"}]',
    ]
    _mock_venv_json_result(mock_venv_subprocess, {"tasks": []})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        outputs = [
            CliRunner().invoke(config_command, args),
            CliRunner().invoke(config_command, [*args, "--json"]),
            CliRunner().invoke(run_command, [*args, "--venv", "--dry-run", "--json"]),
        ]
    # the error shows the value given on the command line; nothing is written
    for result in outputs:
        assert isinstance(result.exception, ValidationError)
        assert "args must be a mapping" in str(result.exception)
    assert not (log_dir / "flow.yaml").exists()


def test_json_command_restores_display_state(tmp_path: Path) -> None:
    from inspect_flow._display.display import get_display, get_display_type

    prev_type = get_display_type()
    prev_display = get_display()
    spec_file = _write_spec(tmp_path, str(tmp_path / "logs"))
    _invoke_json(run_command, [spec_file, "--dry-run", "--json"])
    assert get_display_type() == prev_type
    assert get_display() is prev_display


def test_check_json_no_logs(tmp_path: Path) -> None:
    spec_file = _write_spec(tmp_path, str(tmp_path / "logs"))
    # An incomplete check still emits JSON but signals incompleteness via exit code.
    data = _invoke_json(
        check_command, [spec_file, "--json"], expected_exit_code=EXIT_INCOMPLETE
    )

    assert data["summary"] == {"total": 1, "complete": 0, "incomplete": 1}
    assert data["unrecognized"] == []
    (task,) = data["tasks"]
    assert task["name"].endswith("noop.py@noop")
    assert task["log_file"] is None
    assert task["samples"] == 0
    assert task["total_samples"] == _NOOP_SAMPLES
    assert task["complete"] is False


def test_check_json_with_completed_log(tmp_path: Path) -> None:
    spec_file = _write_spec(tmp_path, str(tmp_path / "logs"))
    runner = CliRunner()
    assert runner.invoke(run_command, [spec_file]).exit_code == 0

    data = _invoke_json(check_command, [spec_file, "--json"])
    assert data["summary"] == {"total": 1, "complete": 1, "incomplete": 0}
    (task,) = data["tasks"]
    assert task["log_file"] is not None
    assert task["samples"] == _NOOP_SAMPLES
    assert task["complete"] is True


def test_run_dry_run_json(tmp_path: Path) -> None:
    spec_file = _write_spec(tmp_path, str(tmp_path / "logs"))
    data = _invoke_json(run_command, [spec_file, "--dry-run", "--json"])
    assert data["summary"] == {"total": 1, "complete": 0, "incomplete": 1}
    assert data["tasks"][0]["name"].endswith("noop.py@noop")


def test_json_stdout_not_corrupted_by_task_print(tmp_path: Path) -> None:
    spec_file = _write_spec(
        tmp_path, str(tmp_path / "logs"), task=f"{_NOOP_PATH}@noisy_stdout"
    )
    result = CliRunner().invoke(
        run_command, [spec_file, "--dry-run", "--json"], catch_exceptions=False
    )
    assert result.exit_code == 0, result.output
    # The task's stdout print must not corrupt the JSON payload on stdout; it is
    # redirected to stderr instead.
    assert "noisy-stdout-marker" not in result.stdout
    data = json.loads(result.stdout)
    assert data["tasks"][0]["name"].endswith("noop.py@noisy_stdout")
    assert "noisy-stdout-marker" in result.stderr
    assert not list(Path(tmp_path / "logs").glob("*.eval"))


def test_run_json_requires_dry_run(tmp_path: Path) -> None:
    spec_file = _write_spec(tmp_path, str(tmp_path / "logs"))
    result = CliRunner().invoke(run_command, [spec_file, "--json"])
    assert result.exit_code != 0
    assert "--json is only supported with --dry-run" in result.output


def _mock_venv_json_result(
    mock_venv_subprocess: MockVenvSubprocess,
    json_result: dict[str, Any],
    *,
    ok: bool = True,
) -> None:
    # Make the fake venv child write a --json result file the parent will emit.
    def write_result() -> None:
        env = mock_venv_subprocess.popen.call_args.kwargs.get("env") or {}
        result_path = env.get(RUN_RESULT_FILE_ENV)
        if result_path:
            Path(result_path).write_text(json.dumps({"ok": ok, "json": json_result}))

    mock_venv_subprocess.popen.return_value.wait.side_effect = write_result


def test_check_json_venv(
    tmp_path: Path, mock_venv_subprocess: MockVenvSubprocess
) -> None:
    spec_file = _write_spec(tmp_path, str(tmp_path / "logs"))
    payload = {"log_dir": str(tmp_path / "logs"), "tasks": [], "summary": {}}
    _mock_venv_json_result(mock_venv_subprocess, payload, ok=True)

    data = _invoke_json(check_command, [spec_file, "--json", "--venv"])

    assert data == payload
    child_args = mock_venv_subprocess.popen.call_args.args[0]
    assert "check" in child_args
    assert "--json" in child_args


def test_check_json_venv_incomplete_exit_code(
    tmp_path: Path, mock_venv_subprocess: MockVenvSubprocess
) -> None:
    spec_file = _write_spec(tmp_path, str(tmp_path / "logs"))
    _mock_venv_json_result(mock_venv_subprocess, {"tasks": []}, ok=False)

    _invoke_json(
        check_command,
        [spec_file, "--json", "--venv"],
        expected_exit_code=EXIT_INCOMPLETE,
    )


def test_run_dry_run_json_venv(
    tmp_path: Path, mock_venv_subprocess: MockVenvSubprocess
) -> None:
    spec_file = _write_spec(tmp_path, str(tmp_path / "logs"))
    payload = {"log_dir": str(tmp_path / "logs"), "tasks": [], "summary": {}}
    _mock_venv_json_result(mock_venv_subprocess, payload)

    data = _invoke_json(run_command, [spec_file, "--dry-run", "--json", "--venv"])

    assert data == payload
    child_args = mock_venv_subprocess.popen.call_args.args[0]
    assert "run" in child_args
    assert "--dry-run" in child_args
    assert "--json" in child_args


def test_store_info_json(tmp_path: Path) -> None:
    runner = CliRunner()
    runner.invoke(store_command, ["import", _STORE_LOG_DIR, "--log-level", "error"])
    data = _invoke_json(store_command, ["info", "--json"])
    assert data["logs"] == 2
    assert data["log_dirs"] == 1
    assert data["version"] == "0.2.0"
    assert data["path"]


def test_store_info_json_empty() -> None:
    data = _invoke_json(store_command, ["info", "--json"])
    assert data is None


def test_store_list_json(tmp_path: Path) -> None:
    runner = CliRunner()
    runner.invoke(store_command, ["import", _STORE_LOG_DIR, "--log-level", "error"])
    data = _invoke_json(store_command, ["list", "--json"])
    assert len(data["logs"]) == 2
    assert all(log.endswith(".eval") for log in data["logs"])
    assert data["logs"] == sorted(data["logs"])


def test_list_log_json() -> None:
    data = _invoke_json(list_command, ["log", _STORE_LOG_DIR, "--json", "--no-page"])
    assert len(data["logs"]) == 2
    log = data["logs"][0]
    assert log["task"] == "inspect_evals/gpqa_diamond"
    assert log["status"] == "success"
    assert log["samples"] == log["total_samples"]
    assert log["log_file"].endswith(".eval")
