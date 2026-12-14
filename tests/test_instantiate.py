import threading
import time
from typing import Any

import pytest
from botocore.client import BaseClient
from inspect_ai import Task, task
from inspect_ai.agent import Agent, AgentState, agent
from inspect_ai.log import HeadlineMetric
from inspect_ai.model import Model, ModelAPI, get_model, model_roles, modelapi
from inspect_ai.model._providers.mockllm import MockLLM
from inspect_ai.review._policy import ReviewerPolicyConfig, ReviewPolicyConfig
from inspect_ai.scorer._reducer.registry import reducer_log_name
from inspect_ai.util import CheckpointConfig, SandboxEnvironmentSpec, TokenInterval
from inspect_flow._config.load import expand_spec
from inspect_flow._runner.instantiate import instantiate_tasks
from inspect_flow._types.flow_types import (
    FlowAgent,
    FlowDefaults,
    FlowEpochs,
    FlowExtraArgs,
    FlowFactory,
    FlowModel,
    FlowScorer,
    FlowSolver,
    FlowSpec,
    FlowTask,
    InstantiateConfig,
)
from inspect_flow._util.pydantic_util import model_dump
from rich.console import Console

from tests.local_eval.src.local_eval.tools import add

task_name = "tests/local_eval/src/local_eval/noop.py@noop"  # task from a file relative to the base_dir


def test_task_not_resolved() -> None:
    for spec in [
        FlowSpec(tasks=[task_name]),
        FlowSpec(defaults=FlowDefaults(), tasks=[FlowTask(name=task_name)]),
        FlowSpec(tasks=[FlowTask(name=task_name, model="mockllm/mock-llm")]),
        FlowSpec(tasks=[FlowTask(name=task_name, solver="inspect/solver")]),
    ]:
        with pytest.raises(ValueError) as e:
            instantiate_tasks(spec=spec, base_dir=".")
        assert "config must be resolved before calling instantiate_task" in str(e.value)


def test_missing_model_name() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name=task_name, model=FlowModel()),
        ]
    )
    with pytest.raises(ValueError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "Model name is required." in str(e.value)


def test_missing_scorer_name() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name=task_name, scorer=FlowScorer()),
        ]
    )
    with pytest.raises(ValueError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "Scorer name is required." in str(e.value)


def test_none_scorer() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name=task_name, scorer=None),
        ]
    )
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    assert tasks[0].task.scorer is None


def test_unresolved_solver() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name=task_name, solver=["inspect/solver"]),
        ]
    )
    with pytest.raises(ValueError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "Solver should have been resolved. Solver: inspect/solver" in str(e.value)


def test_missing_solver_name() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name=task_name, solver=FlowSolver()),
        ]
    )
    with pytest.raises(ValueError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "Solver name is required." in str(e.value)


def test_missing_agent_name() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name=task_name, solver=FlowAgent()),
        ]
    )
    with pytest.raises(ValueError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "Agent name is required." in str(e.value)


def test_flow_epochs() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name=task_name, epochs=FlowEpochs(epochs=3, reducer="median")),
        ]
    )
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    assert tasks[0].task.epochs == 3
    assert tasks[0].task.epochs_reducer
    assert reducer_log_name(tasks[0].task.epochs_reducer[0]) == "median"


def test_task_limits_and_flags() -> None:
    checkpoint = CheckpointConfig(trigger=TokenInterval(every=500_000))
    review = ReviewPolicyConfig(
        reviewers=[ReviewerPolicyConfig(name="human", tools="*")]
    )
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name=task_name,
                turn_limit=5,
                token_limit="1M",
                score_on_error=True,
                max_samples=3,
                checkpoint=checkpoint,
                review=review,
                headline_metric="accuracy_scorer",
                description="Answer the question.",
            ),
        ]
    )
    spec = FlowSpec.model_validate(model_dump(spec))
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    task = tasks[0].task
    assert task.turn_limit == 5
    assert task.token_limit == 1_000_000
    assert task.score_on_error is True
    assert task.max_samples == 3
    assert task.checkpoint == checkpoint
    assert task.review is not None
    assert [policy.tools for policy in task.review] == ["*"]
    assert task.headline_metric == HeadlineMetric(scorer="accuracy_scorer")
    assert task.description == "Answer the question."


def test_expanded_spec_keeps_tuple_sandbox() -> None:
    spec = FlowSpec(
        tasks=[FlowTask(name=task_name, sandbox=("docker", "compose.yaml"))]
    )
    spec = expand_spec(spec, base_dir=".")
    assert spec.tasks
    assert isinstance(spec.tasks[0], FlowTask)
    assert spec.tasks[0].sandbox == ("docker", "compose.yaml")
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert tasks[0].task.sandbox == SandboxEnvironmentSpec(
        type="docker", config="compose.yaml"
    )


def test_file_not_found() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name="missing_file.py@task_name"),
        ]
    )
    with pytest.raises(FileNotFoundError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "No such file or directory:" in str(e.value)
    assert "missing_file.py" in str(e.value)


def test_missing_task_name() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(),
        ]
    )
    with pytest.raises(ValueError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "Task name is required." in str(e.value)


def test_missing_task() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name="unregistered_task"),
        ]
    )
    with pytest.raises(LookupError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "unregistered_task" in str(e.value)


def test_agent_tools() -> None:
    agent_tools = None

    @agent
    def my_agent(tools: list[Any]) -> Agent:
        nonlocal agent_tools
        agent_tools = tools

        async def execute(state: AgentState) -> AgentState:
            return state

        return execute

    spec = FlowSpec(
        tasks=[
            FlowTask(
                name=task_name,
                solver=FlowAgent(
                    name="my_agent",
                    args={"tools": [add()]},
                ),
            )
        ],
    )
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    assert tasks[0].task.solver
    assert agent_tools is not None
    assert len(agent_tools) == 1
    assert callable(agent_tools[0])
    assert agent_tools[0].__qualname__ == "add.<locals>.execute"

    # Test that dumping and re-loading the spec works
    agent_tools = None
    dump = model_dump(spec)
    spec = FlowSpec.model_validate(dump)
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    assert tasks[0].task.solver
    assert agent_tools is not None
    assert len(agent_tools) == 1
    assert callable(agent_tools[0])
    assert agent_tools[0].__qualname__ == "add.<locals>.execute"


def test_additional_args_agent_tools() -> None:
    agent_tools = None

    @agent
    def my_agent(tools: list[Any]) -> Agent:
        nonlocal agent_tools
        agent_tools = tools

        async def execute(state: AgentState) -> AgentState:
            return state

        return execute

    spec = FlowSpec(
        tasks=[
            FlowTask(
                name=task_name,
                extra_args=FlowExtraArgs(agent={"tools": [add()]}),
                solver=FlowAgent(name="my_agent"),
            )
        ],
    )
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    assert tasks[0].task.solver
    assert agent_tools is not None
    assert len(agent_tools) == 1
    assert callable(agent_tools[0])
    assert agent_tools[0].__qualname__ == "add.<locals>.execute"


def test_additional_args_agent_tools_dict() -> None:
    agent_tools = None

    @agent
    def my_agent(model: Model, tools: dict[str, list[Any]]) -> Agent:
        assert model.name == "mock-llm1"
        nonlocal agent_tools
        agent_tools = tools

        async def execute(state: AgentState) -> AgentState:
            return state

        return execute

    spec = FlowSpec(
        tasks=[
            FlowTask(
                name=task_name,
                extra_args=FlowExtraArgs(
                    agent={
                        "model": get_model("mockllm/mock-llm1"),
                        "tools": {"math": [add()]},
                    }
                ),
                solver=FlowAgent(name="my_agent"),
            )
        ],
    )
    dump = model_dump(spec)
    spec = FlowSpec.model_validate(dump)
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    assert tasks[0].task.solver
    assert agent_tools is not None
    assert len(agent_tools) == 1
    assert callable(agent_tools["math"][0])
    assert agent_tools["math"][0].__qualname__ == "add.<locals>.execute"


def test_instantiate_s3(mock_s3: BaseClient) -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(factory="./tests/local_eval/src/local_eval/noop.py@noop"),
        ]
    )
    tasks = instantiate_tasks(spec=spec, base_dir="s3://test-bucket/configs/")
    assert len(tasks) == 1
    assert tasks[0].task.name == "noop"


def test_tags() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name=task_name, tags=["foo", "bar"]),
        ]
    )
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    assert tasks[0].task.tags == ["foo", "bar"]


def test_factory_str() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(factory=FlowFactory(factory=task_name)),
        ]
    )
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    assert tasks[0].task.name == "noop"


@task
def versioned_task() -> Task:
    return Task(version=2)


def test_version_match() -> None:
    spec = FlowSpec(tasks=[FlowTask(name="versioned_task", version=2)])
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks) == 1
    assert tasks[0].task.version == 2


def test_version_mismatch_raises() -> None:
    spec = FlowSpec(tasks=[FlowTask(name="versioned_task", version=1)])
    with pytest.raises(ValueError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "Task version mismatch for 'versioned_task'" in str(e.value)
    assert "version 1" in str(e.value)
    assert "version 2" in str(e.value)


def test_version_not_set_preserves_loaded_version() -> None:
    spec = FlowSpec(tasks=[FlowTask(name="versioned_task")])
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert tasks[0].task.version == 2


@task
def metadata_task() -> Task:
    return Task(metadata={"source": "task", "requires": "tools"})


@pytest.mark.parametrize(
    ("flow_task", "expected"),
    [
        pytest.param(
            FlowTask(name="metadata_task", metadata={"variant": "a"}),
            {"source": "task", "requires": "tools", "variant": "a"},
            id="merged",
        ),
        pytest.param(
            FlowTask(name="metadata_task", metadata={"source": "flow"}),
            {"source": "flow", "requires": "tools"},
            id="flow_wins_on_clash",
        ),
        pytest.param(
            FlowTask(name="metadata_task", metadata={}),
            {"source": "task", "requires": "tools"},
            id="empty_preserves_task_metadata",
        ),
        pytest.param(
            FlowTask(name="metadata_task"),
            {"source": "task", "requires": "tools"},
            id="not_set_preserves_task_metadata",
        ),
        pytest.param(
            FlowTask(name="metadata_task", metadata=None),
            None,
            id="none_clears_task_metadata",
        ),
        pytest.param(
            FlowTask(name="versioned_task", metadata={"variant": "a"}),
            {"variant": "a"},
            id="task_without_metadata",
        ),
        pytest.param(
            FlowTask(name="versioned_task"),
            None,
            id="no_metadata",
        ),
    ],
)
def test_metadata_merged_with_task_metadata(
    flow_task: FlowTask, expected: dict[str, Any] | None
) -> None:
    tasks = instantiate_tasks(spec=FlowSpec(tasks=[flow_task]), base_dir=".")
    assert tasks[0].task.metadata == expected


@task
def model_roles_task() -> Task:
    return Task(metadata={role: str(m) for role, m in model_roles().items()})


def test_model_roles_bound_while_task_is_built() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name="model_roles_task", model_roles={"grader": "mockllm/grader"}),
            FlowTask(
                name="model_roles_task",
                model=FlowModel(name="mockllm/second-model", role="grader"),
            ),
        ]
    )
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    assert [t.task.metadata for t in tasks] == [{"grader": "mockllm/grader"}, {}]
    # the first task's grader role must not replace the second task's model
    assert str(tasks[1].task.model) == "mockllm/second-model"
    assert model_roles() == {}


def test_model_roles_restored_when_task_build_fails() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="instantiate_error_task",
                model_roles={"grader": "mockllm/grader"},
            )
        ]
    )
    with pytest.raises(ValueError, match="Instantiation Error"):
        instantiate_tasks(spec=spec, base_dir=".")
    assert model_roles() == {}


class ActiveModelProbe(MockLLM):
    def __init__(self, model_name: str, **kwargs: Any) -> None:
        super().__init__(model_name, **kwargs)
        self.active_model = str(get_model())


@modelapi(name="active_model_probe")
def active_model_probe() -> type[ModelAPI]:
    return ActiveModelProbe


def test_role_provider_sees_task_model() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="model_roles_task",
                model=FlowModel(name="mockllm/task-model"),
                model_roles={"grader": "active_model_probe/grader"},
            )
        ]
    )
    tasks = instantiate_tasks(spec=spec, base_dir=".")
    grader = (tasks[0].task.model_roles or {})["grader"]
    assert isinstance(grader, Model) and isinstance(grader.api, ActiveModelProbe)
    assert grader.api.active_model == "mockllm/task-model"


def test_role_provider_registered_by_task_file_is_refused() -> None:
    # roles are bound before the task file is imported, as in inspect eval
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="tests/fixtures/task_file_provider.py@task_file_provider_task",
                model_roles={"grader": "task_file_provider/grader"},
            )
        ]
    )
    with pytest.raises(ValueError, match="task_file_provider.*not recognized"):
        instantiate_tasks(spec=spec, base_dir=".")


@task
def instantiate_error_task() -> Task:
    raise ValueError("Instantiation Error")


def test_534_instantiate_error(recording_console: Console) -> None:
    spec = FlowSpec(tasks=[FlowTask(name="instantiate_error_task")])
    with pytest.raises(ValueError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert "Instantiation Error" in str(e.value)
    out = recording_console.export_text()
    assert "Instantiation Error" in out
    assert "instantiate_error_task" in out


@pytest.mark.parametrize("instantiate", ["serial", "by_task", "parallel", None])
def test_instantiate_modes_preserve_order(instantiate: Any) -> None:
    tasks_in = [FlowTask(name=task_name, tags=[f"tag-{i}"]) for i in range(5)]
    spec = FlowSpec(tasks=tasks_in, instantiate=instantiate)
    tasks_out = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks_out) == len(tasks_in)
    assert [t.task.tags for t in tasks_out] == [[f"tag-{i}"] for i in range(5)]


def test_instantiate_parallel_runs_concurrently() -> None:
    barrier = threading.Barrier(3, timeout=10)

    @task
    def barrier_task() -> Task:
        barrier.wait()
        return Task()

    spec = FlowSpec(
        tasks=[FlowTask(name="barrier_task") for _ in range(3)],
        instantiate="parallel",
    )
    start = time.monotonic()
    tasks_out = instantiate_tasks(spec=spec, base_dir=".")
    elapsed = time.monotonic() - start
    assert len(tasks_out) == 3
    assert elapsed < 10  # barrier would have timed out if serial


def test_instantiate_by_task_serializes_within_name() -> None:
    a_inflight = 0
    a_max_concurrent = 0
    lock = threading.Lock()
    a_started = threading.Event()
    b_started = threading.Event()

    @task
    def by_task_a() -> Task:
        nonlocal a_inflight, a_max_concurrent
        with lock:
            a_inflight += 1
            a_max_concurrent = max(a_max_concurrent, a_inflight)
        a_started.set()
        # The first `a` waits for `b` to start before exiting, proving that `a`
        # and `b` run concurrently. Later `a`s see b_started already set.
        b_started.wait(timeout=10)
        with lock:
            a_inflight -= 1
        return Task()

    @task
    def by_task_b() -> Task:
        a_started.wait(timeout=10)
        b_started.set()
        return Task()

    spec = FlowSpec(
        tasks=[
            FlowTask(name="by_task_a"),
            FlowTask(name="by_task_a"),
            FlowTask(name="by_task_a"),
            FlowTask(name="by_task_b"),
        ],
        instantiate="by_task",
    )
    tasks_out = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks_out) == 4
    assert a_max_concurrent == 1
    assert b_started.is_set()


def test_instantiate_parallel_fail_fast(recording_console: Console) -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name=task_name),
            FlowTask(name="instantiate_error_task"),
            FlowTask(name=task_name),
        ],
        instantiate="parallel",
    )
    with pytest.raises(ValueError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    # The original ValueError is re-raised unchanged so callers can pattern-match
    # on its type and args. The failing task name is surfaced via the display.
    assert "Instantiation Error" in str(e.value)
    out = recording_console.export_text()
    assert "instantiate_error_task" in out


class _TwoArgError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@task
def two_arg_error_task() -> Task:
    raise _TwoArgError(42, "boom")


def test_instantiate_parallel_preserves_exception_type() -> None:
    """Regression: parallel mode used to call type(e)(f'{name}: {e}'), which
    only works for exceptions accepting a single string arg."""
    spec = FlowSpec(
        tasks=[FlowTask(name="two_arg_error_task")],
        instantiate="parallel",
    )
    with pytest.raises(_TwoArgError) as e:
        instantiate_tasks(spec=spec, base_dir=".")
    assert e.value.code == 42
    assert e.value.message == "boom"


def test_instantiate_config_max_threads() -> None:
    spec = FlowSpec(
        tasks=[FlowTask(name=task_name) for _ in range(3)],
        instantiate=InstantiateConfig(mode="parallel", max_threads=2),
    )
    tasks_out = instantiate_tasks(spec=spec, base_dir=".")
    assert len(tasks_out) == 3
