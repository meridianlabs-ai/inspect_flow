from collections.abc import Callable
from typing import Any

from inspect_ai._util.registry import (
    is_model_dict,
    is_registry_dict,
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


def redacted_models(data: Any, path: str = "") -> list[tuple[str, str]]:
    # inspect redacts a model's credentials when it encodes the model, and when
    # it records the params of a registered object built with one, so a model
    # rebuilt from such dumped data refuses to generate
    if _is_redacted_model_dict(data):
        name = f"model '{data['model']}'"
    # a factory's params can also look like a registry dict, so one whose
    # params hold no redacted model is still searched as an ordinary dict
    elif is_registry_dict(data) and redacted_models(data["params"]):
        name = f"{data['type']} '{data['name']}'"
    elif isinstance(data, dict):
        return [
            found
            for key, value in data.items()
            for found in redacted_models(value, f"{path}.{key}" if path else str(key))
        ]
    elif isinstance(data, list | tuple):
        return [
            found
            for index, value in enumerate(data)
            for found in redacted_models(value, f"{path}[{index}]")
        ]
    else:
        return []
    return [
        (
            path,
            f"{name} holds model credentials that Inspect redacts, so it cannot "
            "be rebuilt in another process. Supply the credentials through "
            "environment variables instead.",
        )
    ]


def _is_redacted_model_dict(value: Any) -> bool:
    # is_model_dict checks only the keys, which ordinary factory params can
    # share, so the value types are checked too
    return bool(
        is_model_dict(value)
        and isinstance(value["config"], dict)
        and isinstance(value["base_url"], str | None)
        and isinstance(value["model_args"], dict)
        and (
            redacted_names(value["config"].get("extra_headers"))
            or is_redacted_url(value["base_url"])
            or redacted_names(value["model_args"])
        )
    )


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
