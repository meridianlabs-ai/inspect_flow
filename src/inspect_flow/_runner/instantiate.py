import threading
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Callable, NamedTuple, Sequence, TypeAlias, TypeVar

from inspect_ai import Epochs, Task, task_with
from inspect_ai._eval.loader import load_tasks, scorer_from_spec
from inspect_ai._eval.task.util import slice_dataset
from inspect_ai._util.file import filesystem
from inspect_ai._util.notgiven import NOT_GIVEN
from inspect_ai._util.notgiven import NotGiven as InspectNotGiven
from inspect_ai._util.path import chdir_python
from inspect_ai._util.registry import (
    registry_kwargs,
    registry_lookup,
)
from inspect_ai.agent import Agent
from inspect_ai.model import Model, ModelRoles, get_model
from inspect_ai.model import model_roles as bound_model_roles
from inspect_ai.model._model import (
    init_active_model,
    init_model_roles,
    resolve_models,
)
from inspect_ai.model._util import resolve_model_roles
from inspect_ai.scorer import Scorer
from inspect_ai.scorer._scorer import ScorerSpec
from inspect_ai.solver import Solver
from inspect_ai.util import registry_create
from pydantic import BaseModel
from rich.progress import Progress, TextColumn
from typing_extensions import Literal

from inspect_flow._display.run_action import RunAction
from inspect_flow._types.flow_types import (
    CreateArgs,
    FlowAgent,
    FlowEpochs,
    FlowFactory,
    FlowModel,
    FlowScorer,
    FlowSolver,
    FlowSpec,
    FlowTask,
    GenerateConfig,
    InstantiateConfig,
    ModelRolesConfig,
    NotGiven,
)
from inspect_flow._util.list_util import is_sequence, sequence_to_list
from inspect_flow._util.not_given import default, default_none, is_set
from inspect_flow._util.pydantic_util import callable_name

SingleSolver: TypeAlias = Solver | Agent | list[Solver]
TaskSpec: TypeAlias = str | FlowTask | Task

_T = TypeVar("_T", bound=BaseModel)
_FR = TypeVar("_FR", bound=Task | Agent | Solver | Scorer | Model)

# inspect_ai's load_tasks and scorer_from_spec call chdir_python internally
# when loading from a file path. chdir_python is process-wide and explicitly
# not thread-safe, so serialize any such call across worker threads.
_chdir_lock = threading.Lock()


class FactoryName(NamedTuple):
    name: str
    args: CreateArgs | None


def _call_factory(
    factory: FlowFactory[_FR] | Callable[..., _FR] | str | None | NotGiven,
    args: CreateArgs | None | NotGiven,
    name: str | None | NotGiven,
) -> _FR | FactoryName | None:
    """Call the factory and return the result, or return FactoryName for registry lookup."""
    if isinstance(factory, FlowFactory):
        if not isinstance(args, NotGiven):
            raise ValueError("args should not be provided when using FlowFactory")
        if isinstance(factory.factory, str):
            return FactoryName(factory.factory, factory.args or None)
        return factory.instantiate()
    if callable(factory):
        return factory(**(args or {}))
    resolved_name = factory if isinstance(factory, str) else name
    if isinstance(resolved_name, str):
        return FactoryName(
            resolved_name, args if not isinstance(args, NotGiven) else None
        )
    return None


def _kwargs(
    type: Literal["model", "solver", "scorer", "agent"],
    args: CreateArgs | None | NotGiven,
    task: FlowTask,
) -> dict[str, Any]:
    base_args = args or {}
    additional_args: CreateArgs = (
        task.extra_args and getattr(task.extra_args, type) or {}
    )
    return registry_kwargs(**{**base_args, **additional_args})


@dataclass
class InstantiatedTask:
    flow_task: FlowTask | None
    task: Task


def get_task_name(task_config: TaskSpec) -> str:
    """Get the display name for a task config."""
    if isinstance(task_config, str):
        return task_config
    if isinstance(task_config, Task):
        return task_config.name or "<unnamed>"
    if isinstance(task_config.name, str):
        return task_config.name
    factory = task_config.factory
    if isinstance(factory, FlowFactory):
        if isinstance(factory.factory, str):
            return factory.factory
        return callable_name(factory.factory)
    if callable(factory):
        return callable_name(factory)
    if isinstance(factory, str):
        return factory
    return "<unnamed>"


def _resolve_instantiate(spec: FlowSpec) -> InstantiateConfig:
    value = spec.instantiate
    if isinstance(value, NotGiven) or value is None:
        return InstantiateConfig()
    if isinstance(value, str):
        return InstantiateConfig(mode=value)
    return value


def _instantiate_one(
    spec: FlowSpec,
    task_config: TaskSpec,
    base_dir: str,
) -> list[InstantiatedTask]:
    tasks = _instantiate_task(spec, task_config, base_dir=base_dir)
    return [
        InstantiatedTask(
            flow_task=task_config if isinstance(task_config, FlowTask) else None,
            task=task,
        )
        for task in tasks
    ]


def instantiate_tasks(spec: FlowSpec, base_dir: str) -> list[InstantiatedTask]:
    task_configs = list(spec.tasks or [])
    if not task_configs:
        return []
    cfg = _resolve_instantiate(spec)
    with RunAction("instantiate") as action:
        progress = Progress(
            TextColumn("[progress.percentage]{task.completed}/{task.total}"),
            TextColumn("[progress.description]{task.description}"),
        )
        action.update(info=progress)
        progress_task = progress.add_task("Instantiating", total=len(task_configs))
        if cfg.mode == "serial":
            results = _instantiate_serial(
                spec, task_configs, base_dir, action, progress, progress_task
            )
        else:
            results = _instantiate_threaded(
                spec, task_configs, base_dir, cfg, action, progress, progress_task
            )
        action.update(info=f"Instantiated {len(results)} tasks")
    return results


def _instantiate_serial(
    spec: FlowSpec,
    task_configs: list[TaskSpec],
    base_dir: str,
    action: RunAction,
    progress: Progress,
    progress_task: Any,
) -> list[InstantiatedTask]:
    results: list[InstantiatedTask] = []
    for task_config in task_configs:
        task_name = get_task_name(task_config)
        with action.error_context(task_name):
            progress.update(progress_task, description=f"[cyan]{task_name}[/cyan]")
            results.extend(_instantiate_one(spec, task_config, base_dir))
        progress.advance(progress_task)
    return results


@dataclass(frozen=True)
class _IndexedSpec:
    position: int
    spec: TaskSpec


# A unit is the work given to one worker: a single spec under "parallel",
# or all specs sharing a task name under "by_task".
_Unit: TypeAlias = list[_IndexedSpec]


def _instantiate_threaded(
    spec: FlowSpec,
    task_configs: list[TaskSpec],
    base_dir: str,
    cfg: InstantiateConfig,
    action: RunAction,
    progress: Progress,
    progress_task: Any,
) -> list[InstantiatedTask]:
    indexed = [
        _IndexedSpec(position, task_config)
        for position, task_config in enumerate(task_configs)
    ]
    if cfg.mode == "parallel":
        units: list[_Unit] = [[item] for item in indexed]
    else:
        groups: dict[str, _Unit] = {}
        for item in indexed:
            groups.setdefault(get_task_name(item.spec), []).append(item)
        units = list(groups.values())

    def run_unit(unit: _Unit) -> dict[int, list[InstantiatedTask]]:
        unit_results: dict[int, list[InstantiatedTask]] = {}
        for item in unit:
            unit_results[item.position] = _instantiate_one(spec, item.spec, base_dir)
            progress.advance(progress_task)
        return unit_results

    max_workers = max(1, min(cfg.max_threads, len(units)))
    progress.update(progress_task, description=f"[cyan]{cfg.mode}[/cyan]")
    results_by_position: dict[int, list[InstantiatedTask]] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures: dict[Future[dict[int, list[InstantiatedTask]]], str] = {
            executor.submit(run_unit, unit): get_task_name(unit[0].spec)
            for unit in units
        }
        for fut in as_completed(futures):
            try:
                results_by_position.update(fut.result())
            except BaseException:
                task_name = futures[fut]
                for other in futures:
                    other.cancel()
                with action.error_context(task_name):
                    raise

    return [
        result
        for position in sorted(results_by_position)
        for result in results_by_position[position]
    ]


def _create_model(task: FlowTask, model: FlowModel | Model) -> Model:
    if isinstance(model, Model):
        return model
    result = _call_factory(model.factory, model.model_args, model.name)
    if isinstance(result, Model):
        return result
    if not isinstance(result, FactoryName):
        raise ValueError(f"Model name is required. Model: {model}")
    return get_model(
        model=result.name,
        role=default_none(model.role),
        config=model.config or GenerateConfig(),
        base_url=default_none(model.base_url),
        api_key=default_none(model.api_key),
        memoize=default(model.memoize, True),
        **_kwargs("model", result.args, task),
    )


def _create_role_model(task: FlowTask, model: str | FlowModel | Model) -> str | Model:
    if isinstance(model, FlowModel):
        return _create_model(task=task, model=model)
    return model


def _create_model_roles(task: FlowTask, model_roles: ModelRolesConfig) -> ModelRoles:
    roles: dict[str, str | Model | list[str | Model]] = {}
    for role, value in model_roles.items():
        if is_sequence(value):
            roles[role] = [_create_role_model(task, m) for m in value]
        else:
            roles[role] = _create_role_model(task, value)
    return roles


def _create_single_scorer(task: FlowTask, scorer: str | FlowScorer | Scorer) -> Scorer:
    if isinstance(scorer, Scorer):
        return scorer
    if isinstance(scorer, str):
        scorer = FlowScorer(name=scorer)
    result = _call_factory(scorer.factory, scorer.args, scorer.name)
    if isinstance(result, Scorer):
        return result
    if not isinstance(result, FactoryName):
        raise ValueError(f"Scorer name is required. Scorer: {scorer}")
    # scorer_from_spec chdirs into the scorer file's directory when given a
    # file path. Skip the lock for already-registered scorers so user @scorer
    # code can run in parallel.
    spec = ScorerSpec(scorer=result.name)
    kwargs = _kwargs("scorer", result.args, task)
    if registry_lookup("scorer", result.name) is not None:
        return scorer_from_spec(spec, task_path=None, **kwargs)
    with _chdir_lock:
        return scorer_from_spec(spec, task_path=None, **kwargs)


def _create_scorer(
    task: FlowTask,
    scorer: str
    | FlowScorer
    | Scorer
    | Sequence[str | FlowScorer | Scorer]
    | None
    | NotGiven,
) -> Scorer | Sequence[Scorer] | None | InspectNotGiven:
    if isinstance(scorer, NotGiven):
        return NOT_GIVEN
    if scorer is None:
        return None
    if isinstance(scorer, Scorer):
        return scorer
    if isinstance(scorer, str | FlowScorer):
        return _create_single_scorer(task, scorer)
    return [_create_single_scorer(task, single_solver) for single_solver in scorer]


def _create_single_solver(task: FlowTask, solver: str | FlowSolver | Solver) -> Solver:
    if isinstance(solver, Solver):
        return solver
    if not isinstance(solver, FlowSolver):
        raise ValueError(f"Solver should have been resolved. Solver: {solver}")
    result = _call_factory(solver.factory, solver.args, solver.name)
    if isinstance(result, Solver):
        return result
    if not isinstance(result, FactoryName):
        raise ValueError(f"Solver name is required. Solver: {solver}")
    return registry_create(
        type="solver", name=result.name, **_kwargs("solver", result.args, task)
    )


def _create_agent(task: FlowTask, agent: FlowAgent) -> Agent:
    result = _call_factory(agent.factory, agent.args, agent.name)
    if isinstance(result, Agent):
        return result
    if not isinstance(result, FactoryName):
        raise ValueError(f"Agent name is required. Agent: {agent}")
    return registry_create(
        type="agent", name=result.name, **_kwargs("agent", result.args, task)
    )


def _create_solver(
    task: FlowTask,
    solver: FlowSolver
    | Solver
    | FlowAgent
    | Agent
    | Sequence[str | FlowSolver | Solver],
) -> SingleSolver:
    if isinstance(solver, FlowSolver):
        return _create_single_solver(task, solver)
    if isinstance(solver, FlowAgent):
        return _create_agent(task, solver)
    if not isinstance(solver, Sequence):
        return solver
    return [_create_single_solver(task, single_solver) for single_solver in solver]


def _instantiate_task(spec: FlowSpec, flow_task: TaskSpec, base_dir: str) -> list[Task]:
    if isinstance(flow_task, Task):
        return [flow_task]
    if (
        spec.defaults
        or not isinstance(flow_task, FlowTask)
        or isinstance(flow_task.model, str)
        or isinstance(flow_task.solver, str)
    ):
        raise ValueError("config must be resolved before calling instantiate_task")

    model = (
        _create_model(flow_task, flow_task.model)
        if flow_task.model
        else resolve_models(NOT_GIVEN)[0]
    )
    scorer = _create_scorer(flow_task, flow_task.scorer)
    solver = (
        _create_solver(flow_task, flow_task.solver) if flow_task.solver else NOT_GIVEN
    )
    if model:
        init_active_model(model, model.config)
    model_roles = (
        resolve_model_roles(_create_model_roles(flow_task, flow_task.model_roles))
        if flow_task.model_roles
        else None
    )
    # as in inspect eval, so tasks that read model roles while built see them;
    # restored after so they do not reach the next task's setup
    previous_roles = bound_model_roles()
    init_model_roles(model_roles or {})
    try:
        tasks = _create_task(flow_task, base_dir=base_dir)
    finally:
        init_model_roles(previous_roles)

    # Try to preserve the task name provided in the flow_task, but if a file with multiple tasks is provided need to use the default names to ensure there are not duplicates.
    task_name = flow_task.name if len(tasks) == 1 else NOT_GIVEN

    for task in tasks:
        if is_set(flow_task.version) and flow_task.version != task.version:
            raise ValueError(
                f"Task version mismatch for '{task.name}': flow config specifies "
                f"version {flow_task.version!r} but the loaded task has version "
                f"{task.version!r}"
            )

        if is_set(flow_task.sample_id):
            task.dataset = slice_dataset(
                task.dataset,
                limit=None,
                sample_id=sequence_to_list(flow_task.sample_id),
            )

        epochs = flow_task.epochs
        if isinstance(epochs, FlowEpochs):
            epochs = Epochs(
                epochs=epochs.epochs,
                reducer=sequence_to_list(epochs.reducer),
            )

        _V = TypeVar("_V")

        def ng(value: _V | NotGiven) -> _V | InspectNotGiven:
            return NOT_GIVEN if isinstance(value, NotGiven) else value

        tags = (
            list(flow_task.tags)
            if isinstance(flow_task.tags, Sequence)
            else flow_task.tags
        )

        metadata = flow_task.metadata
        if isinstance(metadata, dict) and task.metadata:
            metadata = task.metadata | metadata

        task_with(
            task,
            # dataset= Not Supported
            # setup= Not Supported
            solver=solver,
            # cleanup= Not Supported
            scorer=scorer,
            # metrics= Not Supported
            headline_metric=ng(flow_task.headline_metric),
            model=model,
            config=ng(flow_task.config),
            model_roles=NOT_GIVEN if model_roles is None else model_roles,
            sandbox=ng(flow_task.sandbox),
            approval=ng(flow_task.approval),
            review=ng(flow_task.review),
            epochs=ng(epochs),
            fail_on_error=ng(flow_task.fail_on_error),
            continue_on_fail=ng(flow_task.continue_on_fail),
            score_on_error=ng(flow_task.score_on_error),
            checkpoint=ng(flow_task.checkpoint),
            message_limit=ng(flow_task.message_limit),
            token_limit=ng(flow_task.token_limit),
            turn_limit=ng(flow_task.turn_limit),
            time_limit=ng(flow_task.time_limit),
            working_limit=ng(flow_task.working_limit),
            cost_limit=ng(flow_task.cost_limit),
            early_stopping=ng(flow_task.early_stopping),
            max_samples=ng(flow_task.max_samples),
            name=ng(task_name),
            description=ng(flow_task.description),
            metadata=ng(metadata),
            tags=ng(tags),
        )
    return tasks


def _create_task(task: FlowTask, base_dir: str) -> list[Task]:
    result = _call_factory(task.factory, task.args, task.name)
    if isinstance(result, Task):
        return [result]
    if not isinstance(result, FactoryName):
        raise ValueError(f"Task name is required. Task: {task}")

    task_args = registry_kwargs(**(result.args or {}))
    # If the task is already registered, load_tasks dispatches straight to
    # task_create with no chdir, so user @task code can run concurrently.
    # Otherwise we must serialize because load_tasks uses chdir_python.
    if registry_lookup("task", result.name) is not None:
        tasks = load_tasks(task_specs=[result.name], task_args=task_args)
    else:
        with _chdir_lock:
            if filesystem(base_dir).is_local():
                with chdir_python(base_dir):
                    tasks = load_tasks(task_specs=[result.name], task_args=task_args)
            else:
                tasks = load_tasks(task_specs=[result.name], task_args=task_args)
    if not tasks:
        raise LookupError(f"No tasks found for name: {result.name}")
    return tasks
