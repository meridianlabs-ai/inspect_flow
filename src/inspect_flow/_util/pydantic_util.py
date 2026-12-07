from collections.abc import Callable
from typing import Any

from inspect_ai._util.registry import (
    is_model_dict,
    is_registry_dict,
    is_registry_object,
    registry_info,
    registry_value,
)
from pydantic import BaseModel

try:
    from inspect_ai._util.redact import is_redacted_url, redacted_names
except ImportError:  # inspect-ai < 0.3.295 records models unredacted

    def is_redacted_url(url: str | None) -> bool:
        return False

    def redacted_names(value: Any, _name: str = "") -> list[str]:
        return []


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
    """Whether an object serializes to a registry dict.

    Such a dict only becomes the object again where the loader passes it
    through `registry_kwargs`; elsewhere it reloads as a plain dict.
    """
    return isinstance(registry_value(obj), dict)


def survives_round_trip(obj: Any) -> bool:
    """Whether an object that reaches the dump fallback survives reloading.

    Serializing is only half a round trip. A callable that `callable_name`
    can name again is recreated by the loader; everything else reloads as the
    text of its `repr` or as a plain dict. See `serializes_to_registry_dict`
    for the values that survive only in re-inflated positions.
    """
    return is_nameable_callable(registry_value(obj))


def redacted_model_error(obj: Any) -> str | None:
    # inspect redacts a model's credentials when it encodes the model and when
    # it records the params of a registered object built with one; a model
    # rebuilt from either refuses to generate
    value = registry_value(obj)
    if not _has_redacted_model(value):
        return None
    name = (
        f"{value['type']} '{value['name']}'"
        if is_registry_dict(value)
        else f"model '{obj}'"
    )
    return (
        f"{name} holds model credentials that Inspect redacts, so it cannot be "
        "rebuilt in another process. Supply the credentials through environment "
        "variables instead."
    )


def _has_redacted_model(value: Any) -> bool:
    # is_model_dict checks only the keys, which ordinary factory params can
    # share, so a mapping without redactions is still searched as params
    if (
        is_model_dict(value)
        and isinstance(value["config"], dict)
        and isinstance(value["base_url"], str | None)
        and isinstance(value["model_args"], dict)
        and (
            redacted_names(value["config"].get("extra_headers"))
            or is_redacted_url(value["base_url"])
            or redacted_names(value["model_args"])
        )
    ):
        return True
    if isinstance(value, dict):
        return any(_has_redacted_model(v) for v in value.values())
    if isinstance(value, list | tuple):
        return any(_has_redacted_model(v) for v in value)
    return False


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
    # do not exclude_none, as for NotGiven fields they are significant
    "fallback": serialize_fallback,
}


def model_dump(obj: BaseModel, **kwargs: Any) -> dict[str, Any]:
    """Dump a Pydantic model to a dictionary using standard settings."""
    return obj.model_dump(**(MODEL_DUMP_ARGS | kwargs))
