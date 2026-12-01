import pytest
from inspect_ai._util.registry import registry_value
from inspect_ai.model import get_model


def _inspect_keeps_credentials_out_of_serialized_models() -> bool:
    model = get_model("mockllm/model", auth_token="token")
    return registry_value(model)["model_args"] != model.model_args


requires_model_redaction = pytest.mark.skipif(
    not _inspect_keeps_credentials_out_of_serialized_models(),
    reason="inspect_ai before UKGovernmentBEIS/inspect_ai#6875 serializes a Model with its credentials",
)
