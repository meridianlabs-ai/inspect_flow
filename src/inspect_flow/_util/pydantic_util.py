from collections.abc import Callable
from typing import Any

from inspect_ai._util.registry import (
    is_registry_object,
    registry_info,
    registry_value,
)
from inspect_ai.model import GenerateConfig
from pydantic import BaseModel

try:
    from inspect_ai._util.redact import is_redacted_url, redacted_names
    from inspect_ai.model._generate_config import generate_config_for_log
except ImportError:  # inspect-ai < 0.3.295 records models unredacted

    def is_redacted_url(url: str | None) -> bool:
        return False

    def redacted_names(value: Any, _name: str = "") -> list[str]:
        return []

    def generate_config_for_log(config: GenerateConfig) -> GenerateConfig:
        return config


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


REDACTED_CREDENTIALS_MESSAGE = (
    "Inspect redacted a model credential here, so the model cannot be rebuilt "
    "in another process. Supply the credentials through environment variables "
    "instead."
)


def redacted_credential_path(data: Any) -> str | None:
    # inspect writes a marker where it strips a credential from a model it
    # records, so a model rebuilt from such data refuses to generate
    names = redacted_names(data)
    return names[0] if names else _redacted_url_path(data, "")


def _redacted_url_path(data: Any, path: str) -> str | None:
    if isinstance(data, str):
        return path if is_redacted_url(data) else None
    if isinstance(data, dict):
        children = [(f"{path}.{k}" if path else str(k), v) for k, v in data.items()]
    elif isinstance(data, list | tuple):
        # paths match redacted_names, which does not index lists
        children = [(path, v) for v in data]
    else:
        return None
    for child_path, child in children:
        if (found := _redacted_url_path(child, child_path)) is not None:
            return found
    return None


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
