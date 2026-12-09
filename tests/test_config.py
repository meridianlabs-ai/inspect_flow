import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from botocore.client import BaseClient
from inspect_ai._util.logger import LogHandlerVar
from inspect_ai.model import CachePolicy, GenerateConfig, ResponseSchema
from inspect_ai.util import (
    ArchiveSnapshots,
    CheckpointConfig,
    ComposeConfig,
    JSONSchema,
    Manual,
    ResticSnapshots,
    SandboxEnvironmentSpec,
    SandboxSnapshotConfig,
    TimeInterval,
    TokenInterval,
    TurnInterval,
)
from inspect_ai.util._checkpoint._triggers.types import CostInterval
from inspect_ai.util._checkpoint.config import CheckpointDisabled
from inspect_flow import (
    FlowAgent,
    FlowModel,
    FlowOptions,
    FlowSolver,
    FlowSpec,
    FlowTask,
    models_matrix,
    tasks_matrix,
    tasks_with,
)
from inspect_flow._api.api import load_spec
from inspect_flow._config.defaults import apply_defaults
from inspect_flow._config.load import (
    ConfigOptions,
    LoadState,
    _apply_auto_includes,
    _apply_overrides,
    _apply_substitutions,
    _log_dir_create_unique,
    expand_spec,
    int_load_spec,
)
from inspect_flow._config.write import config_to_yaml
from inspect_flow._types.flow_types import (
    FlowDefaults,
    FlowDependencies,
    FlowFactory,
    FlowStoreConfig,
    InstantiateConfig,
    not_given,
)
from inspect_flow._util.data import LAST_LOG_DIR_KEY, write_data
from inspect_flow._util.error import FlowHandledError
from inspect_flow._util.logging import init_flow_logging
from inspect_flow._util.pydantic_util import model_dump
from inspect_flow.api import dump_spec, load_spec_data
from pydantic import ValidationError
from rich.console import Console

from tests.local_eval.src.local_eval.noop import task_with_params
from tests.local_eval.src.local_eval.tools import add, my_agent
from tests.test_helpers.config_helpers import validate_config

config_dir = str(Path(__file__).parent / "config")


def test_config_one_task() -> None:
    config = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=[FlowTask(name="inspect_evals/mmlu_0_shot")],
    )
    validate_config(config, "one_task_flow.yaml")


def test_config_two_tasks() -> None:
    config = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=[
            FlowTask(name="inspect_evals/mmlu_0_shot"),
            FlowTask(name="inspect_evals/mmlu_5_shot"),
        ],
    )
    validate_config(config, "two_task_flow.yaml")


def test_config_two_models_one_task() -> None:
    config = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=tasks_matrix(
            task=FlowTask(name="inspect_evals/mmlu_0_shot"),
            model=[
                FlowModel(name="openai/gpt-4o-mini"),
                FlowModel(name="openai/gpt-5-nano"),
            ],
        ),
    )
    validate_config(config, "two_models_one_task_flow.yaml")


def test_config_model_and_task() -> None:
    config = FlowSpec(
        log_dir="logs/model_and_task",
        options=FlowOptions(limit=1),
        tasks=[FlowTask(name="inspect_evals/gpqa_diamond", model="openai/gpt-4o-mini")],
    )
    spec = apply_defaults(config)
    validate_config(spec, "model_and_task_flow.yaml")


def test_py_config() -> None:
    config = load_spec(str(Path(__file__).parent / "config" / "model_and_task_flow.py"))
    validate_config(config, "model_and_task_flow.yaml")


def test_py_config_s3(mock_s3: BaseClient) -> None:
    local_path = str(Path(__file__).parent / "config" / "model_and_task_flow.py")
    s3_path = "s3://test-bucket/configs/model_and_task_flow.py"
    mock_s3.upload_file(local_path, "test-bucket", "configs/model_and_task_flow.py")
    config = load_spec(s3_path)
    validate_config(config, "model_and_task_flow.yaml")


def test_py_config_with_assign() -> None:
    config = load_spec(
        str(Path(__file__).parent / "config" / "model_and_task2_flow.py")
    )
    validate_config(config, "model_and_task_flow.yaml")


def test_config_two_models_two_tasks() -> None:
    config = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=tasks_matrix(
            task=["inspect_evals/mmlu_0_shot", "inspect_evals/mmlu_5_shot"],
            model=["openai/gpt-4o-mini", "openai/gpt-5-nano"],
        ),
    )
    validate_config(config, "two_models_two_tasks_flow.yaml")


def test_config_model_config() -> None:
    config = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=tasks_matrix(
            task=["inspect_evals/mmlu_0_shot", "inspect_evals/mmlu_5_shot"],
            model=[
                "openai/gpt-4o-mini",
                *models_matrix(
                    model=FlowModel(name="openai/gpt-5-nano"),
                    config=[
                        GenerateConfig(reasoning_effort="minimal"),
                        GenerateConfig(reasoning_effort="low"),
                    ],
                ),
            ],
        ),
    )
    validate_config(config, "model_config_flow.yaml")


def test_config_matrix_and_task() -> None:
    config = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=[
            *tasks_matrix(
                task="inspect_evals/mmlu_0_shot",
                model=["openai/gpt-4o-mini", "openai/gpt-5-nano"],
            ),
            FlowTask(name="inspect_evals/mmlu_5_shot"),
        ],
    )
    validate_config(config, "matrix_and_task_flow.yaml")


def test_config_nested_matrix() -> None:
    config = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=tasks_matrix(
            task=[
                FlowTask(
                    name="inspect_evals/mmlu_0_shot",
                    args={"language": "EN_US"},
                ),
                *tasks_matrix(
                    task="inspect_evals/mmlu_5_shot",
                    args=[
                        {"language": "EN_US"},
                        {"language": "CN_CN"},
                        {"language": "DE_DE"},
                    ],
                ),
            ],
            model=["openai/gpt-4o-mini", "openai/gpt-5-nano"],
        ),
    )
    validate_config(config, "nested_matrix_flow.yaml")


def test_merge_config():
    config = FlowSpec(
        log_dir="./logs/flow_test",
        options=FlowOptions(limit=1),
        tasks=tasks_with(
            task=tasks_matrix(
                task=[
                    "local_eval/noop",
                    FlowTask(
                        name="local_eval/noop2",
                        config=GenerateConfig(system_message="Be concise."),
                    ),
                ],
                config=[
                    GenerateConfig(reasoning_effort="low"),
                    GenerateConfig(reasoning_effort="high"),
                ],
            ),
            config=GenerateConfig(max_connections=10),
            model="mockllm/mock-llm1",
        ),
    )
    validate_config(config, "config_merge_flow.yaml")


def test_load_config_overrides():
    config = int_load_spec(
        str(Path(__file__).parent / "config" / "model_and_task_flow.py"),
        options=ConfigOptions(
            overrides=[
                "log_dir=./logs/overridden_flow",
                "options.limit=2",
                "defaults.solver.args.tool_calls=none",
            ]
        ),
    )
    assert config.log_dir == "./logs/overridden_flow"
    assert config.options
    assert config.options.limit == 2
    # Defaults are applied as part of loading the spec
    assert config.defaults is not_given


def test_overrides_of_lists():
    config = FlowSpec()
    # Setting values when the value is not set does not create a list. This is unfortunate!
    config = _apply_overrides(
        config,
        [
            "dependencies.additional_dependencies=dep1",
            "dependencies.additional_dependencies=dep2",
        ],
    )
    assert config.dependencies
    assert config.dependencies.additional_dependencies == "dep2"
    config.dependencies.additional_dependencies = ["dep2"]
    config = _apply_overrides(
        config,
        [
            "dependencies.additional_dependencies=dep3",
            "dependencies.additional_dependencies=dep4",
        ],
    )
    assert config.dependencies
    assert config.dependencies.additional_dependencies == ["dep2", "dep3", "dep4"]
    # setting existing values does not modify the list
    config = _apply_overrides(
        config,
        [
            "dependencies.additional_dependencies=dep3",
            "dependencies.additional_dependencies=dep4",
        ],
    )
    assert config.dependencies
    assert config.dependencies.additional_dependencies == ["dep2", "dep3", "dep4"]
    # Can set a list directly
    config = _apply_overrides(
        config,
        [
            'dependencies.additional_dependencies=["new_dep1", "new_dep2"]',
        ],
    )
    assert config.dependencies
    assert config.dependencies.additional_dependencies == ["new_dep1", "new_dep2"]
    # There is no way to append multiple values to a list via overrides


def test_overrides_of_dicts():
    config = FlowSpec()
    config = _apply_overrides(
        config,
        [
            "options.metadata.key1=val1",
            "options.metadata.key2=val2",
        ],
    )
    assert config.options and config.options.metadata
    assert config.options.metadata["key1"] == "val1"
    assert config.options.metadata["key2"] == "val2"
    config = _apply_overrides(
        config,
        [
            "options.metadata.key1=val1_updated",
            "options.metadata.key3=val3",
        ],
    )
    assert config.options and config.options.metadata
    assert config.options.metadata["key1"] == "val1_updated"
    assert config.options.metadata["key2"] == "val2"
    assert config.options.metadata["key3"] == "val3"
    # Can set a dict directly
    config = _apply_overrides(
        config,
        [
            'options.metadata={"new_key1": "new_val1", "new_key2": "new_val2"}',
        ],
    )
    assert config.options and config.options.metadata
    assert config.options.metadata["new_key1"] == "new_val1"
    assert config.options.metadata["new_key2"] == "new_val2"
    assert "key1" not in config.options.metadata
    # Can nest dicts
    config = _apply_overrides(
        config,
        [
            "options.metadata.new_key1.sub_key=sub_val",
        ],
    )
    assert config.options and config.options.metadata
    assert config.options.metadata["new_key1"] == {"sub_key": "sub_val"}
    assert config.options.metadata["new_key2"] == "new_val2"


@pytest.mark.parametrize(
    ("override", "path", "expected"),
    [
        ('options={"limit": 3}', ["options"], FlowOptions(limit=3)),
        (
            'defaults.config={"temperature": 0.5}',
            ["defaults", "config"],
            GenerateConfig(temperature=0.5),
        ),
        (
            'tasks=[{"name": "local_eval/noop2"}]',
            ["tasks"],
            [FlowTask(name="local_eval/noop2")],
        ),
        (
            'defaults.config.response_schema.json_schema={"type": "string"}',
            ["defaults", "config", "response_schema", "json_schema"],
            JSONSchema(type="string"),
        ),
        (
            "defaults.config.response_schema.json_schema.type=string",
            ["defaults", "config", "response_schema", "json_schema"],
            JSONSchema(type="string"),
        ),
        (
            "defaults.config.reasoning_history=false",
            ["defaults", "config", "reasoning_history"],
            "none",
        ),
        (
            "defaults.config.reasoning_history=true",
            ["defaults", "config", "reasoning_history"],
            "all",
        ),
    ],
    ids=[
        "options",
        "defaults.config",
        "tasks",
        "json_schema",
        "json_schema.type",
        "reasoning_history=false",
        "reasoning_history=true",
    ],
)
def test_overrides_replacing_set_model_fields_are_validated(
    override: str, path: list[str], expected: Any
) -> None:
    value: Any = _apply_overrides(_spec_with_set_fields(), [override])
    for key in path:
        value = getattr(value, key)
    assert value == expected


@pytest.mark.parametrize(
    ("override", "unknown_key"),
    [
        ('options={"limt": 3}', "limt"),
        ('tasks=[{"name": "local_eval/noop2", "nmae": "x"}]', "nmae"),
        ('defaults.task={"nmae": "x"}', "nmae"),
    ],
    ids=["options", "tasks", "defaults.task"],
)
def test_overrides_replacing_set_flow_fields_reject_unknown_keys(
    override: str, unknown_key: str
) -> None:
    with pytest.raises(ValidationError, match=unknown_key):
        _apply_overrides(_spec_with_set_fields(), [override])


@pytest.mark.parametrize(
    ("override", "service_extra", "config_extra"),
    [
        (
            "defaults.task.sandbox.config.x-inspect_docker_sandbox.project_prefix=ci",
            {"x-local": True},
            {"x-inspect_docker_sandbox": {"project_prefix": "ci"}},
        ),
        (
            'defaults.task.sandbox.config.x-inspect_docker_sandbox={"project_prefix": "ci"}',
            {"x-local": True},
            {"x-inspect_docker_sandbox": {"project_prefix": "ci"}},
        ),
        (
            "defaults.task.sandbox.config.services.default.x-local=false",
            {"x-local": False},
            {"x-inspect_docker_sandbox": {"project_prefix": "dev"}},
        ),
        (
            'defaults.task.sandbox.config.services={"default": {"image": "ubuntu", "x-local": false}}',
            {"x-local": False},
            {"x-inspect_docker_sandbox": {"project_prefix": "dev"}},
        ),
    ],
    ids=["extension.key", "extension", "service_extension", "services"],
)
def test_overrides_replacing_set_model_extras(
    override: str, service_extra: dict[str, Any], config_extra: dict[str, Any]
) -> None:
    compose = ComposeConfig.model_validate(
        {
            "services": {"default": {"image": "python", "x-local": True}},
            "x-inspect_docker_sandbox": {"project_prefix": "dev"},
        }
    )
    spec = FlowSpec(
        defaults=FlowDefaults(
            task=FlowTask(sandbox=SandboxEnvironmentSpec("docker", compose))
        ),
        tasks=["local_eval/noop"],
    )
    spec = _apply_overrides(spec, [override])
    assert spec.defaults and spec.defaults.task
    sandbox = spec.defaults.task.sandbox
    assert isinstance(sandbox, SandboxEnvironmentSpec)
    assert isinstance(sandbox.config, ComposeConfig)
    assert sandbox.config.model_extra == config_extra
    assert sandbox.config.services["default"].model_extra == service_extra


def test_overrides_replacing_set_aliased_field() -> None:
    # ComposeService.x_default has the alias "x-default"
    compose = ComposeConfig.model_validate(
        {"services": {"default": {"image": "python", "x-default": True}}}
    )
    spec = FlowSpec(
        defaults=FlowDefaults(
            task=FlowTask(sandbox=SandboxEnvironmentSpec("docker", compose))
        ),
        tasks=["local_eval/noop"],
    )
    spec = _apply_overrides(
        spec, ["defaults.task.sandbox.config.services.default.x_default=false"]
    )
    assert spec.defaults and spec.defaults.task
    sandbox = spec.defaults.task.sandbox
    assert isinstance(sandbox, SandboxEnvironmentSpec)
    assert isinstance(sandbox.config, ComposeConfig)
    service = sandbox.config.services["default"]
    assert service.x_default is False
    assert service.model_extra == {}


def _spec_with_set_fields() -> FlowSpec:
    return FlowSpec(
        options=FlowOptions(limit=5),
        defaults=FlowDefaults(
            config=GenerateConfig(
                max_tokens=100,
                response_schema=ResponseSchema(
                    name="r", json_schema=JSONSchema(type="object")
                ),
            ),
            task=FlowTask(epochs=2),
        ),
        tasks=["local_eval/noop"],
    )


def test_overrides_replacing_set_factories_in_fresh_process(tmp_path: Path) -> None:
    # runs in a new interpreter: once other tests have built FlowModel, FlowSolver,
    # FlowScorer or FlowAgent, their forward references are already resolved
    spec_file = tmp_path / "flow.yaml"
    spec_file.write_text(
        yaml.safe_dump(
            {
                "defaults": {
                    "model": {"factory": "mockllm/model"},
                    "solver": {"factory": "generate"},
                    "agent": {"factory": "react"},
                    "task": {"scorer": {"factory": "match"}},
                },
                "tasks": [
                    {
                        "name": "local_eval/noop",
                        "model": {"name": "m"},
                        "solver": {"name": "s"},
                    },
                    {
                        "name": "local_eval/noop",
                        "solver": {"type": "agent", "name": "a"},
                    },
                ],
            }
        )
    )
    script = """
import sys
from inspect_flow._config.load import ConfigOptions, int_load_spec
spec = int_load_spec(sys.argv[1], ConfigOptions(overrides=sys.argv[2:]))
t0, t1 = spec.tasks
print(t0.model.factory, t0.solver.factory, t0.scorer.factory, t1.solver.factory)
"""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(spec_file),
            "defaults.model.factory=mockllm/other",
            "defaults.solver.factory=chain_of_thought",
            "defaults.task.scorer.factory=includes",
            "defaults.agent.factory=other",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert (
        result.stdout.splitlines()[-1]
        == "mockllm/other chain_of_thought includes other"
    )


def test_load_config_args() -> None:
    config = load_spec(
        str(Path(__file__).parent / "config" / "args_flow.py"),
        args={"model": "model_from_args"},
    )
    assert config.tasks
    assert isinstance(config.tasks[0], FlowTask)
    assert config.tasks[0].model
    assert config.tasks[0].model_name == "model_from_args"


def test_metadata():
    models = [
        FlowModel(name="mockllm/mock-llm1", flow_metadata={"context_window": 1024}),
        FlowModel(name="mockllm/mock-llm2", flow_metadata={"context_window": 2048}),
    ]
    models_to_use = [
        m
        for m in models
        if m.flow_metadata and m.flow_metadata.get("context_window", 0) >= 2000
    ]
    assert len(list(models_to_use)) == 1
    agent = FlowAgent(name="agentname", flow_metadata={"agent": "1"})
    solver = FlowSolver(name="solvername", flow_metadata={"solver": "2"})
    task = FlowTask(name="taskname", flow_metadata={"task": "3"})
    spec = FlowSpec(
        tasks=tasks_matrix(
            task=task,
            model=models_to_use,
            solver=[solver, agent],
        ),
        flow_metadata={"config": "4"},
    )
    validate_config(spec, "metadata_flow.yaml")


def test_overrides_invalid_config_key():
    config = FlowSpec()
    with pytest.raises(ValueError):
        config = _apply_overrides(
            config,
            [
                "defaults.config.key1=val1",
            ],
        )


def test_absolute_include() -> None:
    include_path = str(Path(__file__).parent / "config" / "model_and_task_flow.py")
    spec = expand_spec(
        FlowSpec(includes=[include_path]),
        base_dir=config_dir,
    )
    validate_config(spec, "absolute_include_flow.yaml")


def test_437_absolute_include() -> None:
    include_path = str(Path(__file__).parent / "config" / "model_and_task_flow.py")
    spec = expand_spec(
        FlowSpec(includes=[include_path]),
        base_dir=config_dir,
        options=ConfigOptions(overrides=["options.limit=1"]),
    )
    validate_config(spec, "absolute_include_flow.yaml")


def test_recursive_include() -> None:
    include_path = str(Path(__file__).parent / "config" / "include_flow.py")
    spec = expand_spec(
        FlowSpec(includes=[include_path]),
        base_dir=config_dir,
    )
    validate_config(spec, "recursive_include_flow.yaml")


def test_multiple_includes() -> None:
    spec = expand_spec(
        FlowSpec(
            includes=[
                "defaults_flow.py",
                "dependencies_flow.py",
                "model_and_task_flow.py",
            ]
        ),
        base_dir=config_dir,
    )
    validate_config(spec, "multiple_includes_flow.yaml")


def test_auto_include(recording_console: Console) -> None:
    spec = load_spec(
        str(
            Path(__file__).parent / "config" / "auto" / "sub" / "model_and_task_flow.py"
        )
    )
    out = recording_console.export_text()
    validate_config(spec, "auto_include_flow.yaml")
    # Remove all whitespace from rich console formatting to handle line wrapping
    out_normalized = "".join(out.split())
    assert "model_and_task_flow.py" in out_normalized
    assert "_flow.py" in out_normalized
    assert "_other_flow.py" in out_normalized


def test_auto_include_two(recording_console: Console) -> None:
    log_handler: LogHandlerVar = {"handler": None}
    init_flow_logging(log_level="warning", log_handler_var=log_handler)
    spec = load_spec(
        str(
            Path(__file__).parent / "config" / "auto" / "another_flow" / "test_flow.py"
        ),
    )
    out = recording_console.export_text()
    validate_config(spec, "auto_include_two_flow.yaml")
    # Remove all whitespace from rich console formatting to handle line wrapping
    out_normalized = "".join(out.split())
    assert "auto/_flow.py" in out_normalized
    assert "Applyingmultiple_flow.py.#2:" in out_normalized


def test_auto_include_constants_only_flow() -> None:
    """Auto-included _flow.py that contains only constants (no FlowSpec) should
    not raise. Previously raised TypeError at load.py:261 because
    execute_file_and_get_last_result returns the last constant value."""
    spec = load_spec(
        str(Path(__file__).parent / "config" / "constants" / "other_flow.py")
    )
    assert isinstance(spec.tasks, list)
    assert len(spec.tasks) == 1


def test_216_auto_include_from_sub_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    flow_file = (
        Path(__file__).parent / "config" / "auto" / "sub" / "model_and_task_flow.py"
    )
    monkeypatch.chdir(
        flow_file.parent
    )  # Change to sub-directory to test relative includes
    spec = load_spec("model_and_task_flow.py")
    validate_config(spec, "auto_include_flow.yaml")


def test_219_include_remove_duplicates() -> None:
    include_path = str(Path(__file__).parent / "config" / "dependencies_flow.py")
    spec = expand_spec(
        FlowSpec(
            includes=[include_path],
            dependencies=FlowDependencies(
                additional_dependencies=[
                    "git+https://github.com/UKGovernmentBEIS/inspect_evals@dac86bcfdc090f78ce38160cef5d5febf0fb3670"
                ]
            ),
        ),
        base_dir=config_dir,
    )
    assert spec.dependencies
    assert spec.dependencies.additional_dependencies == [
        "git+https://github.com/UKGovernmentBEIS/inspect_evals@dac86bcfdc090f78ce38160cef5d5febf0fb3670"
    ]  # No duplicates


def test_221_format_map() -> None:
    spec = FlowSpec(
        log_dir="./logs/flow_test",
        options=FlowOptions(limit=1, bundle_dir="{log_dir}/bundle"),
        tasks=tasks_matrix(
            task=[
                "local_eval/noop",
            ],
            model=[
                FlowModel(
                    name="mockllm/mock-llm1",
                ),
            ],
        ),
    )
    spec2 = expand_spec(spec, base_dir=".")
    assert spec2.options
    assert spec2.options.bundle_dir == "./logs/flow_test/bundle"


def test_221_format_map_nested() -> None:
    spec = FlowSpec(
        log_dir="{flow_metadata[dir]}/flow_test",
        flow_metadata={"root": "tests", "dir": "{flow_metadata[root]}/logs"},
    )
    spec2 = expand_spec(spec, base_dir=".")
    assert spec2.log_dir == "tests/logs/flow_test"


def test_221_format_map_recursive() -> None:
    spec = FlowSpec(
        flow_metadata={
            "one": "{flow_metadata[two]}/a",
            "two": "{flow_metadata[one]}/b",
        },
    )
    with pytest.raises(ValueError):
        expand_spec(spec, base_dir=".")


def test_221_format_map_file() -> None:
    include_path = str(Path(__file__).parent / "config" / "bundle_flow.py")
    spec = load_spec(include_path)
    assert spec.options
    assert spec.options.bundle_dir == "logs/bundle"
    validate_config(spec, "bundle_flow.yaml")


def test_257_format_map_not_config() -> None:
    spec = FlowSpec(
        log_dir="logs/",
        env={
            "INSPECT_EVAL_LOG_FILE_PATTERN": "{log_dir}/{task}_{model}_{id}",
        },
        tasks=tasks_with(
            task=["inspect_evals/mmlu_0_shot"],
            model="openai/gpt-4o-mini",
        ),
    )
    spec2 = expand_spec(spec, base_dir=".")
    assert spec2.log_dir == "logs/"
    assert spec2.env
    assert spec2.env["INSPECT_EVAL_LOG_FILE_PATTERN"] == "logs//{task}_{model}_{id}"


@pytest.mark.parametrize(
    "value,expected",
    [
        ('Reply as JSON: {"answer": "A"}', 'Reply as JSON: {"answer": "A"}'),
        ('Reply as JSON: {{"answer": "A"}}', 'Reply as JSON: {{"answer": "A"}}'),
        (r"^\d{3}$", r"^\d{3}$"),
        ("Question: {}", "Question: {}"),
        ('{log_dir}: {"a": 1}', 'logs: {"a": 1}'),
        ("Answer with {choices[0]}", "Answer with {choices[0]}"),
        ("{item[name]}", "{item[name]}"),
        ("{schema}", "{schema}"),
    ],
)
def test_substitution_leaves_literal_braces(value: str, expected: str) -> None:
    spec = FlowSpec(
        log_dir="logs",
        tasks=[FlowTask(name="task", config=GenerateConfig(system_message=value))],
    )
    spec2 = expand_spec(spec, base_dir=".")
    assert spec2.tasks
    task = spec2.tasks[0]
    assert isinstance(task, FlowTask) and task.config
    assert task.config.system_message == expected


def test_266_format_map_log_dir_create_unique() -> None:
    log_dir = "logs/flow_test"
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    spec = FlowSpec(
        log_dir=log_dir,
        log_dir_create_unique=True,
        options=FlowOptions(limit=1, bundle_dir="{log_dir}/bundle"),
        tasks=tasks_matrix(
            task=[
                "local_eval/noop",
            ],
            model=[
                FlowModel(
                    name="mockllm/mock-llm1",
                ),
            ],
        ),
    )
    spec2 = expand_spec(spec, base_dir=".")
    assert spec2.log_dir != log_dir
    assert spec2.options
    assert spec2.options.bundle_dir == f"{spec2.log_dir}/bundle"


def test_222_including_specs_check() -> None:
    include_path = str(Path(__file__).parent / "config" / "including_specs_flow.py")
    spec = FlowSpec(
        includes=[include_path],
        options=FlowOptions(limit=1),
    )
    spec2 = expand_spec(spec, base_dir=config_dir)
    assert spec2.options
    assert spec2.options.max_samples == 16

    spec3 = FlowSpec(
        includes=[include_path],
        options=FlowOptions(limit=1, max_samples=1024),
    )
    with pytest.raises(ValueError):
        expand_spec(spec3, base_dir=config_dir)


def test_206_dirty_repo_check() -> None:
    include_path = str(Path(__file__).parent / "config" / "dirty_repo_flow.py")
    spec = FlowSpec(
        includes=[include_path],
        options=FlowOptions(limit=1),
    )

    dirty_file = Path(__file__).parent / "test_dirty_file.txt"
    dirty_file.touch()
    try:
        with pytest.raises(RuntimeError):
            spec = expand_spec(spec, base_dir=Path(include_path).parent.as_posix())
    finally:
        dirty_file.unlink()


def test_154_cache_policy() -> None:
    config = FlowSpec(
        tasks=[
            FlowTask(
                name="some_task",
                model=FlowModel(
                    name="some_model",
                    config=GenerateConfig(cache=CachePolicy(expiry="1h")),
                ),
            ),
        ],
    )
    validate_config(config, "cache_policy_flow.yaml")


def test_log_dir_create_unique() -> None:
    with patch("inspect_flow._config.load.now") as mock_now:
        mock_now.return_value = datetime(2025, 12, 9, 17, 36, 43, tzinfo=timezone.utc)
        assert _log_dir_create_unique("log_dir") == "log_dir/2025-12-09T17-36-43Z"
        assert _log_dir_create_unique("log_dir/") == "log_dir/2025-12-09T17-36-43Z"
    with (
        patch("inspect_flow._config.load.now") as mock_now,
        patch("inspect_flow._config.load.exists") as mock_exists,
    ):
        mock_now.return_value = datetime(2025, 12, 9, 17, 36, 43, tzinfo=timezone.utc)
        mock_exists.return_value = True
        with pytest.raises(ValueError, match="already exists"):
            _log_dir_create_unique("log_dir")


def test_apply_substitutions_log_dir_create_unique() -> None:
    log_dir = "/etc/logs/flow"
    with patch("inspect_flow._config.load.now") as mock_now:
        mock_now.return_value = datetime(2025, 12, 9, 17, 36, 43, tzinfo=timezone.utc)
        spec = FlowSpec(
            log_dir=log_dir,
            log_dir_create_unique=True,
            tasks=["task_name"],
        )
        spec2 = _apply_substitutions(spec, base_dir=Path.cwd().resolve().as_posix())
        assert spec2.log_dir == f"{log_dir}/2025-12-09T17-36-43Z"


def test_datetime_substitution() -> None:
    with patch("inspect_flow._config.load.now") as mock_now:
        mock_now.return_value = datetime(2025, 12, 9, 17, 36, 43, tzinfo=timezone.utc)
        spec = FlowSpec(
            log_dir="logs_{DATETIME}",
            tasks=["task_name"],
        )
        spec2 = _apply_substitutions(spec, base_dir=Path.cwd().resolve().as_posix())
        assert spec2.log_dir == "logs_2025-12-09T17-36-43Z"


def test_load_invalid() -> None:
    invalid_config_path = str(Path(config_dir) / "invalid_flow.py")
    with pytest.raises(FlowHandledError) as e:
        load_spec(invalid_config_path)
    assert e.value.__cause__
    assert isinstance(e.value.__cause__, ValidationError)


def test_load_rejects_removed_model_default(tmp_path: Path) -> None:
    # FlowModel.default never took effect and was removed (#778); FlowBase
    # forbids extra fields, so a spec still declaring it fails validation.
    config = tmp_path / "flow.yml"
    config.write_text(
        "tasks:\n"
        "  - name: t\n"
        "    model:\n"
        "      name: openai/gpt-4o\n"
        "      default: openai/gpt-4o-mini\n"
    )
    with pytest.raises(FlowHandledError) as e:
        load_spec(str(config))
    cause = e.value.__cause__
    assert isinstance(cause, ValidationError)
    assert ("extra_forbidden", ("FlowModel", "default")) in [
        (err["type"], err["loc"][-2:]) for err in cause.errors()
    ]


def test_load_no_spec() -> None:
    config_path = str(Path(config_dir) / "dirty_repo_flow.py")
    with pytest.raises(ValueError):
        load_spec(config_path)


def test_load_yaml() -> None:
    config_path = str(Path(__file__).parent / "expected" / "first_config.yaml")
    spec = load_spec(config_path)
    validate_config(spec, "first_config.yaml")


def test_unsupported_format() -> None:
    config_path = str(Path(__file__).parent.parent / "pyproject.toml")
    with pytest.raises(ValueError) as e:
        load_spec(config_path)
    assert "Unsupported config file extension: .toml" in str(e.value)


def test_not_flow_spec() -> None:
    config_path = str(Path(config_dir) / "not_flow.py")
    with pytest.raises(ValueError, match="No FlowSpec returned"):
        load_spec(config_path)


def test_auto_include_protocol() -> None:
    spec1 = FlowSpec()
    spec2 = _apply_auto_includes(
        spec1, base_dir="file://parent/file", options=ConfigOptions(), state=LoadState()
    )
    assert spec1 == spec2


def test_418_spec_includes() -> None:
    spec1 = FlowSpec(options=FlowOptions(log_dir_allow_dirty=True))
    spec2 = FlowSpec(includes=[spec1])
    spec3 = expand_spec(spec2, base_dir=".")
    assert spec3.options
    assert spec3.options.log_dir_allow_dirty is True


def test_include_keeps_included_fields_that_have_real_defaults() -> None:
    included = FlowSpec(
        defaults=FlowDefaults(config=GenerateConfig(temperature=0.5)),
        store=FlowStoreConfig(path="team_store", read=True),
    )
    spec = expand_spec(
        FlowSpec(
            includes=[included],
            defaults=FlowDefaults(config=GenerateConfig(max_tokens=100)),
            store=FlowStoreConfig(filter="my_filter"),
            tasks=[FlowTask(name="local_eval/noop", model="mockllm/model")],
        ),
        base_dir=".",
    )
    assert isinstance(spec.tasks, list) and isinstance(spec.tasks[0], FlowTask)
    config = spec.tasks[0].config
    assert isinstance(config, GenerateConfig)
    assert (config.temperature, config.max_tokens) == (0.5, 100)
    assert isinstance(spec.store, FlowStoreConfig)
    assert (spec.store.path, spec.store.read, spec.store.filter) == (
        "team_store",
        True,
        "my_filter",
    )


def test_include_unset_field_does_not_block_later_include() -> None:
    spec = expand_spec(
        FlowSpec(
            includes=[
                FlowSpec(store=FlowStoreConfig(path="team_store")),
                FlowSpec(store=FlowStoreConfig(read=True)),
            ],
            store=FlowStoreConfig(filter="my_filter"),
        ),
        base_dir=".",
    )
    assert isinstance(spec.store, FlowStoreConfig)
    assert (spec.store.path, spec.store.read, spec.store.filter) == (
        "team_store",
        True,
        "my_filter",
    )


@pytest.mark.parametrize(
    "included, spec",
    [
        (
            FlowSpec(store=FlowStoreConfig(read=True)),
            FlowSpec(store=FlowStoreConfig(read=False)),
        ),
        (
            FlowSpec(defaults=FlowDefaults(config=GenerateConfig(temperature=0.5))),
            FlowSpec(defaults=FlowDefaults(config=GenerateConfig(temperature=None))),
        ),
        (
            FlowSpec(instantiate=InstantiateConfig(max_threads=4)),
            FlowSpec(instantiate=InstantiateConfig(max_threads=32)),
        ),
    ],
)
@pytest.mark.parametrize(
    "round_trip",
    [
        lambda spec: load_spec_data(dump_spec(spec)),
        lambda spec: FlowSpec.model_validate(yaml.safe_load(config_to_yaml(spec))),
    ],
    ids=["dump_spec", "yaml"],
)
def test_explicit_default_over_include_survives_round_trip(
    included: FlowSpec, spec: FlowSpec, round_trip: Callable[[FlowSpec], FlowSpec]
) -> None:
    spec = spec.model_copy(
        update={
            "includes": [included],
            "tasks": [FlowTask(name="local_eval/noop", model="mockllm/model")],
        }
    )
    expected = expand_spec(spec, base_dir=".")
    assert expand_spec(round_trip(spec), base_dir=".") == expected


def test_inspect_objects() -> None:
    flow_file = str(Path(config_dir) / "inspect_objects_flow.py")
    spec = load_spec(flow_file)
    validate_config(spec, "inspect_objects_flow.yaml")


def test_389_tool_config() -> None:
    spec = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=[
            FlowTask(
                name="inspect_evals/mmlu_0_shot",
                solver=FlowAgent(
                    name="some_solver",
                    args={"tools": [add()]},
                ),
            )
        ],
    )
    validate_config(spec, "tool_config_flow.yaml")


def test_419_python_include() -> None:
    config = load_spec(str(Path(__file__).parent / "config" / "python_import_flow.py"))
    validate_config(config, "python_import_flow.yaml")


def test_465_flow_file_should_not_include_itself(recording_console: Console) -> None:
    """Loading a _flow.py file directly should not auto-include itself."""
    load_spec(str(Path(__file__).parent / "config" / "auto" / "_flow.py"))
    out = recording_console.export_text()
    # Remove all whitespace from rich console formatting to handle line wrapping
    out_normalized = "".join(out.split())
    # The _flow.py file should NOT be auto-included when loaded directly
    assert "Auto-include" not in out_normalized


def test_resume_ignores_log_dir_create_unique_override(tmp_path: Path) -> None:
    saved_log_dir = str(tmp_path / "logs" / "2025-01-01T00-00-00")
    write_data(LAST_LOG_DIR_KEY, saved_log_dir)

    spec = FlowSpec(
        log_dir="should_be_overridden",
        store="none",
        tasks=["local_eval/noop"],
    )
    options = ConfigOptions(
        resume=True,
        overrides=["log_dir_create_unique=True"],
    )
    spec = expand_spec(spec, base_dir="./tests/config/", options=options)

    assert spec.log_dir == saved_log_dir


def test_matrix_task_limits() -> None:
    config = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=tasks_matrix(
            task=FlowTask(name="inspect_evals/mmlu_0_shot", model="mockllm/mock-llm"),
            message_limit=[1, 2],
            token_limit=[10, 20],
            time_limit=[1, 2],
            working_limit=[1, 2],
            cost_limit=[0.01, 0.02],
        ),
    )
    validate_config(config, "test_matrix_task_limits.yaml")


def test_options_limit_range_roundtrip() -> None:
    options = FlowOptions.model_validate(model_dump(FlowOptions(limit=(1, 5))))
    assert options.limit == (1, 5)


def test_checkpoint_roundtrip() -> None:
    checkpoints = [
        CheckpointConfig(
            trigger=TokenInterval(every=500_000),
            max_consecutive_failures=3,
            retention="retain",
        ),
        CheckpointConfig(trigger=TurnInterval(every=5)),
        CheckpointConfig(trigger=TimeInterval(every=timedelta(minutes=15))),
        CheckpointConfig(trigger=TimeInterval(every=timedelta(microseconds=10))),
        CheckpointConfig(trigger=Manual()),
        CheckpointConfig(max_consecutive_failures=2),
        CheckpointConfig(
            trigger=Manual(),
            sandbox_paths={
                "default": ["/home/user"],
                "archived": SandboxSnapshotConfig(
                    paths=["/etc"], strategy=ArchiveSnapshots()
                ),
                "restic": SandboxSnapshotConfig(strategy=ResticSnapshots()),
            },
        ),
        True,
        False,
    ]
    for checkpoint in checkpoints:
        task = FlowTask.model_validate(
            model_dump(FlowTask(name="t", checkpoint=checkpoint))
        )
        assert task.checkpoint == checkpoint
        options = FlowOptions.model_validate(
            model_dump(FlowOptions(checkpoint=checkpoint))
        )
        assert options.checkpoint == checkpoint


def test_checkpoint_from_dict() -> None:
    task = FlowTask.model_validate(
        {"name": "t", "checkpoint": {"trigger": {"type": "token", "every": "500k"}}}
    )
    assert task.checkpoint == CheckpointConfig(trigger=TokenInterval(every=500_000))


def test_checkpoint_from_dict_with_explicit_nulls() -> None:
    task = FlowTask.model_validate(
        {
            "name": "t",
            "checkpoint": {
                "trigger": "manual",
                "sandbox_paths": None,
                "retention": None,
            },
        }
    )
    assert task.checkpoint == CheckpointConfig(trigger=Manual())


def test_checkpoint_disabled_normalizes_to_false() -> None:
    task = FlowTask(name="t", checkpoint=CheckpointDisabled())
    assert task.checkpoint is False
    assert FlowTask.model_validate(model_dump(task)).checkpoint is False


def test_checkpoint_from_string() -> None:
    task = FlowTask.model_validate({"name": "t", "checkpoint": "turn:5"})
    assert task.checkpoint == CheckpointConfig(trigger=TurnInterval(every=5))


def test_checkpoint_invalid_value() -> None:
    with pytest.raises(ValidationError):
        FlowTask.model_validate({"name": "t", "checkpoint": 12})
    with pytest.raises(ValidationError):
        FlowOptions.model_validate({"checkpoint": [1, 2]})


def test_checkpoint_unsupported_trigger() -> None:
    checkpoint = CheckpointConfig(trigger=CostInterval(every=1.0))
    with pytest.raises(ValidationError, match="manual, turn, time, or token"):
        FlowTask(name="t", checkpoint=checkpoint)
    with pytest.raises(ValidationError, match="manual, turn, time, or token"):
        FlowOptions(checkpoint=checkpoint)


def test_checkpoint_non_positive_interval() -> None:
    triggers = [
        TurnInterval(every=0),
        TokenInterval(every=-1),
        TimeInterval(every=timedelta(0)),
        TimeInterval(every=timedelta(seconds=-60)),
    ]
    for trigger in triggers:
        with pytest.raises(ValidationError, match="interval must be positive"):
            FlowTask(name="t", checkpoint=CheckpointConfig(trigger=trigger))
        with pytest.raises(ValidationError, match="interval must be positive"):
            FlowOptions(checkpoint=CheckpointConfig(trigger=trigger))
    # the mapping form must hit the same check (upstream _TokenTriggerModel
    # accepts a raw non-positive int `every`)
    with pytest.raises(ValidationError, match="interval must be positive"):
        FlowTask.model_validate(
            {"name": "t", "checkpoint": {"trigger": {"type": "token", "every": 0}}}
        )


def test_checkpoint_invalid_string() -> None:
    with pytest.raises(ValidationError, match="Invalid checkpoint value ''"):
        FlowTask.model_validate({"name": "t", "checkpoint": ""})
    with pytest.raises(ValidationError, match="tokens:500k does not exist"):
        FlowTask.model_validate({"name": "t", "checkpoint": "tokens:500k"})


def test_from_factory() -> None:
    config = FlowSpec(
        log_dir="example_logs",
        options=FlowOptions(limit=1),
        tasks=[
            FlowTask(
                factory=FlowFactory(
                    task_with_params, "contrast", use_system_prompt=True
                ),
                solver=FlowAgent(factory=FlowFactory(my_agent, tools=[add()])),
            )
        ],
    )
    validate_config(config, "test_from_factory.yaml")
