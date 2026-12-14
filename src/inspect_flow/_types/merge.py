from typing import Any, Mapping, TypeVar

from pydantic import BaseModel
from pydantic_core import to_jsonable_python

from inspect_flow._types.flow_types import (
    FlowAgent,
    FlowModel,
    FlowSolver,
    FlowTask,
    GenerateConfig,
)
from inspect_flow._util.pydantic_util import model_dump


def to_dict(input: Any) -> dict[str, Any]:
    if isinstance(input, Mapping):
        return dict(input)
    if isinstance(input, BaseModel):
        return model_dump(input)
    return to_jsonable_python(input, exclude_none=True)


def _merge_dicts(base_dict: dict[str, Any], add_dict: dict[str, Any]) -> dict[str, Any]:
    return base_dict | add_dict


def _merge(base: Any, add: Any) -> dict[str, Any]:
    return _merge_dicts(to_dict(base), to_dict(add))


# Note that current recursive merges do not go deeper than one level
_RECURSIVE_KEYS = {"config", "flow_metadata"}


_T = TypeVar("_T", FlowAgent, GenerateConfig, FlowModel, FlowSolver, FlowTask)


def merge_recursive(
    base: _T | Mapping[str, Any],
    add: _T | Mapping[str, Any],
) -> dict[str, Any]:
    base_dict = to_dict(base)
    add_dict = to_dict(add)
    result = _merge_dicts(base_dict, add_dict)
    for key in _RECURSIVE_KEYS:
        if (add_value := add_dict.get(key)) and (base_value := base_dict.get(key)):
            result[key] = _merge(base_value, add_value)
    return result


def merge(base: _T, add: _T) -> _T:
    """Merge two flow objects, with `add` values overriding `base` values.

    Only explicitly set fields in `add` override `base` — unset fields
    (defaulting to `NotGiven`) are ignored. Nested fields like `config`
    and `flow_metadata` are merged recursively rather than replaced.

    Live Inspect objects in untyped fields such as `args` are serialized as
    Inspect records them in its logs, so settings Inspect does not record are
    lost. A credential Inspect redacts, or an `aws_*` arg that is not `None`
    of a live `Model` passed directly, is written as `<redacted>`, and a model
    rebuilt from such a value fails, when it is created or at its first
    generate. A live `Model` held by a registered object such as a tool loses
    its `aws_*` args before Flow sees them, so a model rebuilt from it
    silently uses the environment's. Supply these settings through
    environment variables instead.

    Example:
        ```python
        base = FlowModel(name="openai/gpt-4o", config=GenerateConfig(temperature=0.3))
        override = FlowModel(config=GenerateConfig(top_p=0.8))
        result = merge(base, override)
        # result.name == "openai/gpt-4o"
        # result.config.temperature == 0.3
        # result.config.top_p == 0.8
        ```

    Args:
        base: The base object providing default values.
        add: The object to merge into the base. Only explicitly set fields
            override those in `base`.
    """
    return type(base).model_validate(merge_recursive(base, add), extra="forbid")
