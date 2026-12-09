from logging import getLogger
from typing import Literal

import anyio
from inspect_ai import Task, task
from inspect_ai.dataset import Sample
from inspect_ai.model import Model, get_model
from inspect_ai.solver import Generate, TaskState, solver


@task
def noop() -> Task:
    return Task(
        dataset=[
            Sample(id=1, input="Test sample 1"),
            Sample(id=2, input="Test sample 2"),
        ]
    )


@task
def noop2() -> Task:
    return Task()


@task
def noisy_stdout() -> Task:
    print("noisy-stdout-marker")
    return Task(
        dataset=[
            Sample(id=1, input="Test sample 1"),
            Sample(id=2, input="Test sample 2"),
        ]
    )


@task
def task_with_get_model() -> Task:
    _model = get_model()
    return Task()


@task
def task_with_params(
    subset: Literal["original", "contrast"] = "original",
    use_system_prompt: bool = False,
    grader: list[str | Model | None] | str | Model | None = "openai/gpt-3.5-turbo",
) -> Task:
    task = Task(
        metadata={
            "subset": subset,
            "use_system_prompt": use_system_prompt,
            "grader": grader,
        }
    )
    return task


@task
def task_with_model_roles() -> Task:
    _model1 = get_model(role="mark")
    _model2 = get_model(role="conartist")
    return Task()


@solver
def sleep_for_solver(seconds: int):
    async def solve(state: TaskState, generate: Generate):
        await anyio.sleep(seconds)
        return state

    return solve


@task
def sleep_for_task(seconds: int = 10):
    return Task(
        solver=[sleep_for_solver(seconds=seconds)],
    )


@solver
def _log_at_debug():
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        getLogger("inspect_ai.test_debug_logging").debug(
            "flow-spec-log-level-debug-marker"
        )
        return state

    return solve


@task
def debug_logging_task() -> Task:
    return Task(
        dataset=[Sample(id=1, input="test")],
        solver=[_log_at_debug()],
    )


@solver
def _record_model_credentials():
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        model = get_model()
        state.store.set(
            "received",
            [
                model.api.api_key,
                model.api.base_url,
                model.model_args.get("auth_token"),
                (model.config.extra_headers or {}).get("Authorization"),
            ],
        )
        return state

    return solve


@task
def model_credentials_task() -> Task:
    return Task(
        dataset=[Sample(id=1, input="test")],
        solver=[_record_model_credentials()],
    )
