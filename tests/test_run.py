import json
import logging
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import yaml
from botocore.client import BaseClient
from inspect_ai import ScannerConfig, Task, eval_set
from inspect_ai._util.error import PrerequisiteError
from inspect_ai._util.logger import LogHandler, LogHandlerVar, _logHandler
from inspect_ai.agent import Agent
from inspect_ai.approval._policy import ApprovalPolicyConfig, ApproverPolicyConfig
from inspect_ai.log import EEEOptions
from inspect_ai.model import GenerateConfig, Model, ModelName, ModelOutput
from inspect_ai.review._policy import ReviewerPolicyConfig, ReviewPolicyConfig
from inspect_ai.scorer import Score, Scorer, Target, accuracy, scorer
from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.util import SandboxEnvironmentSpec
from inspect_flow import (
    FlowAgent,
    FlowDefaults,
    FlowModel,
    FlowOptions,
    FlowSolver,
    FlowSpec,
    FlowStoreConfig,
    FlowTask,
    models_matrix,
    solvers_matrix,
    tasks_matrix,
)
from inspect_flow._config.write import config_to_yaml
from inspect_flow._runner.run import _min_inspect_ai_version, run_eval_set
from inspect_flow._store.store import delete_store, store_factory
from inspect_flow._types.flow_types import FlowScorer, not_given
from inspect_flow._util.error import FlowHandledError
from inspect_flow._util.logging import (
    get_last_log_level,
    init_flow_logging,
    update_log_level,
)
from inspect_flow.api import check, dump_spec, load_spec_data
from inspect_scout import ScannerSpec
from local_eval.my_scanners import keyword_scanner
from packaging.version import Version
from pydantic import ValidationError
from rich.console import Console

from .test_helpers.log_helpers import init_test_logs, init_test_store, verify_test_logs

task_dir = "tests/local_eval/src/local_eval"
task_file = task_dir + "/noop.py"


def test_task_with_get_model(mock_eval_set: MagicMock) -> None:
    log_dir = init_test_logs()
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=log_dir,
                tasks=[
                    FlowTask(
                        name=task_file + "@task_with_get_model",
                        model=FlowModel(name="mockllm/mock-llm"),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    # verify default values
    assert call_args.kwargs["retry_on_error"] == 3
    assert call_args.kwargs["incomplete_action"] == "retry"
    assert call_args.kwargs["max_tasks"] == 10


def test_log_dir_sibling_of_cwd_is_not_made_relative(
    mock_eval_set: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # log_dir "<dir>/proj-logs" is not inside cwd "<dir>/proj", so eval_set must
    # get it unchanged rather than "logs" (which would resolve to "<dir>/proj/logs").
    task_path = str(Path(task_file).resolve())
    cwd = tmp_path / "proj"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    log_dir = Path.cwd().as_posix() + "-logs"
    run_eval_set(
        spec=FlowSpec(
            log_dir=log_dir,
            tasks=[FlowTask(name=task_path + "@noop", model="mockllm/mock-llm")],
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    assert mock_eval_set.call_args.kwargs["log_dir"] == log_dir


def test_task_with_two_models() -> None:
    # This test verifies that the tasks have distinct identifiers and eval_set runs correctly
    # So can not use a mock
    log_dir = init_test_logs()

    spec = FlowSpec(
        log_dir=log_dir,
        tasks=tasks_matrix(
            task=task_file + "@noop",
            model=[
                FlowModel(name="mockllm/mock-llm1"),
                FlowModel(name="mockllm/mock-llm2"),
            ],
        ),
    )
    run_eval_set(spec=(spec), base_dir=".")

    verify_test_logs(spec, log_dir)


def test_default_model(
    monkeypatch: pytest.MonkeyPatch, recording_console: Console
) -> None:
    monkeypatch.setenv("INSPECT_EVAL_MODEL", "mockllm/mock-llm")
    log_dir = init_test_logs()
    spec = FlowSpec(
        log_dir=log_dir,
        tasks=[FlowTask(name=task_file + "@noop")],
    )
    run_eval_set(spec=spec, base_dir=".")
    verify_test_logs(spec, log_dir)
    assert "ERROR" not in recording_console.export_text()


def test_spec_log_level_applied_to_eval_set(recording_console: Console) -> None:
    # Get the handler set up by the autouse init_log_handler fixture. Putting it in
    # _logHandler simulates CLI usage, where a second init_logger call (from eval_set)
    # is a no-op because the handler is already set.
    root_rich_handlers = [
        h for h in logging.getLogger().handlers if isinstance(h, LogHandler)
    ]
    assert root_rich_handlers, "init_log_handler autouse fixture must set up a handler"
    flow_handler = root_rich_handlers[0]

    saved = _logHandler["handler"]
    saved_log_level = get_last_log_level()
    _logHandler["handler"] = flow_handler
    try:
        log_dir = init_test_logs()
        spec = FlowSpec(
            log_dir=log_dir,
            tasks=[
                FlowTask(
                    name=task_file + "@debug_logging_task",
                    model=FlowModel(name="mockllm/model"),
                )
            ],
            options=FlowOptions(log_level="debug"),
        )
        run_eval_set(spec=spec, base_dir=".")
        assert "flow-spec-log-level-debug-marker" in recording_console.export_text()
    finally:
        _logHandler["handler"] = saved
        update_log_level(saved_log_level)


def test_model_generate_config(mock_eval_set: MagicMock) -> None:
    log_dir = init_test_logs()
    system_message = "Test System Message"
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=log_dir,
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        model=FlowModel(
                            name="mockllm/mock-llm",
                            config=GenerateConfig(system_message=system_message),
                        ),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)
    config = tasks_arg[0].model.config
    assert config.system_message == system_message


def test_task_model(mock_eval_set: MagicMock) -> None:
    log_dir = init_test_logs()
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=log_dir,
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        model=FlowModel(name="mockllm/mock-llm"),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)
    assert tasks_arg[0].model.name == "mock-llm"


def test_write_config(mock_eval_set: MagicMock) -> None:
    log_dir = init_test_logs()

    spec = FlowSpec(
        store=None,
        log_dir=log_dir,
        tasks=[
            FlowTask(
                name=task_file + "@noop",
                model=FlowModel(name="mockllm/mock-llm"),
            )
        ],
    )
    run_eval_set(spec=spec, base_dir=".")

    mock_eval_set.assert_called_once()

    config_file = Path(log_dir) / "flow.yaml"
    assert config_file.exists()

    # Read the file, parse the yaml, and convert to FlowSpec
    with open(config_file, "r") as f:
        data = yaml.safe_load(f)
        loaded_spec = FlowSpec.model_validate(data, extra="forbid")
        assert (
            loaded_spec.python_version
            == f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        )
        loaded_spec.python_version = not_given
        assert loaded_spec == spec


def test_matrix_args(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                tasks=tasks_matrix(
                    task=FlowTask(
                        name=task_file + "@task_with_params",
                        model=FlowModel(name="mockllm/mock-llm"),
                    ),
                    args=[{"subset": "original"}, {"subset": "contrast"}],
                ),
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 2
    assert tasks_arg[0].metadata["subset"] == "original"
    assert tasks_arg[1].metadata["subset"] == "contrast"


def test_matrix_model_roles(mock_eval_set: MagicMock) -> None:
    system_message = "mock system message"
    model_roles1 = {
        "mark": "mockllm/mock-mark1",
        "conartist": "mockllm/mock-conartist1",
    }
    model_roles2 = {
        "mark": "mockllm/mock-mark2",
        "conartist": FlowModel(
            name="mockllm/mock-conartist2",
            config=GenerateConfig(system_message=system_message),
        ),
    }
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                tasks=tasks_matrix(
                    task=FlowTask(
                        name=task_file + "@task_with_model_roles",
                        model=FlowModel(name="mockllm/mock-llm"),
                    ),
                    model_roles=[model_roles1, model_roles2],
                ),
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 2
    assert tasks_arg[0].model_roles["mark"].name == "mock-mark1"
    assert tasks_arg[0].model_roles["conartist"].name == "mock-conartist1"
    assert tasks_arg[1].model_roles["mark"].name == "mock-mark2"
    assert tasks_arg[1].model_roles["conartist"].name == "mock-conartist2"
    assert tasks_arg[1].model_roles["conartist"].config.system_message == system_message


def test_matrix_solvers(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                tasks=tasks_matrix(
                    task=FlowTask(
                        name=task_file + "@noop",
                        model=FlowModel(name="mockllm/mock-llm"),
                    ),
                    solver=[
                        *solvers_matrix(
                            solver="inspect_ai/system_message",
                            args=[
                                {"template": "test system message"},
                                {"template": "another test system message"},
                            ],
                        ),
                        [
                            FlowSolver(
                                name="inspect_ai/system_message",
                                args={"template": "test system message"},
                            ),
                            FlowSolver(name="inspect_ai/generate"),
                        ],
                        FlowAgent(name="inspect_ai/react"),
                    ],
                ),
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 4
    # solvers are functions, so not simple to verify


def test_sample_id(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=FlowSpec(
            log_dir=init_test_logs(),
            tasks=[FlowTask(name=task_file + "@noop", sample_id=1)],
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert len(tasks_arg[0].dataset.samples) == 1
    assert tasks_arg[0].dataset.samples[0].id == 1


def test_all_tasks_in_file(mock_eval_set: MagicMock) -> None:
    file = task_dir + "/three_tasks.py"
    run_eval_set(
        spec=FlowSpec(
            log_dir=init_test_logs(),
            tasks=[file],
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 3
    assert tasks_arg[0].name == "noop1"
    assert tasks_arg[1].name == "noop2"
    assert tasks_arg[2].name == "noop3"


def test_config_generate_config(mock_eval_set: MagicMock) -> None:
    config_system_message = "Config System Message"
    task_system_message = "Task System Message"
    model_system_message = "Model System Message"
    config_temperature = 0.0
    task_temperature = 0.2
    config_max_tokens = 100

    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    config=GenerateConfig(
                        system_message=config_system_message,
                        temperature=config_temperature,
                        max_tokens=config_max_tokens,
                    ),
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        config=GenerateConfig(
                            system_message=task_system_message,
                            temperature=task_temperature,
                        ),
                        model=FlowModel(
                            name="mockllm/mock-llm",
                            config=GenerateConfig(system_message=model_system_message),
                        ),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)

    task_config = tasks_arg[0].config
    assert task_config.system_message == model_system_message
    assert task_config.temperature == task_temperature
    assert task_config.max_tokens == config_max_tokens

    model_config = tasks_arg[0].model.config
    assert model_config.system_message == model_system_message
    assert model_config.temperature is None
    assert model_config.max_tokens is None


def test_config_model_overrides(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    config=GenerateConfig(
                        system_message="Global Default",
                    ),
                    model=FlowModel(
                        config=GenerateConfig(system_message="Model Default")
                    ),
                    model_prefix={
                        "mockllm/": FlowModel(
                            config=GenerateConfig(system_message="Model Prefix Default")
                        )
                    },
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        config=GenerateConfig(
                            system_message="Task",
                        ),
                        model=FlowModel(
                            name="mockllm/mock-llm",
                            config=GenerateConfig(system_message="Model"),
                        ),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)

    task_config = tasks_arg[0].config
    assert task_config.system_message == "Model"

    model_config = tasks_arg[0].model.config
    assert model_config.system_message == "Model"


def test_config_model_prefix_default_overrides(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    config=GenerateConfig(
                        system_message="Global Default",
                    ),
                    model=FlowModel(
                        config=GenerateConfig(system_message="Model Default")
                    ),
                    model_prefix={
                        "mockllm/": FlowModel(
                            config=GenerateConfig(system_message="Model Prefix Default")
                        )
                    },
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        config=GenerateConfig(
                            system_message="Task",
                        ),
                        model=FlowModel(
                            name="mockllm/mock-llm",
                        ),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)

    task_config = tasks_arg[0].config
    assert task_config.system_message == "Model Prefix Default"

    model_config = tasks_arg[0].model.config
    assert model_config.system_message == "Model Prefix Default"


def test_config_model_default_overrides(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    config=GenerateConfig(
                        system_message="Global Default",
                    ),
                    model=FlowModel(
                        config=GenerateConfig(system_message="Model Default")
                    ),
                    model_prefix={
                        "NOMATCH/": FlowModel(
                            config=GenerateConfig(system_message="Model Prefix Default")
                        )
                    },
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        config=GenerateConfig(
                            system_message="Task",
                        ),
                        model=FlowModel(
                            name="mockllm/mock-llm",
                        ),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)

    task_config = tasks_arg[0].config
    assert task_config.system_message == "Model Default"

    model_config = tasks_arg[0].model.config
    assert model_config.system_message == "Model Default"


def test_config_model_prefixes(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    model_prefix={
                        "mockllm/": FlowModel(
                            config=GenerateConfig(
                                system_message="Model Provider Prefix Default"
                            )
                        ),
                        "mockllm/mock-": FlowModel(
                            config=GenerateConfig(
                                system_message="Model Class Prefix Default"
                            )
                        ),
                    },
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        model=FlowModel(
                            name="mockllm/mock-llm",
                        ),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)

    task_config = tasks_arg[0].config
    assert task_config.system_message == "Model Class Prefix Default"

    model_config = tasks_arg[0].model.config
    assert model_config.system_message == "Model Class Prefix Default"


def test_config_model_defaults_merged_by_field(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    model=FlowModel(config=GenerateConfig(max_tokens=50)),
                    model_prefix={
                        "mockllm/": FlowModel(
                            config=GenerateConfig(max_connections=20, seed=1)
                        ),
                        "mockllm/mock-": FlowModel(
                            config=GenerateConfig(max_connections=30)
                        ),
                    },
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        config=GenerateConfig(
                            max_connections=5, seed=2, max_tokens=10, top_p=0.9
                        ),
                        model=FlowModel(
                            name="mockllm/mock-llm",
                            config=GenerateConfig(temperature=1.0),
                        ),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    tasks_arg = mock_eval_set.call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)

    for config in (tasks_arg[0].config, tasks_arg[0].model.config):
        assert config.temperature == 1.0
        assert config.max_connections == 30
        assert config.seed == 1
        assert config.max_tokens == 50
    assert tasks_arg[0].config.top_p == 0.9


def test_task_defaults(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    task=FlowTask(model="mockllm/mock-llm"),
                    task_prefix={task_file: FlowTask(args={"subset": "original"})},
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@task_with_params",
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)
    assert tasks_arg[0].model.name == "mock-llm"
    assert tasks_arg[0].metadata["subset"] == "original"


def test_task_config_defaults_merged_by_field(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    task=FlowTask(config=GenerateConfig(max_tokens=50)),
                    task_prefix={
                        task_file: FlowTask(
                            config=GenerateConfig(max_connections=20, seed=1)
                        ),
                        task_file + "@": FlowTask(
                            config=GenerateConfig(max_connections=30)
                        ),
                    },
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        model="mockllm/mock-llm",
                        config=GenerateConfig(temperature=1.0),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    tasks_arg = mock_eval_set.call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    config = tasks_arg[0].config
    assert config.temperature == 1.0
    assert config.max_connections == 30
    assert config.seed == 1
    assert config.max_tokens == 50


def test_task_not_given(mock_eval_set: MagicMock) -> None:
    config = FlowSpec(
        log_dir=init_test_logs(),
        tasks=[
            FlowTask(
                name=task_file + "@task_with_params",
                metadata=not_given,
            )
        ],
    )
    dump = config_to_yaml(config)
    spec = FlowSpec.model_validate(yaml.safe_load(dump), extra="forbid")

    run_eval_set(
        spec=spec,
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert tasks_arg[0].metadata["subset"] == "original"

    mock_eval_set.reset_mock()

    config = FlowSpec(
        log_dir=init_test_logs(),
        tasks=[
            FlowTask(
                name=task_file + "@task_with_params",
                metadata=None,
            )
        ],
    )
    dump = config_to_yaml(config)
    spec = FlowSpec.model_validate(yaml.safe_load(dump), extra="forbid")

    run_eval_set(
        spec=spec,
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert tasks_arg[0].metadata is None


def test_solver_defaults(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    solver=FlowSolver(args={"template": "Default"}),
                    solver_prefix={
                        "inspect_ai": FlowSolver(args={"template": "Prefix"})
                    },
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        model="mockllm/mock-llm",
                        solver="inspect_ai/system_message",
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].solver, Solver)


def test_agent_defaults(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                defaults=FlowDefaults(
                    agent=FlowAgent(args={"description": "Default Description"}),
                    solver_prefix={
                        "inspect_ai": FlowSolver(args={"prompt": "Prefix Prompt"})
                    },
                ),
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        model="mockllm/mock-llm",
                        solver=FlowAgent(name="inspect_ai/react"),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].solver, Agent)
    # TODO:ransom this doesn't test the args - probably need to write an agent to do that


def test_dry_run(mock_eval_set: MagicMock) -> None:
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=init_test_logs(),
                tasks=[
                    FlowTask(
                        name=task_file + "@task_with_get_model",
                        model=FlowModel(name="mockllm/mock-llm"),
                    )
                ],
            )
        ),
        base_dir=".",
        dry_run=True,
    )

    mock_eval_set.assert_not_called()


def test_task_with_two_model_configs() -> None:
    # This test verifies that the tasks have distinct identifiers and eval_set runs correctly
    # So can not use a mock
    log_dir = init_test_logs()

    config = FlowSpec(
        log_dir=log_dir,
        tasks=tasks_matrix(
            task=[FlowTask(name=task_file + "@noop")],
            model=models_matrix(
                model="mockllm/mock-llm1",
                config=[
                    GenerateConfig(temperature=0),
                    GenerateConfig(temperature=0.5),
                ],
            ),
        ),
    )
    run_eval_set(spec=(config), base_dir=".")

    verify_test_logs(config, log_dir)


def test_task_with_two_solvers() -> None:
    # This test verifies that the tasks have distinct identifiers and eval_set runs correctly
    # So can not use a mock
    log_dir = init_test_logs()

    config = FlowSpec(
        log_dir=log_dir,
        tasks=tasks_matrix(
            task=FlowTask(name=task_file + "@noop", model="mockllm/mock-llm"),
            solver=[
                *solvers_matrix(
                    solver="inspect_ai/system_message",
                    args=[
                        {"template": "test system message"},
                        {"template": "another test system message"},
                    ],
                ),
                [
                    FlowSolver(
                        name="inspect_ai/system_message",
                        args={"template": "another test system message"},
                    ),
                    FlowSolver(name="inspect_ai/generate"),
                ],
            ],
        ),
    )
    run_eval_set(spec=(config), base_dir=".")

    verify_test_logs(config, log_dir)


def test_default_model_roles(mock_eval_set: MagicMock) -> None:
    default_model_roles = {"grader": "mockllm/default-grader"}
    task_model_roles = {"mark": "mockllm/mark"}
    log_dir = init_test_logs()
    config = FlowSpec(
        log_dir=log_dir,
        defaults=FlowDefaults(
            task=FlowTask(model_roles=default_model_roles),
        ),
        tasks=[
            task_file + "@noop",
            FlowTask(
                name=task_file + "@noop",
                model_roles=task_model_roles,
            ),
        ],
    )

    run_eval_set(spec=(config), base_dir=".")

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 2
    assert isinstance(tasks_arg[0], Task)
    assert tasks_arg[0].model_roles.keys() == default_model_roles.keys()
    assert tasks_arg[1].model_roles.keys() == task_model_roles.keys()


def test_list_valued_model_roles(mock_eval_set: MagicMock) -> None:
    spec = FlowSpec(
        log_dir=init_test_logs(),
        defaults=FlowDefaults(
            model_prefix={
                "mockllm/": FlowModel(
                    config=GenerateConfig(system_message="Prefix Default")
                )
            },
        ),
        tasks=[
            FlowTask(
                name=task_file + "@task_with_model_roles",
                model=FlowModel(name="mockllm/mock-llm"),
                model_roles={
                    "mark": [
                        "mockllm/mock-mark1",
                        FlowModel(name="mockllm/mock-mark2"),
                    ],
                    "conartist": ["mockllm/mock-conartist"],
                },
            )
        ],
    )
    spec = load_spec_data(json.loads(json.dumps(dump_spec(spec))))

    run_eval_set(spec=spec, base_dir=".")

    mock_eval_set.assert_called_once()
    tasks_arg = mock_eval_set.call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    mark = tasks_arg[0].model_roles["mark"]
    assert [str(m) for m in mark] == ["mockllm/mock-mark1", "mockllm/mock-mark2"]
    # model defaults are applied per element, so the prefix default reaches the
    # FlowModel element inside the list
    assert mark[1].config.system_message == "Prefix Default"
    # inspect-ai collapses a single-element list to the scalar shape
    conartist = tasks_arg[0].model_roles["conartist"]
    assert isinstance(conartist, Model)
    assert str(conartist) == "mockllm/mock-conartist"


def test_logs_allow_dirty(mock_eval_set: MagicMock) -> None:
    log_dir = init_test_logs()

    config = FlowSpec(
        log_dir=log_dir,
        tasks=[
            task_file + "@noop",
        ],
    )

    run_eval_set(spec=(config), base_dir=".")

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    assert call_args.kwargs["log_dir_allow_dirty"] is None

    mock_eval_set.reset_mock()

    config.options = FlowOptions(log_dir_allow_dirty=True)
    run_eval_set(spec=(config), base_dir=".")

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    assert call_args.kwargs["log_dir_allow_dirty"] is True


def test_bundle_url_map(
    mock_eval_set: MagicMock, recording_console: Console, tmp_path: Path
) -> None:
    log_dir = init_test_logs()
    config = FlowSpec(
        log_dir=log_dir,
        options=FlowOptions(
            bundle_dir=str(tmp_path / "logs" / "bundle_test"),
            bundle_url_mappings={tmp_path.as_posix(): "http://example.com/bundle"},
        ),
        tasks=[
            task_file + "@noop",
        ],
    )

    run_eval_set(spec=(config), base_dir=".")

    mock_eval_set.assert_called_once()
    out = recording_console.export_text()
    assert "Bundle: http://example.com/bundle" in out


def test_bundle_url_map_no_change(
    mock_eval_set: MagicMock, recording_console: Console
) -> None:
    path = Path.cwd().as_posix()
    config = FlowSpec(
        log_dir=init_test_logs(),
        options=FlowOptions(
            bundle_dir=path + "logs/bundle_test",
            bundle_url_mappings={"not_there": "http://example.com/bundle"},
        ),
        tasks=[
            task_file + "@noop",
        ],
    )

    run_eval_set(spec=(config), base_dir=".")

    mock_eval_set.assert_called_once()
    out = recording_console.export_text()
    assert "Bundle:" in out


def test_217_bundle_error_message(tmp_path: Path) -> None:
    log_dir = init_test_logs()

    bundle_dir = str(tmp_path / "bundle_test")
    Path(bundle_dir).mkdir()

    config = FlowSpec(
        log_dir=log_dir,
        options=FlowOptions(bundle_dir=bundle_dir),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )

    with pytest.raises(FlowHandledError) as e:
        run_eval_set(spec=config, base_dir=".")
    assert e.value.__cause__
    assert isinstance(e.value.__cause__, PrerequisiteError)
    assert "'bundle_overwrite'" in str(e.value.__cause__.message)


def test_545_bundle_url_map_embed_viewer(
    mock_eval_set: MagicMock, recording_console: Console
) -> None:
    log_dir = init_test_logs()
    config = FlowSpec(
        log_dir=log_dir,
        options=FlowOptions(
            bundle_url_mappings={log_dir: "http://example.com/view"},
            embed_viewer=True,
        ),
        tasks=[
            task_file + "@noop",
        ],
    )

    run_eval_set(spec=(config), base_dir=".")

    mock_eval_set.assert_called_once()
    out = recording_console.export_text()
    assert "Viewer: http://example.com/view/" in out


def test_bundle_url_and_embed_viewer(
    mock_eval_set: MagicMock, recording_console: Console, tmp_path: Path
) -> None:
    log_dir = init_test_logs()
    bundle_dir = str(tmp_path / "logs" / "bundle_test")

    config = FlowSpec(
        log_dir=log_dir,
        options=FlowOptions(
            bundle_dir=bundle_dir,
            bundle_url_mappings={
                tmp_path.as_posix(): "http://example.com/bundle",
                log_dir: "http://example.com/view",
            },
            embed_viewer=True,
        ),
        tasks=[
            task_file + "@noop",
        ],
    )

    run_eval_set(spec=(config), base_dir=".")

    mock_eval_set.assert_called_once()
    out = recording_console.export_text()
    assert "Viewer: http://example.com/view/" in out
    assert "Bundle: http://example.com/bundle" in out


def test_prerequisite_error() -> None:
    log_dir = init_test_logs()

    config = FlowSpec(
        log_dir=log_dir,
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )

    run_eval_set(spec=(config), base_dir=".")

    config.options = FlowOptions(eval_set_id="different_id")

    with pytest.raises(FlowHandledError) as e:
        run_eval_set(spec=(config), base_dir=".")
    assert e.value.__cause__
    assert isinstance(e.value.__cause__, PrerequisiteError)
    assert (
        "The eval set ID 'different_id' is not the same as the existing eval set ID"
        in str(e.value.__cause__.message)
    )
    assert "overwrite" not in str(e.value.__cause__.message)


@solver
def fail_solver() -> Solver:
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        raise RuntimeError("Intentional Task Failure")

    return solve


def test_task_failure() -> None:
    log_dir = init_test_logs()

    spec = FlowSpec(
        log_dir=log_dir,
        options=FlowOptions(retry_attempts=0),
        tasks=[FlowTask(name=task_file + "@noop", solver="fail_solver")],
    )
    result = run_eval_set(spec=spec, base_dir=".")
    assert result.success is False


def test_eval_set_args(mock_eval_set: MagicMock) -> None:
    spec = FlowSpec(
        log_dir=init_test_logs(),
        options=FlowOptions(
            retry_attempts=7,
            retry_wait=0.5,
            retry_connections=0.75,
            retry_cleanup=True,
            sandbox=SandboxEnvironmentSpec("docker"),
            sandbox_cleanup=False,
            tags=["test", "test_project"],
            metadata={"project": "test_project"},
            trace=True,
            display="rich",
            approval=ApprovalPolicyConfig(
                approvers=[
                    ApproverPolicyConfig(
                        name="auto", tools="*", params={"decision": "approve"}
                    )
                ]
            ),
            review=ReviewPolicyConfig(
                reviewers=[ReviewerPolicyConfig(name="human", tools="*")]
            ),
            score=False,
            log_level="debug",
            log_level_transcript="info",
            log_format="json",
            limit=50,
            sample_shuffle=1234,
            fail_on_error=0.1,
            continue_on_fail=True,
            retry_on_error=5,
            debug_errors=True,
            incomplete_action="error",
            incomplete_max=0.25,
            model_cost_config="mock_cost_config",
            max_samples=20,
            max_tasks=15,
            max_subprocesses=400,
            max_sandboxes=2,
            log_samples=False,
            log_realtime=False,
            log_images=True,
            log_model_api=True,
            log_refusals=True,
            log_buffer=2048,
            log_shared=15,
            log_convert=["atif"],
            log_convert_dir="logs/convert_test",
            bundle_dir="logs/bundle_test",
            bundle_overwrite=True,
            log_dir_allow_dirty=True,
            eval_set_id="test_eval_set_001",
            embed_viewer=True,
            notification=True,
            score_display=False,
            score_on_error=True,
            max_dataset_memory=128,
            sandbox_prebuilt=True,
            checkpoint=True,
            acp_server=8080,
            ctl_server="keep-alive",
            sentinel_proxy="auto",
            tamper_evident_store="s3://bucket/prefix",
        ),
        tasks=[
            task_file + "@noop",
        ],
    )

    run_eval_set(spec=spec, base_dir=".")

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    assert spec.options
    assert call_args.kwargs["retry_attempts"] == spec.options.retry_attempts
    assert call_args.kwargs["retry_wait"] == spec.options.retry_wait
    assert call_args.kwargs["retry_connections"] == spec.options.retry_connections
    assert call_args.kwargs["retry_cleanup"] == spec.options.retry_cleanup
    assert call_args.kwargs["sandbox"] == spec.options.sandbox
    assert call_args.kwargs["sandbox_cleanup"] == spec.options.sandbox_cleanup
    assert call_args.kwargs["tags"] == spec.options.tags
    assert call_args.kwargs["metadata"] == spec.options.metadata
    assert call_args.kwargs["trace"] == spec.options.trace
    assert call_args.kwargs["display"] == spec.options.display
    assert call_args.kwargs["approval"] == spec.options.approval
    assert call_args.kwargs["review"] == spec.options.review
    assert call_args.kwargs["score"] == spec.options.score
    assert call_args.kwargs["log_level"] == spec.options.log_level
    assert call_args.kwargs["log_level_transcript"] == spec.options.log_level_transcript
    assert call_args.kwargs["log_format"] == spec.options.log_format
    assert call_args.kwargs["limit"] == spec.options.limit
    assert call_args.kwargs["sample_shuffle"] == spec.options.sample_shuffle
    assert call_args.kwargs["fail_on_error"] == spec.options.fail_on_error
    assert call_args.kwargs["continue_on_fail"] == spec.options.continue_on_fail
    assert call_args.kwargs["retry_on_error"] == spec.options.retry_on_error
    assert call_args.kwargs["debug_errors"] == spec.options.debug_errors
    assert call_args.kwargs["incomplete_action"] == spec.options.incomplete_action
    assert call_args.kwargs["incomplete_max"] == spec.options.incomplete_max
    assert call_args.kwargs["model_cost_config"] == spec.options.model_cost_config
    assert call_args.kwargs["max_samples"] == spec.options.max_samples
    assert call_args.kwargs["max_tasks"] == spec.options.max_tasks
    assert call_args.kwargs["max_subprocesses"] == spec.options.max_subprocesses
    assert call_args.kwargs["max_sandboxes"] == spec.options.max_sandboxes
    assert call_args.kwargs["log_samples"] == spec.options.log_samples
    assert call_args.kwargs["log_realtime"] == spec.options.log_realtime
    assert call_args.kwargs["log_images"] == spec.options.log_images
    assert call_args.kwargs["log_model_api"] == spec.options.log_model_api
    assert call_args.kwargs["log_refusals"] == spec.options.log_refusals
    assert call_args.kwargs["log_buffer"] == spec.options.log_buffer
    assert call_args.kwargs["log_shared"] == spec.options.log_shared
    assert call_args.kwargs["log_convert"] == spec.options.log_convert
    assert call_args.kwargs["log_convert_dir"] == spec.options.log_convert_dir
    assert call_args.kwargs["bundle_dir"] == spec.options.bundle_dir
    assert call_args.kwargs["bundle_overwrite"] == spec.options.bundle_overwrite
    assert call_args.kwargs["log_dir_allow_dirty"] == spec.options.log_dir_allow_dirty
    assert call_args.kwargs["eval_set_id"] == spec.options.eval_set_id
    assert call_args.kwargs["embed_viewer"] == spec.options.embed_viewer
    assert call_args.kwargs["notification"] == spec.options.notification
    assert call_args.kwargs["score_display"] == spec.options.score_display
    assert call_args.kwargs["score_on_error"] == spec.options.score_on_error
    assert call_args.kwargs["max_dataset_memory"] == spec.options.max_dataset_memory
    assert call_args.kwargs["sandbox_prebuilt"] == spec.options.sandbox_prebuilt
    assert call_args.kwargs["checkpoint"] == spec.options.checkpoint
    assert call_args.kwargs["acp_server"] == spec.options.acp_server
    assert call_args.kwargs["ctl_server"] == spec.options.ctl_server
    assert call_args.kwargs["sentinel_proxy"] == spec.options.sentinel_proxy
    assert call_args.kwargs["tamper_evident_store"] == spec.options.tamper_evident_store


def test_eval_set_scanner_config(mock_eval_set: MagicMock) -> None:
    live_scanner = keyword_scanner(keyword="flow")
    scanner_config = ScannerConfig(scanners=[live_scanner])
    spec = FlowSpec(
        log_dir=init_test_logs(),
        options=FlowOptions(scanner=scanner_config),
        tasks=[task_file + "@noop"],
    )

    run_eval_set(spec=spec, base_dir=".")

    mock_eval_set.assert_called_once()
    scanner_arg = mock_eval_set.call_args.kwargs["scanner"]
    assert isinstance(scanner_arg, ScannerConfig)
    assert scanner_arg.scanners[0] is live_scanner


@pytest.mark.parametrize(
    "scanner",
    [
        pytest.param("tests/config/scanners.yaml", id="config_file"),
        pytest.param(
            {
                "scanners": [
                    {
                        "name": "keyword_scanner",
                        "file": task_dir + "/my_scanners.py",
                        "params": {"keyword": "flow"},
                    }
                ]
            },
            id="spec_dicts",
        ),
        pytest.param(
            ScannerConfig(
                scanners=(
                    {
                        "name": "keyword_scanner",
                        "file": task_dir + "/my_scanners.py",
                        "params": {"keyword": "flow"},
                    },
                )
            ),
            id="spec_dict_tuple",
        ),
        pytest.param(
            ScannerConfig(
                scanners=[
                    ScannerSpec(
                        name="keyword_scanner",
                        file=task_dir + "/my_scanners.py",
                        params={"keyword": "flow"},
                    )
                ]
            ),
            id="spec_instances",
        ),
        pytest.param(
            ScannerConfig(
                scanners={
                    "kw": {
                        "name": "keyword_scanner",
                        "file": task_dir + "/my_scanners.py",
                        "params": {"keyword": "flow"},
                    }
                }
            ),
            id="named_spec_dicts",
        ),
    ],
)
def test_eval_set_scanner_realized(
    mock_eval_set: MagicMock, scanner: str | dict[str, Any] | ScannerConfig
) -> None:
    # Scanner spec forms (config file path, plain data as from a YAML flow
    # config, non-list sequences, ScannerSpec instances, named-scanner dicts)
    # are realized to live Scanner objects before being passed to eval_set.
    spec = FlowSpec.model_validate(
        {
            "log_dir": init_test_logs(),
            "options": {"scanner": scanner},
            "tasks": [task_file + "@noop"],
        },
        extra="forbid",
    )

    run_eval_set(spec=spec, base_dir=".")

    mock_eval_set.assert_called_once()
    scanner_arg = mock_eval_set.call_args.kwargs["scanner"]
    assert isinstance(scanner_arg, ScannerConfig)
    scanners = scanner_arg.scanners
    entries = list(scanners.values()) if isinstance(scanners, dict) else scanners
    assert len(entries) == 1
    assert callable(entries[0])


def test_eval_set_scanner_non_spec_passthrough(mock_eval_set: MagicMock) -> None:
    # A ScannerConfig that isn't purely spec-form is passed through untouched;
    # shape validation is delegated to inspect_ai / scout at scan time.
    scanners = ["keyword_scanner"]
    spec = FlowSpec(
        log_dir=init_test_logs(),
        options=FlowOptions(scanner=ScannerConfig(scanners=scanners)),
        tasks=[task_file + "@noop"],
    )

    run_eval_set(spec=spec, base_dir=".")

    mock_eval_set.assert_called_once()
    assert mock_eval_set.call_args.kwargs["scanner"].scanners == scanners


def test_eval_set_no_scanner(mock_eval_set: MagicMock) -> None:
    spec = FlowSpec(
        log_dir=init_test_logs(),
        tasks=[task_file + "@noop"],
    )

    run_eval_set(spec=spec, base_dir=".")

    mock_eval_set.assert_called_once()
    assert mock_eval_set.call_args.kwargs["scanner"] is None


@pytest.mark.asyncio
async def test_task_with_scorer(mock_eval_set: MagicMock) -> None:
    log_dir = init_test_logs()
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=log_dir,
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        model=FlowModel(name="mockllm/mock-llm"),
                        scorer=FlowScorer(
                            name="inspect_ai/answer", args={"pattern": "letter"}
                        ),
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    assert isinstance(tasks_arg[0], Task)
    assert isinstance(tasks_arg[0].model, Model)
    state = TaskState(
        model=ModelName("mockllm/mock-llm"),
        sample_id=1,
        epoch=1,
        input="Question: What is the answer?\n",
        messages=[],
        output=ModelOutput(completion="ANSWER: b"),
    )
    scorer = tasks_arg[0].scorer[0]
    score = await scorer(state, target="b")
    assert score.value == "C"


@pytest.mark.asyncio
async def test_task_with_scorer_list(mock_eval_set: MagicMock) -> None:
    log_dir = init_test_logs()
    run_eval_set(
        spec=(
            FlowSpec(
                log_dir=log_dir,
                tasks=[
                    FlowTask(
                        name=task_file + "@noop",
                        model=FlowModel(name="mockllm/mock-llm"),
                        scorer=[
                            FlowScorer(
                                name="inspect_ai/answer", args={"pattern": "letter"}
                            ),
                            "inspect_ai/choice",
                        ],
                    )
                ],
            )
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    call_args = mock_eval_set.call_args
    tasks_arg = call_args.kwargs["tasks"]
    assert len(tasks_arg) == 1
    scorers = tasks_arg[0].scorer
    assert len(scorers) == 2


def test_task_with_scorer_dict(tmp_path: Path) -> None:
    result = run_eval_set(
        spec=FlowSpec(
            log_dir=str(tmp_path / "logs"),
            tasks=[
                FlowTask(
                    name=task_file + "@noop",
                    model="mockllm/mock-llm",
                    scorer={
                        "strict": "inspect_ai/exact",
                        "lenient": FlowScorer(
                            name="inspect_ai/match", args={"location": "any"}
                        ),
                    },
                )
            ],
        ),
        base_dir=".",
    )

    assert result.success
    log = result.logs[0]
    assert log.results and log.eval.scorers
    assert [s.name for s in log.results.scores] == ["strict", "lenient"]
    assert [s.name for s in log.eval.scorers] == ["exact", "match"]


@dataclass
class _MethodScorer:
    method: str

    async def __call__(self, state: TaskState, target: Target) -> Score:
        return Score(value=1)


@scorer(metrics=[accuracy()])
def method_scorer() -> Scorer:
    return _MethodScorer(method="inspect_ai/exact")


def test_live_dataclass_scorer(tmp_path: Path) -> None:
    result = run_eval_set(
        spec=FlowSpec(
            log_dir=str(tmp_path / "logs"),
            tasks=[
                FlowTask(
                    name=task_file + "@noop",
                    model="mockllm/mock-llm",
                    scorer=method_scorer(),
                )
            ],
        ),
        base_dir=".",
    )

    assert result.success
    log = result.logs[0]
    assert log.results
    assert log.results.scores[0].name == "method_scorer"
    assert log.results.scores[0].metrics["accuracy"].value == 1
    # the saved config must not load with another scorer
    with pytest.raises(ValidationError, match="cannot be recreated from a dump"):
        FlowSpec.model_validate(
            yaml.safe_load((tmp_path / "logs" / "flow.yaml").read_text())
        )


def test_log_convert(tmp_path: Path) -> None:
    convert_dir = tmp_path / "converted"
    result = run_eval_set(
        spec=FlowSpec(
            log_dir=str(tmp_path / "logs"),
            options=FlowOptions(
                log_convert=[
                    "atif",
                    EEEOptions(
                        organization_name="Test Org",
                        evaluator_relationship="other",
                        model_developer="Test Developer",
                    ),
                ],
                log_convert_dir=str(convert_dir),
            ),
            tasks=[
                FlowTask(
                    name=task_file + "@noop",
                    model="mockllm/mock-llm",
                    scorer="inspect_ai/exact",
                )
            ],
        ),
        base_dir=".",
    )

    assert result.success
    converted = [json.loads(p.read_text()) for p in convert_dir.rglob("*.json")]
    assert sum("evaluation_results" in c for c in converted) == 1  # EEE, per task
    assert sum("steps" in c for c in converted) == 2  # ATIF, per sample


def test_no_log_dir() -> None:
    spec = FlowSpec(
        log_dir="",
        tasks=[
            task_file + "@noop",
        ],
    )

    with pytest.raises(ValueError) as e:
        run_eval_set(spec=spec, base_dir=".")
    assert "log_dir must be set" in str(e.value)


@pytest.mark.parametrize(
    "model",
    [
        "mockllm/model1",
        FlowModel(
            name="mockllm/model1",
            api_key="secret-key",
            base_url="https://u:secret-pass@example.com/v1",
        ),
    ],
    ids=["name", "credentials"],
)
def test_duplicate_task_identifier(model: str | FlowModel) -> None:
    log_dir = init_test_logs()

    spec = FlowSpec(
        log_dir=log_dir,
        tasks=tasks_matrix(task=[task_file + "@noop"], model=[model, model]),
    )
    with pytest.raises(ValueError) as e:
        run_eval_set(spec=spec, base_dir=".")
    assert e.value.args[0].startswith("Duplicate task found:")
    assert "secret" not in e.value.args[0]


def test_log_copy(recording_console: Console) -> None:
    log_dir = init_test_logs()
    store_dir = init_test_store()

    spec = FlowSpec(
        log_dir=log_dir,
        store=FlowStoreConfig(path=store_dir, read=True),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")

    verify_test_logs(spec, log_dir)

    recording_console.export_text()  # Clear previous output

    log_dir2 = log_dir + "_2"
    if Path(log_dir2).exists():
        shutil.rmtree(log_dir2)
    spec.log_dir = log_dir2

    run_eval_set(spec=spec, base_dir=".")
    verify_test_logs(spec, log_dir2)

    out = recording_console.export_text()
    assert "Found 1 existing log in store. Copying to log directory" in out


def test_log_copy_store_read_off_by_default(tmp_path: Path) -> None:
    log_dir = str(tmp_path / "logs1")
    store_dir = init_test_store()

    # Run a real eval to index the log in the store
    spec = FlowSpec(
        log_dir=log_dir,
        store=FlowStoreConfig(path=store_dir, read=True),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")

    # Second run with a new log_dir and store read off (default)
    log_dir2 = str(tmp_path / "logs2")
    spec.log_dir = log_dir2
    spec.store = FlowStoreConfig(path=store_dir)  # read=False by default

    with patch("inspect_flow._runner.run.eval_set") as mock:
        mock.return_value = (True, [])
        run_eval_set(spec=spec, base_dir=".")

    # No logs should have been copied from the store
    assert not list(Path(log_dir2).glob("*.eval"))


def test_store_write_off_no_using_store_message(recording_console: Console) -> None:
    log_dir = init_test_logs()
    store_dir = init_test_store()

    spec = FlowSpec(
        log_dir=log_dir,
        store=FlowStoreConfig(path=store_dir, write=False),  # read=False by default
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")

    assert "Using store" not in recording_console.export_text()


def test_store_none_write_explicit_warns(recording_console: Console) -> None:
    spec = FlowSpec(
        log_dir=init_test_logs(),
        store=FlowStoreConfig(path=None, write=True),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")
    assert "store_write has no effect" in recording_console.export_text()


def test_store_none_write_default_no_warn(recording_console: Console) -> None:
    spec = FlowSpec(
        log_dir=init_test_logs(),
        store=FlowStoreConfig(path=None),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")
    assert "store_write has no effect" not in recording_console.export_text()


def test_store_none_read_warns(recording_console: Console) -> None:
    spec = FlowSpec(
        log_dir=init_test_logs(),
        store=FlowStoreConfig(path=None, read=True),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")
    assert "store_read has no effect" in recording_console.export_text()


def test_using_store_write_only(recording_console: Console) -> None:
    spec = FlowSpec(
        log_dir=init_test_logs(),
        store=FlowStoreConfig(path=init_test_store()),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")
    assert "Using store (write only):" in recording_console.export_text()


def test_using_store_read_write(recording_console: Console) -> None:
    spec = FlowSpec(
        log_dir=init_test_logs(),
        store=FlowStoreConfig(path=init_test_store(), read=True),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")
    assert "Using store (read-write):" in recording_console.export_text()


def test_using_store_read_only(recording_console: Console) -> None:
    spec = FlowSpec(
        log_dir=init_test_logs(),
        store=FlowStoreConfig(path=init_test_store(), read=True, write=False),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")
    assert "Using store (read only):" in recording_console.export_text()


def test_log_copy_local_and_store(recording_console: Console, tmp_path: Path) -> None:
    log_dir1 = str(tmp_path / "logs1")
    log_dir2 = str(tmp_path / "logs2")

    task1 = FlowTask(name=task_file + "@noop", model="mockllm/model-a")
    task2 = FlowTask(name=task_file + "@noop", model="mockllm/model-b")

    # Run task1 in logdir1 (store indexes it automatically)
    run_eval_set(spec=FlowSpec(log_dir=log_dir1, tasks=[task1]), base_dir=".")
    # Run task2 in logdir2 (store indexes it automatically)
    run_eval_set(spec=FlowSpec(log_dir=log_dir2, tasks=[task2]), base_dir=".")

    recording_console.export_text()  # Clear previous output

    # Run both tasks in logdir1 — task1 found locally, task2 copied from store
    run_eval_set(
        spec=FlowSpec(
            log_dir=log_dir1, store=FlowStoreConfig(read=True), tasks=[task1, task2]
        ),
        base_dir=".",
    )

    out = recording_console.export_text()
    assert "Found 1 existing log in log directory" in out
    assert "Found 1 existing log in store. Copying to log directory" in out


def test_store_log_gone(recording_console: Console) -> None:
    log_handler: LogHandlerVar = {"handler": None}
    init_flow_logging(log_level="info", log_handler_var=log_handler)
    if log_handler["handler"]:
        log_handler["handler"].console = recording_console

    log_dir = init_test_logs()
    store_dir = init_test_store()

    spec = FlowSpec(
        log_dir=log_dir,
        store=FlowStoreConfig(path=store_dir, read=True),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")

    verify_test_logs(spec, log_dir)

    log_dir = init_test_logs()
    recording_console.export_text()  # Clear previous output

    run_eval_set(spec=spec, base_dir=".")
    out = recording_console.export_text()
    assert "Failed to read log" in out


def test_log_copy_s3(recording_console: Console, mock_s3: BaseClient) -> None:
    log_dir = "s3://test-bucket/logs"
    store_dir = init_test_store()

    spec = FlowSpec(
        log_dir=log_dir,
        store=FlowStoreConfig(path=store_dir, read=True),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )
    run_eval_set(spec=spec, base_dir=".")
    verify_test_logs(spec, log_dir)

    recording_console.export_text()  # Clear previous output

    log_dir2 = log_dir + "_2"
    spec.log_dir = log_dir2

    with patch("inspect_flow._runner.run.eval_set") as mock:
        mock.return_value = (True, [])
        run_eval_set(spec=spec, base_dir=".")
    verify_test_logs(spec, log_dir2)

    out = recording_console.export_text()
    assert "Found 1 existing log in store. Copying to log directory" in out


def test_log_level_from_flow(mock_eval_set: MagicMock) -> None:
    init_flow_logging(log_level="info")
    run_eval_set(
        spec=FlowSpec(
            log_dir=init_test_logs(),
            tasks=[task_file + "@noop"],
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    assert mock_eval_set.call_args.kwargs["log_level"] == "info"


def test_log_level_from_options(mock_eval_set: MagicMock) -> None:
    init_flow_logging(log_level="info")
    run_eval_set(
        spec=FlowSpec(
            log_dir=init_test_logs(),
            options=FlowOptions(log_level="debug"),
            tasks=[task_file + "@noop"],
        ),
        base_dir=".",
    )

    mock_eval_set.assert_called_once()
    assert mock_eval_set.call_args.kwargs["log_level"] == "debug"


def test_eval_set_error(mock_eval_set: MagicMock) -> None:
    log_dir = init_test_logs()
    spec = FlowSpec(
        log_dir=log_dir,
        tasks=tasks_matrix(task=[task_file + "@noop"], model=["mockllm/model1"]),
    )
    mock_eval_set.side_effect = ValueError("Test error from eval_set")

    with pytest.raises(FlowHandledError) as e:
        run_eval_set(spec=spec, base_dir=".")

    assert e.value.__cause__ is not None
    assert isinstance(e.value.__cause__, ValueError)
    assert "Test error from eval_set" in str(e.value.__cause__)


def test_eval_set_stale_inspect_ai_hint(
    mock_eval_set: MagicMock, recording_console: Console
) -> None:
    log_dir = init_test_logs()
    spec = FlowSpec(
        log_dir=log_dir,
        tasks=[task_file + "@noop"],
    )
    mock_eval_set.side_effect = ValueError("Some unrelated error")

    with patch("inspect_flow._runner.run.version", return_value="0.0.1"):
        with pytest.raises(FlowHandledError):
            run_eval_set(spec=spec, base_dir=".")

    out = recording_console.export_text()
    assert f"inspect-ai >= {_min_inspect_ai_version()}" in out


def test_eval_set_error_no_stale_hint(
    mock_eval_set: MagicMock, recording_console: Console
) -> None:
    log_dir = init_test_logs()
    spec = FlowSpec(
        log_dir=log_dir,
        tasks=[task_file + "@noop"],
    )
    mock_eval_set.side_effect = ValueError("Some unrelated error")

    with patch("inspect_flow._runner.run.version", return_value="999.0.0"):
        with pytest.raises(FlowHandledError):
            run_eval_set(spec=spec, base_dir=".")

    out = recording_console.export_text()
    assert "older than the required" not in out


def test_min_inspect_ai_version_derived_from_metadata() -> None:
    required = _min_inspect_ai_version()
    assert required is not None
    Version(required)


def test_store_write_on_keyboard_interrupt() -> None:
    log_dir = init_test_logs()
    store_dir = init_test_store()

    spec = FlowSpec(
        log_dir=log_dir,
        store=FlowStoreConfig(path=store_dir),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )

    def eval_set_then_interrupt(*args: Any, **kwargs: Any) -> None:
        eval_set(*args, **kwargs)
        raise KeyboardInterrupt()

    with patch(
        "inspect_flow._runner.run.eval_set", side_effect=eval_set_then_interrupt
    ):
        run_eval_set(spec=spec, base_dir=".")

    store = store_factory(store_dir, base_dir=".")
    assert store is not None
    assert len(store.get_logs()) == 1


def test_store_write_error_after_successful_eval() -> None:
    log_dir = init_test_logs()
    store_dir = init_test_store()

    spec = FlowSpec(
        log_dir=log_dir,
        store=FlowStoreConfig(path=store_dir),
        tasks=[FlowTask(name=task_file + "@noop", model="mockllm/mock-llm")],
    )

    def eval_set_then_delete_store(*args: Any, **kwargs: Any) -> tuple[bool, Any]:
        result = eval_set(*args, **kwargs)
        delete_store(store_dir)
        return result

    with patch(
        "inspect_flow._runner.run.eval_set", side_effect=eval_set_then_delete_store
    ):
        result = run_eval_set(spec=spec, base_dir=".")

    assert result.success
    assert [log.status for log in result.logs] == ["success"]


handle_task = task_dir + "/handle.py@search"


def _handle_spec(
    log_dir: str,
    task: str = handle_task,
    options: FlowOptions | None = None,
    **args: bool,
) -> FlowSpec:
    return FlowSpec(
        log_dir=log_dir,
        tasks=[FlowTask(name=task, model="mockllm/mock-llm", args=args)],
        options=options,
    )


def test_handle_fed_logs_do_not_block_resume(tmp_path: Path) -> None:
    log_dir = str(tmp_path / "logs")
    spec = _handle_spec(log_dir)
    result = run_eval_set(spec=spec, base_dir=".")
    assert sorted(log.eval.task for log in result.logs) == ["rollout", handle_task]

    # the rollout log belongs to search, so resume, dry-run and check accept it
    assert run_eval_set(spec=spec, base_dir=".").success
    run_eval_set(spec=spec, base_dir=".", dry_run=True)
    checked = check(spec=spec, base_dir=".")
    assert checked.unrecognized == []
    assert [t.samples for t in checked.tasks] == [1]

    # the search log is still unexpected for another task
    with pytest.raises(PrerequisiteError, match="handle.py@search"):
        run_eval_set(spec=_handle_spec(log_dir, task_file + "@noop"), base_dir=".")


def test_handle_fed_error_does_not_fail_the_run(
    tmp_path: Path, recording_console: Console
) -> None:
    log_dir = str(tmp_path / "logs")
    result = run_eval_set(spec=_handle_spec(log_dir, fail_rollout=True), base_dir=".")

    assert result.success
    assert sorted(log.status for log in result.logs) == ["error", "success"]
    out = recording_console.export_text()
    assert "All tasks completed" in out
    assert "Some logs failed" not in out
    assert "does not match any task" not in out


def test_ordinary_error_with_handle_fed_log_fails_the_run(
    tmp_path: Path, recording_console: Console
) -> None:
    log_dir = str(tmp_path / "logs")
    spec = _handle_spec(
        log_dir,
        options=FlowOptions(retry_attempts=0),
        fail_rollout=True,
        fail_search=True,
    )
    result = run_eval_set(spec=spec, base_dir=".")

    assert not result.success
    out = recording_console.export_text()
    assert "Completed with errors" in out
    assert "search: ValueError('search fails')" in out
    assert "rollout: ValueError('rollout fails')" in out


def test_interrupt_with_failed_handle_fed_log_reports_errors(
    tmp_path: Path, recording_console: Console
) -> None:
    log_dir = str(tmp_path / "logs")

    def eval_set_then_interrupt(*args: Any, **kwargs: Any) -> None:
        eval_set(*args, **kwargs)
        raise KeyboardInterrupt()

    with patch(
        "inspect_flow._runner.run.eval_set", side_effect=eval_set_then_interrupt
    ):
        result = run_eval_set(
            spec=_handle_spec(log_dir, fail_rollout=True), base_dir="."
        )

    assert not result.success
    assert sorted(log.status for log in result.logs) == ["error", "success"]
    out = recording_console.export_text()
    assert "Completed with errors" in out
    assert "rollout: ValueError('rollout fails')" in out
    assert "All logs successful" not in out
