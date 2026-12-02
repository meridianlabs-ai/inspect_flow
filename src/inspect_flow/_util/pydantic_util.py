from collections.abc import Callable
from typing import Any

from inspect_ai._util.json import jsonable_python
from inspect_ai._util.registry import is_registry_object, registry_info, registry_value
from inspect_ai.model import Model
from pydantic import BaseModel
from pydantic_core import to_jsonable_python


def callable_name(value: Callable[..., Any]) -> str:
    if is_registry_object(value):
        info = registry_info(value)
        return f"{info.name}"
    else:
        return f"{value.__code__.co_filename}@{value.__name__}"


def is_nameable_callable(value: Any) -> bool:
    """Whether `callable_name` can produce a reference that resolves again.

    Only a registry object can. Every resolver that consumes `callable_name`'s
    output finishes with a registry lookup — task/model/scorer/solver/agent
    factories via inspect's loader, log filters via `_types.log_filter` — so
    the `<file>@<name>` form it emits for a plain callable names the file to
    import but then fails to find the name. An unregistered function is
    therefore no more portable than a lambda; it just fails later, in the
    child, with "Task named '...' not found".
    """
    return callable(value) and is_registry_object(value)


def serializes_to_registry_dict(obj: Any) -> bool:
    """Whether an object serializes to a registry dict that recreates it.

    Such a dict only becomes the object again where the loader passes it
    through `registry_kwargs`; elsewhere it reloads as a plain dict. A Model
    that would come back without some of its settings does not count.
    """
    return isinstance(registry_value(obj), dict) and not (
        isinstance(obj, Model) and lost_model_settings(obj)
    )


def lost_model_settings(model: Model) -> list[str]:
    """The settings of a Model that its serialized form does not carry intact.

    A Model serializes to the form eval logs record, which inspect_ai keeps
    credentials and `aws_*` args out of.
    """
    value = registry_value(model)
    sent = value["model_args"]
    lost = [
        f"model_args[{key!r}]"
        for key, arg in model.model_args.items()
        if _arg_lost(arg, sent.get(key, _DROPPED))
    ]
    if value["base_url"] != model.api.base_url:
        lost.append("base_url")
    if value["config"] != jsonable_python(model.config):
        lost.append("config")
    return lost


_DROPPED = object()


def _arg_lost(arg: Any, sent: Any) -> bool:
    if sent is _DROPPED:
        # The receiver's default stands in, which is None for the aws_* args
        # inspect_ai drops.
        return arg is not None
    # An arg inspect_ai left alone is the same object and is not converted:
    # that could raise, or drain a generator. One it rewrote is compared as
    # JSON, the form it crosses the boundary in, so a tuple written as a list
    # is not lost. `repr` keeps a value JSON cannot hold apart from the null
    # written in its place.
    return sent is not arg and _as_json(sent) != _as_json(arg)


def _as_json(value: Any) -> Any:
    return to_jsonable_python(value, fallback=repr)


def survives_round_trip(obj: Any) -> bool:
    """Whether an object that reaches the dump fallback survives reloading.

    Serializing is only half a round trip. A callable that `callable_name`
    can name again is recreated by the loader; everything else reloads as the
    text of its `repr` or as a plain dict. See `serializes_to_registry_dict`
    for the values that survive only in re-inflated positions.
    """
    return is_nameable_callable(registry_value(obj))


def serialize_fallback(obj: Any) -> Any:
    """Convert non-serializable objects to their string representation.

    Uses JSON format for dicts to avoid quote escaping issues in YAML output.
    """
    value = registry_value(obj)
    if isinstance(value, dict):
        return value
    if callable(value):
        return callable_name(value)
    return repr(value)


MODEL_DUMP_ARGS = {
    "mode": "json",
    "exclude_unset": True,
    "exclude_defaults": True,
    # do not exclude_none, as for NotGiven fields they are significant
    "fallback": serialize_fallback,
}


def model_dump(obj: BaseModel, **kwargs: Any) -> dict[str, Any]:
    """Dump a Pydantic model to a dictionary using standard settings."""
    return obj.model_dump(**(MODEL_DUMP_ARGS | kwargs))
