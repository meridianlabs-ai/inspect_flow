from collections.abc import Callable, Mapping
from dataclasses import is_dataclass
from typing import Any

from inspect_ai._util.redact import (
    is_redacted_url,
    redact_credentials,
    redacted_names,
)
from inspect_ai._util.registry import (
    REGISTRY_PARAMS,
    is_registry_object,
    registry_info,
    registry_value,
)
from inspect_ai.model import GenerateConfig, Model
from inspect_ai.model._generate_config import generate_config_for_log
from inspect_ai.model._model_config import base_url_for_log, model_args_for_log
from inspect_ai.tool._tool_info import REDACTED
from pydantic import BaseModel, SerializationInfo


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


def dumps_as_fields(obj: Any) -> bool:
    """Whether Pydantic dumps a live Inspect object as its own fields.

    Such an object never reaches the dump fallback, so its dump does not say
    that it was a live object.
    """
    return is_registry_object(obj) and (is_dataclass(obj) or isinstance(obj, BaseModel))


def survives_round_trip(obj: Any) -> bool:
    """Whether an object that reaches the dump fallback survives reloading.

    Serializing is only half a round trip. A callable that `callable_name`
    can name again is recreated by the loader; everything else reloads as the
    text of its `repr` or as a plain dict. See `serializes_to_registry_dict`
    for the values that survive only in re-inflated positions.
    """
    return is_nameable_callable(registry_value(obj))


REDACTED_CREDENTIALS_MESSAGE = (
    "A model credential or setting is redacted here, so the model cannot be "
    "rebuilt in another process. Supply it through environment variables "
    "instead (for an aws_* arg, the matching AWS_* variable or the AWS "
    "credential chain; exported AWS keys take precedence over AWS_PROFILE, so "
    "check which AWS identity the run uses)."
)


def redacted_credential_path(data: Any, path: str = "") -> str | None:
    # inspect writes a marker where it strips a credential from a model it
    # records, so a model rebuilt from such data refuses to generate
    if isinstance(data, str):
        return path if redacted_names(data) or is_redacted_url(data) else None
    if isinstance(data, dict):
        children = [(f"{path}.{k}" if path else str(k), v) for k, v in data.items()]
    elif isinstance(data, list | tuple):
        children = [(f"{path}[{i}]", v) for i, v in enumerate(data)]
    else:
        return None
    for child_path, child in children:
        if (found := redacted_credential_path(child, child_path)) is not None:
            return found
    return None


def serialize_fallback(obj: Any) -> Any:
    """Convert non-serializable objects to their string representation.

    Uses JSON format for dicts to avoid quote escaping issues in YAML output.
    """
    value = dump_value(obj)
    if isinstance(value, dict):
        return value
    if callable(value):
        return callable_name(value)
    return repr(value)


def dump_value(obj: Any) -> Any:
    # inspect leaves a live model's aws_* args out rather than redacting them;
    # mark them so the redaction check refuses the spec (None stays None). A
    # model built around its provider directly has them only on the provider,
    # whose args are the ones the live model uses
    value = registry_value(obj)
    if not isinstance(obj, Model) or not isinstance(value, dict):
        return value
    provider_args = getattr(obj.api, REGISTRY_PARAMS, None) or {}
    aws_args = {
        k: None if v is None else REDACTED
        for k, v in (obj.model_args | provider_args).items()
        if k.startswith("aws_")
    }
    if not aws_args or not isinstance(value.get("model_args"), dict):
        return value
    return value | {"model_args": value["model_args"] | aws_args}


MODEL_DUMP_ARGS = {
    "mode": "json",
    "exclude_unset": True,
    # do not exclude_none, as for NotGiven fields they are significant
    "fallback": serialize_fallback,
}


_REDACT_CONTEXT = "redact_credentials"


def redacting(info: SerializationInfo) -> bool:
    context = info.context
    return isinstance(context, dict) and context.get(_REDACT_CONTEXT) is True


def redacted(info: SerializationInfo, value: Any, redact: Callable[[Any], Any]) -> Any:
    return redact(value) if redacting(info) else value


def config_for_dump(
    config: Any, info: SerializationInfo, live_model: bool = False
) -> Any:
    if isinstance(config, GenerateConfig) and (live_model or redacting(info)):
        return generate_config_for_log(config)
    return config


def api_key_for_dump(api_key: Any) -> Any:
    if not isinstance(api_key, str):
        return api_key
    return redact_credentials({"api_key": api_key})["api_key"]


def base_url_for_dump(base_url: Any) -> Any:
    return base_url_for_log(base_url) if isinstance(base_url, str) else base_url


def model_args_for_dump(model_args: Any) -> Any:
    if not isinstance(model_args, dict):
        return model_args
    redacted = model_args_for_log(model_args, as_plain=lambda args: args)
    # inspect leaves out some credentials (api_key, aws_*); mark them, so a
    # model rebuilt from the dump is not quietly given other credentials
    redacted = {k: redacted.get(k, REDACTED) for k in model_args}
    # a callable factory such as get_model takes the base URL as an arg
    if "base_url" in redacted:
        redacted["base_url"] = base_url_for_dump(redacted["base_url"])
    return redacted


UNSUPPORTED_MODEL_FACTORY = (
    "Flow cannot redact credentials held by a model factory that is not a "
    "function. Use a function or a registry name instead."
)


def model_factory_for_dump(data: Any, flow_factory: bool) -> Any:
    # a FlowFactory dumps its args, which are the model args
    if flow_factory and isinstance(data, dict) and "args" in data:
        return data | {"args": model_args_for_dump(data["args"])}
    return data


def plain_mappings(value: Any) -> Any:
    # the dump writes a mapping that is not a dict as its repr, which
    # redaction cannot look into
    if isinstance(value, Mapping):
        return {k: plain_mappings(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [plain_mappings(v) for v in value]
    return value


def model_args_serialized(
    model_args: Any, handler: Callable[[Any], Any], info: SerializationInfo
) -> Any:
    if not redacting(info):
        return handler(model_args)
    return model_args_for_dump(handler(plain_mappings(model_args)))


def model_dump(obj: BaseModel, redact: bool = False, **kwargs: Any) -> dict[str, Any]:
    """Dump a Pydantic model to a dictionary using standard settings.

    With `redact`, model credentials are redacted as Inspect redacts them in logs.
    """
    if redact:
        kwargs["context"] = {_REDACT_CONTEXT: True}
    return obj.model_dump(**(MODEL_DUMP_ARGS | kwargs))
