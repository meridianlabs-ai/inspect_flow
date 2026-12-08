import os
import subprocess
import warnings
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

import pytest
from inspect_ai.agent import Agent, AgentState, agent
from inspect_ai.log import read_eval_log
from inspect_ai.model import GenerateConfig, Model, get_model
from inspect_ai.tool import Tool, tool
from inspect_flow._api import api as api_module
from inspect_flow._launcher.launch import CheckLaunchResult
from inspect_flow._runner.run import LaunchResult
from inspect_flow._types.flow_types import (
    FlowAgent,
    FlowDefaults,
    FlowExtraArgs,
    FlowFactory,
    FlowModel,
    FlowSpec,
    FlowTask,
    not_given,
)
from inspect_flow._util.data import LAST_LOG_DIR_KEY, read_data
from inspect_flow.api import RunResult, check, config, init, load_spec, run, store_get

from tests.test_helpers.config_helpers import validate_config

_LOCAL_EVAL = "tests/local_eval/src/local_eval/noop.py"
_TASK = f"{_LOCAL_EVAL}@noop"


@pytest.fixture(autouse=True)
def reset_initialized() -> None:
    """Reset the _initialized flag so _ensure_init fires each test."""
    api_module._initialized = False


def test_258_run_includes() -> None:
    spec = FlowSpec(
        includes=["defaults_flow.py"],
        log_dir="logs",
        log_dir_create_unique=False,
        tasks=[
            "local_eval/noop",
            FlowTask(name="local_eval/noop", model="{defaults[model][name]}"),
        ],
    )
    with patch("inspect_flow._api.api.launch") as mock_launch:
        mock_launch.return_value = LaunchResult(success=True, logs=[])
        run(spec=spec, base_dir="./tests/config/")
    mock_launch.assert_called_once()
    launch_spec = mock_launch.mock_calls[0].kwargs["spec"]
    assert launch_spec.includes == not_given
    validate_config(launch_spec, "run_includes.yaml")


def test_config() -> None:
    spec = FlowSpec(
        tasks=[
            "local_eval/noop",
        ],
    )
    dump = config(spec=spec, base_dir="./tests/config/")
    expected_dump = """tasks:
- name: local_eval/noop
"""
    assert dump == expected_dump


def test_ensure_init_loads_dotenv_from_base_dir(tmp_path: Path) -> None:
    """When init() is not called explicitly, _ensure_init should load .env from base_dir."""
    os.environ.pop("TEST_ENV_VAR", None)
    spec = FlowSpec(log_dir=str(tmp_path / "logs"), tasks=["local_eval/noop"])
    with patch("inspect_flow._api.api.launch") as mock_launch:
        mock_launch.return_value = LaunchResult(success=True, logs=[])
        run(spec=spec, base_dir="./tests/config/")
    assert os.environ.get("TEST_ENV_VAR") == "test_value"
    del os.environ["TEST_ENV_VAR"]


def test_ensure_init_loads_dotenv_from_file() -> None:
    """When init() is not called explicitly, _ensure_init should load .env from spec file dir."""
    os.environ.pop("TEST_ENV_VAR", None)
    load_spec(file="./tests/config/mock_flow.py")
    assert os.environ.get("TEST_ENV_VAR") == "test_value"
    del os.environ["TEST_ENV_VAR"]


def test_init_s3_dotenv_falls_back_to_cwd() -> None:
    """S3 base_dir is non-local, so init falls back to loading .env from cwd."""
    with patch("inspect_flow._api.api.load_dotenv") as mock_load:
        init(dotenv_base_dir="s3://bucket/path")
    mock_load.assert_called_once()


def test_store_get_raises_when_no_store(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Could not open store"):
        store_get(store=str(tmp_path / "nonexistent"), create=False)


def test_resume(tmp_path: Path) -> None:
    log_dir = str(tmp_path / "logs")
    spec = FlowSpec(
        log_dir=log_dir,
        store="none",
        tasks=["local_eval/noop"],
    )

    with (
        patch("inspect_flow._launcher.inproc.run_eval_set") as mock_run_eval_set,
        patch("subprocess.run") as mock_subprocess,
    ):
        mock_run_eval_set.return_value = LaunchResult(success=True, logs=[])
        mock_subprocess.return_value = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=""
        )

        # First run saves log_dir
        run(spec=spec, base_dir="./tests/config/")
        first_log_dir = mock_run_eval_set.call_args.args[0].log_dir

        # Second run with resume reuses the same log_dir
        resume_spec = FlowSpec(
            log_dir="should_be_overridden",
            store="none",
            tasks=["local_eval/noop"],
        )
        run(spec=resume_spec, base_dir="./tests/config/", resume=True)
        resumed_log_dir = mock_run_eval_set.call_args.args[0].log_dir

    assert resumed_log_dir == first_log_dir
    assert read_data(LAST_LOG_DIR_KEY) == first_log_dir


def test_resume_ignores_log_dir_create_unique(tmp_path: Path) -> None:
    log_dir = str(tmp_path / "logs")
    spec = FlowSpec(
        log_dir=log_dir,
        log_dir_create_unique=True,
        store="none",
        tasks=["local_eval/noop"],
    )

    with (
        patch("inspect_flow._launcher.inproc.run_eval_set") as mock_run_eval_set,
        patch("subprocess.run") as mock_subprocess,
    ):
        mock_run_eval_set.return_value = LaunchResult(success=True, logs=[])
        mock_subprocess.return_value = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=""
        )

        # First run with log_dir_create_unique creates a timestamped subdir
        run(spec=spec, base_dir="./tests/config/")
        first_log_dir = mock_run_eval_set.call_args.args[0].log_dir

        # Second run with resume should reuse the exact same log_dir,
        # even when log_dir_create_unique is set on the spec
        resume_spec = FlowSpec(
            log_dir="should_be_overridden",
            log_dir_create_unique=True,
            store="none",
            tasks=["local_eval/noop"],
        )
        run(spec=resume_spec, base_dir="./tests/config/", resume=True)
        resumed_log_dir = mock_run_eval_set.call_args.args[0].log_dir

    assert resumed_log_dir == first_log_dir


def test_run_returns_result(tmp_path: Path) -> None:
    log_dir = str(tmp_path / "logs")
    spec = FlowSpec(
        log_dir=log_dir,
        store="none",
        tasks=[FlowTask(name=_TASK, model="mockllm/mock-llm")],
    )

    result = run(spec=spec, base_dir=".")

    assert isinstance(result, RunResult)
    assert result.success
    assert len(result.logs) == 1
    assert result.logs[0].status == "success"
    assert Path(result.log_dir).is_absolute()
    assert Path(result.log_dir).name == "logs"


@tool
def credentialed_tool(model: Model) -> Tool:
    async def execute() -> str:
        """Ask the model."""
        return (await model.generate("hello")).completion

    return execute


@agent
def credentialed_agent(model: Model, tools: list[Tool]) -> Agent:
    async def execute(state: AgentState) -> AgentState:
        await model.generate("hello")
        for t in tools:
            await t()
        return state

    return execute


def test_inproc_run_with_credentialed_model_keeps_credentials_off_disk(
    tmp_path: Path,
) -> None:
    model = get_model(
        "mockllm/model",
        base_url="https://user:pass@example.com/v1",
        config=GenerateConfig(extra_headers={"Authorization": "Bearer secret"}),
        auth_token="secret",
    )
    log_dir = tmp_path / "logs"
    spec = FlowSpec(
        log_dir=str(log_dir),
        store="none",
        tasks=[
            FlowTask(
                name=_TASK,
                model=model,
                solver=FlowAgent(
                    name="credentialed_agent",
                    args={"model": model, "tools": [credentialed_tool(model)]},
                ),
            )
        ],
    )

    result = run(spec=spec, base_dir=".")

    assert result.success
    assert result.logs[0].status == "success"
    flow_yaml = (log_dir / "flow.yaml").read_text()
    assert "credentialed_agent" in flow_yaml
    assert "secret" not in flow_yaml
    assert "user:pass" not in flow_yaml
    shown = config(spec)
    assert "credentialed_agent" in shown
    assert "secret" not in shown
    assert "user:pass" not in shown


def test_inproc_run_with_credentialed_flow_model_keeps_credentials_off_disk(
    tmp_path: Path,
) -> None:
    model = FlowModel(
        name="mockllm/model",
        api_key="secret-key",
        base_url="https://user:secret-pass@example.com/v1",
        model_args={"auth_token": "secret-token"},
        config=GenerateConfig(extra_headers={"Authorization": "Bearer secret-header"}),
    )
    log_dir = tmp_path / "logs"
    spec = FlowSpec(
        log_dir=str(log_dir),
        store="none",
        defaults=FlowDefaults(
            config=GenerateConfig(extra_headers={"X-Api-Key": "secret-default"}),
            task=FlowTask(extra_args=FlowExtraArgs(model={"token": "secret-extra"})),
        ),
        tasks=[
            FlowTask(name=_TASK, model=model),
            FlowTask(
                name=_TASK,
                model=FlowModel(
                    factory=FlowFactory("mockllm/model", auth_token="secret-factory")
                ),
                model_roles={
                    "grader": FlowModel(
                        factory=FlowFactory("mockllm/model", auth_token="secret-role")
                    )
                },
            ),
            # a callable factory takes the base URL as an arg
            FlowTask(
                name=_TASK,
                model=FlowModel(
                    factory=FlowFactory(
                        get_model,
                        model="mockllm/model",
                        base_url="https://u:secret-factory-url@factory.example.com",
                    )
                ),
                model_roles={
                    "judge": FlowModel(
                        factory=get_model,
                        model_args={
                            "model": "mockllm/model",
                            "base_url": "https://u:secret-role-url@role.example.com",
                        },
                    ),
                    "graders": [
                        FlowModel(
                            factory=FlowFactory(
                                get_model,
                                model="mockllm/model",
                                base_url="https://u:secret-list@list.example.com",
                            )
                        )
                    ],
                },
            ),
        ],
    )

    result = run(spec=spec, base_dir=".")

    assert result.success
    for written in [(log_dir / "flow.yaml").read_text(), config(spec), str(spec)]:
        assert "<redacted>" in written
        assert "secret" not in written


def test_inproc_run_redacts_credentials_in_non_dict_mappings(
    tmp_path: Path,
) -> None:
    # assignment skips validation, so the mappings are not turned into dicts
    model = FlowModel(name="mockllm/model")
    model.model_args = MappingProxyType(
        {"auth_token": "secret-token", "options": MappingProxyType({"key": "secret"})}
    )
    role = FlowModel(
        factory=FlowFactory(
            "mockllm/model", options=MappingProxyType({"token": "secret-role"})
        )
    )
    log_dir = tmp_path / "logs"
    spec = FlowSpec(
        log_dir=str(log_dir),
        store="none",
        tasks=[
            FlowTask(
                name=f"{_LOCAL_EVAL}@model_credentials_task",
                model=model,
                model_roles={"grader": role},
            )
        ],
    )

    result = run(spec=spec, base_dir=".")

    assert result.success
    samples = read_eval_log(result.logs[0].location).samples
    assert samples and samples[0].store["received"][2] == "secret-token"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        written = [(log_dir / "flow.yaml").read_text(), config(spec), str(spec)]
    for text in written:
        assert "<redacted>" in text
        assert "secret" not in text


def test_run_dry_run_returns_result(tmp_path: Path) -> None:
    log_dir = str(tmp_path / "logs")
    spec = FlowSpec(
        log_dir=log_dir,
        store="none",
        tasks=[FlowTask(name=_TASK, model="mockllm/mock-llm")],
    )

    result = run(spec=spec, base_dir=".", dry_run=True)

    assert isinstance(result, RunResult)
    assert not result.success
    assert result.logs == []
    assert Path(result.log_dir).is_absolute()
    assert Path(result.log_dir).name == "logs"


def test_check_disables_log_dir_create_unique(tmp_path: Path) -> None:
    spec = FlowSpec(
        log_dir=str(tmp_path / "logs"),
        log_dir_create_unique=True,
        store="none",
        tasks=["local_eval/noop"],
    )

    with patch("inspect_flow._api.api.launch_check") as mock_check:
        mock_check.return_value = CheckLaunchResult(is_complete=True, find_result=None)
        check(spec=spec, base_dir="./tests/config/")
        checked_spec = mock_check.call_args.kwargs["spec"]

    assert not checked_spec.log_dir_create_unique
