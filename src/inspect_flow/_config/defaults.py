from typing import Any, Sequence, TypeVar

from inspect_ai import Task
from inspect_ai.agent import Agent
from inspect_ai.model import Model
from inspect_ai.solver import Solver
from pydantic import BaseModel

from inspect_flow._types.flow_types import (
    FlowAgent,
    FlowDefaults,
    FlowModel,
    FlowSolver,
    FlowSpec,
    FlowTask,
    GenerateConfig,
    ModelRolesConfig,
    NotGiven,
    not_given,
)
from inspect_flow._util.list_util import is_sequence

_T = TypeVar("_T", bound=BaseModel)


def apply_defaults(spec: FlowSpec) -> FlowSpec:
    expanded_tasks = [_apply_task_defaults(spec, task) for task in spec.tasks or []]

    return spec.model_copy(
        update={
            "tasks": expanded_tasks,
            "defaults": not_given,
        }
    )


def _merge_default_into_config(config: _T, defaults: _T) -> _T:
    """Merge default values into config, preserving config's existing values.

    Only updates fields in config that are not set (i.e., are not_given), except
    that GenerateConfig values are merged field by field.
    Uses model_copy to preserve non-serializable objects.
    """
    updates: dict[str, Any] = {}
    for field_name in type(defaults).model_fields:
        default_value = getattr(defaults, field_name)
        config_value = getattr(config, field_name)
        # Only use default if config value is not_given and default is set
        if isinstance(config_value, NotGiven) and not isinstance(
            default_value, NotGiven
        ):
            updates[field_name] = default_value
        elif isinstance(config_value, GenerateConfig) and isinstance(
            default_value, GenerateConfig
        ):
            updates[field_name] = default_value.merge(config_value)
    if updates:
        return config.model_copy(update=updates)
    return config


def _merge_defaults(
    config: _T,
    defaults: _T | None | NotGiven,
    prefix_defaults: dict[str, _T] | None | NotGiven,
) -> _T:
    if not defaults and not prefix_defaults:
        return config

    config_name = getattr(config, "name", None)
    if isinstance(config_name, NotGiven):
        config_name = None

    if prefix_defaults:
        # Filter the prefix defaults to only those that match the config name
        filtered_prefix_defaults = {
            prefix: prefix_default
            for prefix, prefix_default in prefix_defaults.items()
            if config_name and config_name.startswith(prefix)
        }
        # Sort prefixes by length descending to match longest prefix first
        sorted_prefix_defaults = dict(
            sorted(filtered_prefix_defaults.items(), key=lambda item: -len(item[0]))
        )
        for vals in sorted_prefix_defaults.values():
            config = _merge_default_into_config(config, vals)

    if defaults:
        config = _merge_default_into_config(config, defaults)

    return config


def _apply_model_defaults(
    model: str | FlowModel | Model, spec: FlowSpec
) -> FlowModel | Model:
    if isinstance(model, Model):
        return model
    if isinstance(model, str):
        model = FlowModel(name=model)
    defaults = spec.defaults or FlowDefaults()
    return _merge_defaults(model, defaults.model, defaults.model_prefix)


def _apply_role_model_defaults(
    model: str | FlowModel | Model, spec: FlowSpec
) -> str | FlowModel | Model:
    if isinstance(model, FlowModel):
        return _apply_model_defaults(model=model, spec=spec)
    return model


def _apply_model_roles_defaults(
    model_roles: ModelRolesConfig, spec: FlowSpec
) -> ModelRolesConfig:
    roles: dict[str, str | FlowModel | Model | list[str | FlowModel | Model]] = {}
    for role, value in model_roles.items():
        if is_sequence(value):
            roles[role] = [_apply_role_model_defaults(m, spec) for m in value]
        else:
            roles[role] = _apply_role_model_defaults(value, spec)
    return roles


def _apply_single_solver_defaults(
    solver: str | FlowSolver | Solver, spec: FlowSpec
) -> FlowSolver | Solver:
    if isinstance(solver, Solver):
        return solver
    if isinstance(solver, str):
        solver = FlowSolver(name=solver)
    defaults = spec.defaults or FlowDefaults()
    return _merge_defaults(solver, defaults.solver, defaults.solver_prefix)


def _apply_agent_defaults(agent: FlowAgent, spec: FlowSpec) -> FlowAgent:
    defaults = spec.defaults or FlowDefaults()
    return _merge_defaults(agent, defaults.agent, defaults.agent_prefix)


def _apply_solver_defaults(
    solver: str
    | FlowSolver
    | Sequence[str | FlowSolver | Solver]
    | FlowAgent
    | Agent
    | Solver,
    spec: FlowSpec,
) -> FlowSolver | list[FlowSolver | Solver] | FlowAgent | Solver | Agent:
    if isinstance(solver, str | FlowSolver):
        return _apply_single_solver_defaults(solver, spec)
    if isinstance(solver, FlowAgent):
        return _apply_agent_defaults(solver, spec)
    if isinstance(solver, Sequence):
        return [
            _apply_single_solver_defaults(single_config, spec)
            for single_config in solver
        ]
    return solver


def _apply_task_defaults(
    spec: FlowSpec, task: str | FlowTask | Task
) -> FlowTask | Task:
    if isinstance(task, Task):
        return task
    if isinstance(task, str):
        task = FlowTask(name=task)

    defaults = spec.defaults or FlowDefaults()
    task = _merge_defaults(task, defaults.task, defaults.task_prefix)
    model = _apply_model_defaults(task.model, spec) if task.model else not_given
    solver = _apply_solver_defaults(task.solver, spec) if task.solver else not_given
    model_roles = (
        _apply_model_roles_defaults(task.model_roles, spec)
        if task.model_roles
        else not_given
    )
    generate_config = defaults.config or GenerateConfig()
    if task.config:
        generate_config = generate_config.merge(task.config)
    if model and model.config:
        generate_config = generate_config.merge(model.config)
    if generate_config == GenerateConfig():
        generate_config = not_given
    return task.model_copy(
        update={
            "model": model,
            "solver": solver,
            "model_roles": model_roles,
            "config": generate_config,
        }
    )
