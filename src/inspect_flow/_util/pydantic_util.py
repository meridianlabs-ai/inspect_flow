from collections.abc import Callable, Collection, Mapping
from typing import Any

from inspect_ai._util.registry import (
    is_registry_object,
    registry_info,
    registry_value,
)
from inspect_ai.model import GenerateConfig
from pydantic import BaseModel, SerializationInfo, ValidationError


class CredentialRedactionError(ValueError):
    def __init__(
        self,
        message: str = (
            "This version of inspect-ai cannot redact model credentials, so Flow "
            "will not write them. Upgrade inspect-ai to 0.3.295 or later, or "
            "supply the credentials through environment variables."
        ),
    ) -> None:
        super().__init__(message)


try:
    from inspect_ai._util.redact import (
        is_redacted_url,
        redact_credentials,
        redacted_names,
    )
    from inspect_ai.model._generate_config import generate_config_for_log
    from inspect_ai.model._model_config import base_url_for_log, model_args_for_log

    _REDACTION_AVAILABLE = True
except ImportError:  # inspect-ai < 0.3.295 records models unredacted
    _REDACTION_AVAILABLE = False

    def is_redacted_url(url: str | None) -> bool:
        return False

    def redacted_names(value: Any, _name: str = "") -> list[str]:
        return []

    def redact_credentials(value: Any, skip: Collection[str] = ()) -> Any:
        raise CredentialRedactionError()

    def generate_config_for_log(config: GenerateConfig) -> GenerateConfig:
        raise CredentialRedactionError()

    def base_url_for_log(base_url: str | None) -> str | None:
        raise CredentialRedactionError()

    def model_args_for_log(
        model_args: dict[str, Any], as_plain: Callable[[Any], Any] = lambda x: x
    ) -> dict[str, Any]:
        raise CredentialRedactionError()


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
    "A model credential is redacted here, so the model cannot be rebuilt "
    "in another process. Supply the credentials through environment variables "
    "instead."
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


_REDACT_CONTEXT = "redact_credentials"
_PORTABLE = "portable"
_REFUSAL = "refusal"


def _redacting_context(info: SerializationInfo) -> dict[str, Any] | None:
    context = info.context
    if isinstance(context, dict) and context.get(_REDACT_CONTEXT) is True:
        return context
    return None


def redacting(info: SerializationInfo) -> bool:
    return _redacting_context(info) is not None


def portable(info: SerializationInfo) -> bool:
    context = _redacting_context(info)
    return context is not None and context.get(_PORTABLE) is True


def refuse(info: SerializationInfo, error: CredentialRedactionError) -> bool:
    # raising inside a serializer makes pydantic retry the other members of a
    # union field and warn about each, so model_dump raises it after the dump
    if (context := _redacting_context(info)) is None:
        return False
    context.setdefault(_REFUSAL, error)
    return True


def redacted(info: SerializationInfo, value: Any, redact: Callable[[Any], Any]) -> Any:
    if _redacting_context(info) is None:
        return value
    try:
        return redact(value)
    except CredentialRedactionError as error:
        refuse(info, error)
        return value


UNSUPPORTED_CONFIG = (
    "Flow cannot redact credentials in a config that is not a valid GenerateConfig."
)


def config_for_dump(
    config: Any, info: SerializationInfo, live_model: bool = False
) -> Any:
    # a whole-field override (--set) sets the config as a mapping, unvalidated
    if isinstance(config, Mapping):
        try:
            config = GenerateConfig.model_validate(plain_mappings(config))
        except ValidationError:
            # refused before the dump, which would show it in a warning
            if refuse(info, CredentialRedactionError(UNSUPPORTED_CONFIG)):
                return None
            return config
    if not isinstance(config, GenerateConfig) or not config.extra_headers:
        return config
    # a live model's own dump is redacted only when inspect-ai can redact it
    if live_model and _REDACTION_AVAILABLE:
        return generate_config_for_log(config)
    return redacted(info, config, generate_config_for_log)


def api_key_for_dump(api_key: Any) -> Any:
    return redact_credentials({"api_key": api_key})["api_key"] if api_key else api_key


def base_url_for_dump(base_url: Any) -> Any:
    # only a URL with an `@` can hold user info
    if isinstance(base_url, str) and "@" in base_url:
        return base_url_for_log(base_url)
    return base_url


def model_args_for_dump(model_args: Any, portable: bool = False) -> Any:
    if not isinstance(model_args, dict) or not model_args:
        return model_args
    redacted = model_args_for_log(model_args, as_plain=lambda args: args)
    # inspect leaves out some credentials without a marker, and a model
    # rebuilt without them would take other credentials from the environment
    if portable and (left_out := sorted(model_args.keys() - redacted.keys())):
        raise CredentialRedactionError(
            f"Model argument(s) {', '.join(left_out)} are left out of the dump, "
            "so the model cannot be rebuilt with these credentials in another "
            "process. Supply the credentials through environment variables "
            "instead."
        )
    # a callable factory such as get_model takes the base URL as an arg
    if "base_url" in redacted:
        redacted["base_url"] = base_url_for_dump(redacted["base_url"])
    return redacted


UNSUPPORTED_MODEL_FACTORY = (
    "Flow cannot redact credentials held by a model factory that is not a "
    "function. Use a function or a registry name instead."
)


def model_factory_for_dump(data: Any, flow_factory: bool, portable: bool) -> Any:
    # a FlowFactory dumps its args, which are the model args
    if flow_factory and isinstance(data, dict) and "args" in data:
        return data | {"args": model_args_for_dump(data["args"], portable)}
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
    return redacted(
        info,
        handler(plain_mappings(model_args)),
        lambda args: model_args_for_dump(args, portable(info)),
    )


def model_dump(
    obj: BaseModel, redact: bool = False, portable: bool = False, **kwargs: Any
) -> dict[str, Any]:
    """Dump a Pydantic model to a dictionary using standard settings.

    With `redact`, model credentials are redacted as Inspect redacts them in logs.
    With `portable` as well, the dump refuses model args that redaction leaves out.
    """
    context: dict[str, Any] = {_REDACT_CONTEXT: True, _PORTABLE: portable}
    if redact:
        kwargs["context"] = context
    data = obj.model_dump(**(MODEL_DUMP_ARGS | kwargs))
    if error := context.get(_REFUSAL):
        raise error
    return data
