import functools
import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, NamedTuple

import pytest
import yaml
from inspect_ai import Task
from inspect_ai._util.error import PrerequisiteError
from inspect_ai._util.registry import registry_kwargs
from inspect_ai.model import GenerateConfig, Model, get_model
from inspect_ai.solver import Solver, chain, generate
from inspect_ai.tool import Tool, think, tool
from inspect_ai.util import CheckpointConfig, Manual
from inspect_flow import (
    FlowAgent,
    FlowExtraArgs,
    FlowFactory,
    FlowModel,
    FlowOptions,
    FlowSpec,
    FlowTask,
    merge,
)
from inspect_flow._config.portable import validate_portable_spec
from inspect_flow._config.write import config_to_yaml
from inspect_flow._runner.instantiate import instantiate_tasks
from inspect_flow._types.flow_types import not_given
from inspect_flow.api import dump_spec, load_spec, load_spec_data
from pydantic import BaseModel, Field, ValidationError

from tests.local_eval.src.local_eval.noop import noop, sleep_for_solver


def test_round_trip_preserves_spec():
    spec = FlowSpec(
        log_dir="logs",
        env={"FOO": "bar"},
        tasks=[
            FlowTask(
                name="mod/task",
                model=FlowModel(
                    name="openai/gpt-4o", config=GenerateConfig(temperature=0.5)
                ),
                model_roles={"grader": "openai/gpt-4o-mini"},
            )
        ],
    )
    data = json.loads(json.dumps(dump_spec(spec)))
    assert load_spec_data(data) == spec


def test_round_trip_preserves_list_valued_model_role_order():
    # author order is canonical on the wire: inspect-ai's task_identifier
    # derives identity from declaration order, so sorting would silently
    # change which store entries a spec reuses
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                model_roles={"grader": ["openai/b", FlowModel(name="openai/a")]},
            )
        ]
    )
    data = json.loads(json.dumps(dump_spec(spec)))
    assert data["tasks"][0]["model_roles"]["grader"] == [
        "openai/b",
        {"name": "openai/a"},
    ]
    assert load_spec_data(data) == spec


def test_load_rejects_empty_model_role_list():
    # inspect-ai's resolve_model_roles rejects an empty list at eval time;
    # reject it at the load boundary instead of after launch
    with pytest.raises(ValidationError):
        load_spec_data({"tasks": [{"name": "mod/task", "model_roles": {"grader": []}}]})


def test_dump_omits_unset_fields():
    assert dump_spec(FlowSpec(log_dir="logs")) == {"log_dir": "logs"}


def test_dump_never_contains_not_given_sentinel():
    spec = FlowSpec(log_dir="logs")
    spec.includes = not_given  # the loader assigns the sentinel explicitly
    data = dump_spec(spec)
    assert "NOT_GIVEN" not in json.dumps(data)


def test_dump_omits_fields_set_to_not_given():
    spec = FlowSpec(log_dir="logs", defaults=not_given)
    spec = spec.model_copy(update={"store": not_given})
    spec.includes = not_given
    assert dump_spec(spec) == {"log_dir": "logs"}


def test_dump_preserves_explicit_default():
    data = dump_spec(
        FlowSpec(
            tasks=[FlowTask(name="mod/task", config=GenerateConfig(temperature=None))]
        )
    )
    assert data == {"tasks": [{"name": "mod/task", "config": {"temperature": None}}]}


def test_dump_preserves_explicit_none():
    data = dump_spec(FlowSpec(store=None))
    assert data == {"store": None}
    loaded = load_spec_data(data)
    assert loaded.store is None
    assert "store" in loaded.model_fields_set


def test_dump_rejects_live_task():
    spec = FlowSpec(tasks=[Task(name="probe")])
    with pytest.raises(ValueError, match="Task"):
        dump_spec(spec)


def test_dump_rejects_live_object_in_args():
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                model=FlowModel(name="m/m", model_args={"client": object()}),
            )
        ]
    )
    with pytest.raises(ValueError, match="cannot be represented in a portable spec"):
        dump_spec(spec)


def test_dump_encodes_registered_factory_as_registry_name():
    # a registered factory callable encodes to its registry name — the same
    # string a user would write as `factory="noop"`. Whether that name resolves
    # in another process depends on that process's environment, not on dump_spec
    spec = FlowSpec(tasks=[FlowTask(factory=noop)])
    data = dump_spec(spec)
    assert data["tasks"][0]["factory"] == "noop"
    loaded = load_spec_data(data)
    assert isinstance(loaded.tasks, list)
    assert isinstance(loaded.tasks[0], FlowTask)
    assert loaded.tasks[0].factory == "noop"


def test_dump_normalizes_unvalidated_assignment():
    # pydantic does not validate on assignment, so a coercible wrong-typed
    # value can sit in a typed field; the dump must be canonical anyway
    opts = FlowOptions()
    string_value: Any = "2.5"
    opts.retry_wait = string_value
    with pytest.warns(UserWarning, match="Pydantic serializer warnings"):
        data = dump_spec(FlowSpec(options=opts))
    assert data == {"options": {"retry_wait": 2.5}}
    assert dump_spec(load_spec_data(data)) == data


def test_dump_is_canonically_stable_with_normalizing_callable():
    # the general guarantee: a live callable normalizes to its name on reload,
    # so the reloaded spec is not object-equal to the original, but re-dumping
    # it reproduces the wire form exactly
    spec = FlowSpec(tasks=[FlowTask(factory=noop)])
    data = dump_spec(spec)
    assert dump_spec(load_spec_data(data)) == data


def test_dumped_file_reference_instantiates_without_prior_registration():
    # the portable pattern: a task referenced by a file path resolves in a
    # process that never imported it, proving dump/load carry a reconstructable
    # reference (registration in the submitting process is not required)
    fixture = os.path.abspath("tests/config/standalone_serialize_task.py")
    ref = f"{fixture}@standalone_serialize_task"
    spec = FlowSpec(tasks=[FlowTask(name=ref)])
    data = json.loads(json.dumps(dump_spec(spec)))
    loaded = load_spec_data(data)
    tasks = instantiate_tasks(loaded, base_dir=".")
    assert [t.task.name for t in tasks] == [ref]


def test_dump_rejects_unregistered_callable_factory():
    # an unregistered callable would encode as a file@name reference that the
    # runtime resolver cannot reconstruct (it looks up the registry), so reject
    def my_task() -> Task:  # pragma: no cover
        return Task(name="my_task")

    spec = FlowSpec(tasks=[FlowTask(factory=my_task)])
    with pytest.raises(ValueError, match="registry"):
        dump_spec(spec)


def test_dump_rejects_builtin_callable_factory():
    # builtins have no __code__; they must get the documented ValueError, not
    # an AttributeError from the preflight dump's fallback
    builtin: Any = len
    spec = FlowSpec(tasks=[FlowTask(factory=builtin)])
    with pytest.raises(ValueError, match="cannot be represented in a portable spec"):
        dump_spec(spec)


def test_dump_rejects_partial_factory():
    def make_task(name: str) -> Task:  # pragma: no cover
        return Task(name=name)

    spec = FlowSpec(tasks=[FlowTask(factory=functools.partial(make_task, "t"))])
    with pytest.raises(ValueError, match="cannot be represented in a portable spec"):
        dump_spec(spec)


def test_round_trips_resolved_example_spec():
    spec = load_spec("examples/agents_matrix.py")
    data = json.loads(json.dumps(dump_spec(spec)))
    loaded = load_spec_data(data)
    # live tools in agent args are encoded as registry references, so object
    # equality cannot hold; the wire form itself must be stable
    assert dump_spec(loaded) == data


def test_yaml_round_trip():
    spec = FlowSpec(log_dir="logs", tasks=[FlowTask(name="mod/task")], store=None)
    data = yaml.safe_load(yaml.dump(dump_spec(spec)))
    assert load_spec_data(data) == spec


def test_dump_encodes_registry_object_in_args():
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                solver=FlowAgent(name="react", args={"tools": [think()]}),
            )
        ]
    )
    data = dump_spec(spec)
    tool = data["tasks"][0]["solver"]["args"]["tools"][0]
    assert tool["name"] == "think"
    assert load_spec_data(data) == load_spec_data(json.loads(json.dumps(data)))


def _json_transport(spec: FlowSpec) -> FlowSpec:
    return load_spec_data(json.loads(json.dumps(dump_spec(spec))))


def _yaml_transport(spec: FlowSpec) -> FlowSpec:
    # what a venv run does: check the spec, write flow.yaml, then validate it
    # in the child
    validate_portable_spec(spec)
    return FlowSpec.model_validate(yaml.safe_load(config_to_yaml(spec, redact=False)))


def _credentialed_model() -> Model:
    return get_model(
        "mockllm/model",
        base_url="https://user:pass@example.com/v1",
        config=GenerateConfig(extra_headers={"Authorization": "Bearer secret"}),
        auth_token="secret",
    )


@pytest.mark.parametrize("transport", [_json_transport, _yaml_transport])
def test_transport_rejects_credentialed_model(
    transport: Callable[[FlowSpec], FlowSpec],
) -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                solver=FlowAgent(name="react", args={"model": _credentialed_model()}),
            )
        ]
    )
    with pytest.raises(
        ValueError, match=r"tasks\[0\]\.solver\.args\.model\..*environment variables"
    ):
        transport(spec)


@pytest.mark.parametrize("transport", [_json_transport, _yaml_transport])
def test_transport_names_first_redacted_value(
    transport: Callable[[FlowSpec], FlowSpec],
) -> None:
    url_only = get_model("mockllm/model", base_url="https://user:pass@example.com/v1")
    agent = FlowAgent(
        name="react", args={"first": url_only, "second": _credentialed_model()}
    )
    spec = FlowSpec(
        tasks=[FlowTask(name="mod/task"), FlowTask(name="mod/task", solver=agent)]
    )
    with pytest.raises(ValueError, match=r"tasks\[1\]\.solver\.args\.first\.base_url:"):
        transport(spec)


def _aws_model() -> Model:
    return get_model(
        "mockllm/model",
        aws_access_key_id="AKIAEXAMPLE",
        aws_secret_access_key="s3cr3t-value",
        region="us-east-1",
    )


# the writers that must refuse a spec that would lose a model's aws_* args:
# dump_spec, and the check the venv runner makes before writing flow.yaml
# (called directly, as load_spec_data would refuse a marked dump on its own)
_WRITERS = pytest.mark.parametrize(
    "write", [dump_spec, validate_portable_spec], ids=["dump", "venv"]
)


@_WRITERS
def test_writers_reject_live_model_with_aws_args(
    write: Callable[[FlowSpec], object],
) -> None:
    # inspect leaves aws_* args out of a recorded model; rebuilt without them,
    # the model would run under the AWS credentials of the environment
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                solver=FlowAgent(name="react", args={"model": _aws_model()}),
            )
        ]
    )
    with pytest.raises(
        ValueError,
        match=r"tasks\[0\]\.solver\.args\.model\.model_args\.aws_access_key_id:",
    ):
        write(spec)


@_WRITERS
def test_writers_reject_live_model_with_aws_args_encoded_by_merge(
    write: Callable[[FlowSpec], object],
) -> None:
    task = merge(
        FlowTask(name="mod/task"),
        FlowTask(solver=FlowAgent(name="react", args={"model": _aws_model()})),
    )
    with pytest.raises(ValueError, match=r"model_args\.aws_access_key_id:"):
        write(FlowSpec(tasks=[task]))


def test_config_marks_live_model_aws_args() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                solver=FlowAgent(name="react", args={"model": _aws_model()}),
            )
        ]
    )
    text = config_to_yaml(spec)
    assert "AKIAEXAMPLE" not in text and "s3cr3t-value" not in text
    args = yaml.safe_load(text)["tasks"][0]["solver"]["args"]["model"]["model_args"]
    assert args == {
        "region": "us-east-1",
        "aws_access_key_id": "<redacted>",
        "aws_secret_access_key": "<redacted>",
    }


def _agent_spec(model: Model) -> FlowSpec:
    return FlowSpec(
        tasks=[
            FlowTask(name="mod/task", solver=FlowAgent(name="react", args={"m": model}))
        ]
    )


@_WRITERS
def test_writers_reject_bedrock_model_built_from_its_provider(
    write: Callable[[FlowSpec], object],
) -> None:
    # Model(api) leaves model_args empty: the keys are only on the provider,
    # which uses them over any model_args the Model is given
    api = get_model(
        "bedrock/anthropic.claude-3-haiku-20240307-v1:0",
        aws_access_key_id="AKIAEXAMPLE",
        aws_secret_access_key="s3cr3t-value",
    ).api
    for model_args in [None, {"aws_access_key_id": None}]:
        model = Model(api, GenerateConfig(), model_args)
        with pytest.raises(ValueError, match=r"model_args\.aws_access_key_id:"):
            write(_agent_spec(model))


@pytest.mark.parametrize("transport", [_json_transport, _yaml_transport])
def test_transport_keeps_live_model_with_none_aws_args(
    transport: Callable[[FlowSpec], FlowSpec],
) -> None:
    # an arg set to None is no credential, so it crosses as None: the rebuilt
    # model gets None, not a default its provider might give an omitted arg
    model = get_model(
        "mockllm/model",
        aws_access_key_id=None,
        aws_profile=None,
        region="us-east-1",
    )
    tasks = transport(_agent_spec(model)).tasks
    assert tasks and isinstance(task := tasks[0], FlowTask)
    assert isinstance(task.solver, FlowAgent) and task.solver.args
    model_args = registry_kwargs(**task.solver.args)["m"].model_args
    assert model_args == {
        "aws_access_key_id": None,
        "aws_profile": None,
        "region": "us-east-1",
    }


@_WRITERS
def test_writers_reject_live_model_with_empty_aws_args(
    write: Callable[[FlowSpec], object],
) -> None:
    # AWS clients take an empty key as an explicit credential, unlike an
    # omitted one, so losing it would switch the model to the environment's
    model = get_model("mockllm/model", aws_access_key_id="", aws_secret_access_key="")
    with pytest.raises(ValueError, match=r"model_args\.aws_access_key_id:"):
        write(_agent_spec(model))


@_WRITERS
def test_writers_reject_live_model_with_aws_setting(
    write: Callable[[FlowSpec], object],
) -> None:
    # not a credential, but lost all the same: the rebuilt model would take the
    # region from its environment
    model = get_model("mockllm/model", aws_region="us-west-2")
    with pytest.raises(
        ValueError, match=r"model_args\.aws_region: .*setting.*AWS_\* variable"
    ):
        write(_agent_spec(model))


@pytest.mark.asyncio
async def test_merged_live_model_with_aws_args_refuses_to_generate() -> None:
    # merge() encodes the live model with its aws_* args marked, so a model
    # rebuilt from the merge, as an in-process run does, refuses to generate
    # rather than silently using the AWS credentials of the environment
    task = merge(
        FlowTask(name="mod/task"),
        FlowTask(solver=FlowAgent(name="react", args={"model": _aws_model()})),
    )
    assert isinstance(task.solver, FlowAgent) and task.solver.args
    rebuilt = registry_kwargs(**task.solver.args)["model"]
    assert isinstance(rebuilt, Model)
    with pytest.raises(PrerequisiteError, match="aws_access_key_id"):
        await rebuilt.generate("hello")


@pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason="inspect records a registered object's params when it is created, "
    "so flow never sees the live model or its aws_* args",
)
@pytest.mark.parametrize("transport", [_json_transport, _yaml_transport])
def test_transport_rejects_registered_object_with_aws_model(
    transport: Callable[[FlowSpec], FlowSpec],
) -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                solver=FlowAgent(
                    name="react", args={"tools": [model_tool(_aws_model())]}
                ),
            )
        ]
    )
    with pytest.raises(ValueError, match=r"aws_access_key_id"):
        transport(spec)


@pytest.mark.parametrize("transport", [_json_transport, _yaml_transport])
def test_transport_rejects_credentialed_model_encoded_by_merge(
    transport: Callable[[FlowSpec], FlowSpec],
) -> None:
    # merge encodes the live model in args as Inspect's redacted model dict
    task = merge(
        FlowTask(name="mod/task"),
        FlowTask(solver=FlowAgent(name="react", args={"model": _credentialed_model()})),
    )
    with pytest.raises(
        ValueError, match=r"tasks\[0\]\.solver\.args\.model\..*environment variables"
    ):
        transport(FlowSpec(tasks=[task]))


_FLOW_MODEL_CREDENTIALS = {
    "api_key": FlowModel(name="mockllm/model", api_key="secret"),
    "base_url": FlowModel(name="mockllm/model", base_url="https://u:secret@host/v1"),
    "model_args": FlowModel(name="mockllm/model", model_args={"auth_token": "secret"}),
    "config": FlowModel(
        name="mockllm/model",
        config=GenerateConfig(extra_headers={"Authorization": "Bearer secret"}),
    ),
    "factory": FlowModel(factory=FlowFactory("mockllm/model", auth_token="secret")),
}


@pytest.mark.parametrize("field", _FLOW_MODEL_CREDENTIALS)
def test_dump_rejects_flow_model_credentials(field: str) -> None:
    spec = FlowSpec(
        tasks=[FlowTask(name="mod/task", model=_FLOW_MODEL_CREDENTIALS[field])]
    )
    with pytest.raises(
        ValueError, match=rf"tasks\[0\]\.model\.{field}\b.*environment variables"
    ):
        dump_spec(spec)


def test_dump_rejects_flow_model_base_url_query_credential() -> None:
    model = FlowModel(name="mockllm/model", base_url="https://host/v1?api-key=secret")
    with pytest.raises(
        ValueError, match=r"tasks\[0\]\.model\.base_url\b.*environment variables"
    ):
        dump_spec(FlowSpec(tasks=[FlowTask(name="mod/task", model=model)]))


@pytest.mark.parametrize(
    ("task", "path"),
    [
        (
            FlowTask(name="mod/task", extra_args=FlowExtraArgs(model={"token": "x"})),
            r"tasks\[0\]\.extra_args\.model\.token",
        ),
        (
            FlowTask(name="mod/task", args={"m": FlowModel(name="a/b", api_key="x")}),
            r"tasks\[0\]\.args\.m\.api_key",
        ),
    ],
    ids=["extra_args", "untyped_args"],
)
def test_dump_rejects_model_credentials_outside_task_model(
    task: FlowTask, path: str
) -> None:
    with pytest.raises(ValueError, match=rf"{path}:.*environment variables"):
        dump_spec(FlowSpec(tasks=[task]))


@dataclass
class _ModelFactory:
    api_key: str

    def __call__(self) -> Model:  # pragma: no cover
        return get_model("mockllm/model", api_key=self.api_key)


class _TupleModelFactory(NamedTuple):
    api_key: str

    def __call__(self) -> Model:  # pragma: no cover
        return get_model("mockllm/model", api_key=self.api_key)


@pytest.mark.parametrize(
    "factory",
    [
        _ModelFactory("secret"),
        FlowFactory(_ModelFactory("secret")),
        _TupleModelFactory("secret"),
        FlowFactory(_TupleModelFactory("secret")),
        # cannot be serialized at all
        functools.partial(get_model, "mockllm/model", api_key="secret"),
        FlowFactory(functools.partial(get_model, "mockllm/model", api_key="secret")),
    ],
    ids=[
        "direct",
        "flow_factory",
        "tuple_direct",
        "tuple_flow_factory",
        "partial_direct",
        "partial_flow_factory",
    ],
)
def test_model_refuses_callable_object_factory(
    factory: FlowFactory[Model] | Callable[..., Model],
) -> None:
    with pytest.raises(ValidationError, match="not a function"):
        FlowModel(factory=factory)


def test_flow_factory_refuses_non_mapping_args() -> None:
    # a list of args would be written as is, without its credentials redacted
    with pytest.raises(ValueError, match="args must be a mapping"):
        FlowFactory("mockllm/model", args=[{"api_key": "secret"}])


_AWS_KEYS = {"aws_access_key_id": "secret-id", "aws_secret_access_key": "secret"}


@pytest.mark.parametrize(
    ("task", "path"),
    [
        (
            FlowTask(
                name="mod/task",
                model=FlowModel(
                    name="mockllm/model", model_args={"api_key": "secret", "r": "x"}
                ),
            ),
            "tasks[0].model.model_args.api_key",
        ),
        (
            FlowTask(
                name="mod/task",
                model=FlowModel(name="bedrock/model", model_args=_AWS_KEYS),
            ),
            "tasks[0].model.model_args.aws_access_key_id",
        ),
        (
            FlowTask(
                name="mod/task",
                model=FlowModel(factory=FlowFactory("mockllm/model", api_key="secret")),
            ),
            "tasks[0].model.factory.args.api_key",
        ),
        (
            FlowTask(
                name="mod/task", extra_args=FlowExtraArgs(model={"api_key": "secret"})
            ),
            "tasks[0].extra_args.model.api_key",
        ),
    ],
)
def test_dump_rejects_model_args_inspect_leaves_out(task: FlowTask, path: str) -> None:
    spec = FlowSpec(tasks=[task])
    with pytest.raises(ValueError, match=re.escape(f"{path}: A model credential")):
        dump_spec(spec)
    # other writes mark them redacted
    written = config_to_yaml(spec)
    assert ": secret" not in written  # aws_secret_access_key is a name
    assert f"{path.rsplit('.', 1)[1]}: <redacted>" in written


def test_dump_rejects_model_args_inspect_leaves_out_after_revalidation() -> None:
    # an update skips validation, so the model is a dict until dump_spec
    # revalidates it
    task = FlowTask(name="mod/task").model_copy(
        update={"model": {"name": "bedrock/model", "model_args": _AWS_KEYS}}
    )
    with pytest.raises(ValueError, match="model_args.aws_access_key_id: A model"):
        dump_spec(FlowSpec(tasks=[task]))


def test_venv_transport_keeps_flow_model_credentials() -> None:
    spec = FlowSpec(
        tasks=[
            FlowTask(name="mod/task", model=model)
            for model in _FLOW_MODEL_CREDENTIALS.values()
        ]
    )
    assert _yaml_transport(spec) == spec
    assert "secret" not in config_to_yaml(spec)


def test_load_rejects_credentialed_model_in_mapping() -> None:
    task = merge(
        FlowTask(name="mod/task"),
        FlowTask(solver=FlowAgent(name="react", args={"model": _credentialed_model()})),
    )
    data = {"tasks": [task.model_dump(mode="json", exclude_unset=True)]}
    with pytest.raises(ValueError, match=r"tasks\[0\]\.solver\.args\.model\."):
        load_spec_data(MappingProxyType(data))


@dataclass
class _ModelHolder:
    model: Model


class _HiddenModel(BaseModel, arbitrary_types_allowed=True):
    model: Model = Field(exclude=True)


@pytest.mark.parametrize("transport", [_json_transport, _yaml_transport])
def test_transport_checks_args_as_dumped(
    transport: Callable[[FlowSpec], FlowSpec],
) -> None:
    def spec(value: object) -> FlowSpec:
        agent = FlowAgent(name="react", args={"value": value})
        return FlowSpec(tasks=[FlowTask(name="mod/task", solver=agent)])

    # an excluded field is not dumped, so its model does not travel
    transport(spec(_HiddenModel(model=_credentialed_model())))
    with pytest.raises(ValueError, match=r"tasks\[0\]\.solver\.args\.value\."):
        transport(spec(_ModelHolder(model=_credentialed_model())))


@tool
def model_tool(model: Model) -> Tool:
    async def execute() -> str:
        """Ask the model."""
        return (await model.generate("hello")).completion

    return execute


@pytest.mark.parametrize("transport", [_json_transport, _yaml_transport])
def test_dump_rejects_registered_object_with_credentialed_model(
    transport: Callable[[FlowSpec], FlowSpec],
) -> None:
    model = get_model("mockllm/model", auth_token="secret")
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                solver=FlowAgent(name="react", args={"tools": [model_tool(model)]}),
            )
        ]
    )
    with pytest.raises(
        ValueError,
        match=r"tasks\[0\]\.solver\.args\.tools\[0\]\.params\.model\..*environment variables",
    ):
        transport(spec)


def test_dump_nested_registered_objects_quickly() -> None:
    solver: Solver = generate()
    for _ in range(30):
        solver = chain(solver)
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                solver=FlowAgent(name="react", args={"solver": solver}),
            )
        ]
    )
    start = time.monotonic()
    _json_transport(spec)
    _yaml_transport(spec)
    assert time.monotonic() - start < 5


def test_dump_rejects_live_model():
    spec = FlowSpec(tasks=[FlowTask(name="mod/task", model=get_model("mockllm/m"))])
    with pytest.raises(ValueError, match="Model"):
        dump_spec(spec)


def test_dump_rejects_live_registry_task_in_typed_field():
    # a @task-decorated object is a registry object, so it does not hit the
    # raw-Task fallback; it must still be rejected because its registry-dict
    # encoding cannot reload into the typed `tasks` field
    spec = FlowSpec(tasks=[noop()])
    with pytest.raises(ValueError, match=r"tasks\[0\]"):
        dump_spec(spec)


def test_dump_rejects_live_registry_solver_in_typed_field():
    spec = FlowSpec(tasks=[FlowTask(name="mod/task", solver=sleep_for_solver(1))])
    with pytest.raises(ValueError, match=r"tasks\[0\]"):
        dump_spec(spec)


def test_dump_rejects_non_reloadable_non_live_spec():
    # the reload check is general, not hardcoded to live objects: an invalid
    # CheckpointConfig value smuggled through SkipValidation also fails to
    # re-validate, so dump_spec must reject it and name the affected field
    # (untyped kwargs construct the deliberately invalid config without a cast)
    bad_checkpoint: dict[str, Any] = {"trigger": Manual(), "retention": 5}
    spec = FlowSpec(options=FlowOptions(checkpoint=CheckpointConfig(**bad_checkpoint)))
    with pytest.raises(ValueError, match=r"options"):
        dump_spec(spec)


def test_dump_allows_live_registry_object_in_args():
    # a registry object nested in an untyped args mapping reloads fine, so it
    # must NOT be rejected (regression guard for the tools-in-args path)
    spec = FlowSpec(
        tasks=[
            FlowTask(
                name="mod/task",
                solver=FlowAgent(name="react", args={"inner": sleep_for_solver(1)}),
            )
        ]
    )
    data = dump_spec(spec)
    assert load_spec_data(data) == load_spec_data(json.loads(json.dumps(data)))


def test_dump_rejects_not_given_inside_untyped_dict():
    spec = FlowSpec(log_dir="logs", flow_metadata={"oops": not_given})
    with pytest.raises(ValueError, match=r"flow_metadata\.oops"):
        dump_spec(spec)


def test_dump_rejects_user_value_shaped_like_sentinel():
    # a user value indistinguishable from the serialized NotGiven sentinel
    # cannot survive the wire; reject it at dump time rather than silently
    # dropping it on load
    spec = FlowSpec(log_dir="logs", flow_metadata={"type": "NOT_GIVEN"})
    with pytest.raises(ValueError, match=r"flow_metadata"):
        dump_spec(spec)


def test_dump_rejects_non_finite_float():
    # a non-finite float is not standards-compliant JSON, so it cannot be part
    # of the canonical wire representation
    spec = FlowSpec(options=FlowOptions(retry_wait=float("inf")))
    with pytest.raises(ValueError, match=r"options\.retry_wait"):
        dump_spec(spec)


def test_load_rejects_non_finite_float():
    # JSON/YAML parsers accept NaN/Infinity by default, so non-finite floats can
    # reach the load boundary; reject them symmetrically with dump_spec
    with pytest.raises(ValueError, match=r"options\.retry_wait"):
        load_spec_data({"options": {"retry_wait": float("nan")}})


def test_dump_rejects_non_finite_in_nested_typed_model():
    # JSON-mode serialization silently DROPS a non-finite float from nested
    # inspect-ai models (GenerateConfig(temperature=nan) dumps as config: {}),
    # so the original python values must be checked before serialization
    spec = FlowSpec(
        tasks=[FlowTask(name="m/t", config=GenerateConfig(temperature=float("nan")))]
    )
    with pytest.raises(ValueError, match=r"temperature"):
        dump_spec(spec)


def test_dump_rejects_non_finite_in_untyped_field():
    # in untyped mappings json-mode coerces nan to null; reject uniformly with
    # the typed-field cases rather than silently changing the value
    spec = FlowSpec(log_dir="l", flow_metadata={"x": float("nan")})
    with pytest.raises(ValueError, match=r"flow_metadata\.x"):
        dump_spec(spec)


def test_dump_rejects_numeric_string_coerced_to_non_finite():
    # symmetric with the load-side check: an unvalidated "1e999" in a nested
    # model coerces to inf during re-validation, after the pre-serialization
    # walk has already run; the verified spec's values must be checked too
    cfg = GenerateConfig(temperature=0.5)
    string_value: Any = "1e999"
    cfg.temperature = string_value
    spec = FlowSpec(tasks=[FlowTask(name="m/t", config=cfg)])
    with pytest.warns(UserWarning, match="Pydantic serializer warnings"):
        with pytest.raises(ValueError, match=r"temperature"):
            dump_spec(spec)


def test_dump_rejects_non_finite_inside_set():
    # a set is not a Sequence, so its members need explicit traversal; json
    # mode would otherwise coerce {nan} to [None] silently
    spec = FlowSpec(log_dir="l", flow_metadata={"x": {float("nan")}})
    with pytest.raises(ValueError, match=r"flow_metadata\.x"):
        dump_spec(spec)


def test_dump_rejects_iterator_value():
    # a single-use iterator cannot be dumped deterministically (serialization
    # consumes it, so a second dump of the same spec would differ) and its
    # members evade the non-finite walk
    spec = FlowSpec(log_dir="l", flow_metadata={"x": iter([1.0, 2.0])})
    with pytest.raises(ValueError, match=r"flow_metadata\.x.*iterator"):
        dump_spec(spec)


def test_dump_rejects_non_finite_mapping_key():
    # a non-finite float key nested in an untyped value would otherwise coerce
    # to the string "None" on the wire
    spec = FlowSpec(log_dir="l", flow_metadata={"x": {float("inf"): "v"}})
    with pytest.raises(ValueError, match=r"flow_metadata\.x"):
        dump_spec(spec)


def test_load_rejects_numeric_string_coerced_to_non_finite():
    # pydantic coerces a numeric string in a float field, so "1e999" becomes inf
    # only after the raw-data walk; the validated values must be checked too
    with pytest.raises(ValueError, match="non-finite"):
        load_spec_data({"options": {"retry_wait": "1e999"}})


def test_load_rejects_not_given_sentinel():
    data = {
        "tasks": [
            {
                "name": "mod/task",
                "model": {"name": "m/m", "model_args": {"type": "NOT_GIVEN"}},
            }
        ]
    }
    with pytest.raises(ValueError, match=r"tasks\[0\]\.model\.model_args"):
        load_spec_data(data)


def test_load_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        load_spec_data({"bogus": 1})
