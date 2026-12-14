from inspect_ai import Task, task
from inspect_ai.model import ModelAPI, modelapi
from inspect_ai.model._providers.mockllm import MockLLM


@modelapi(name="task_file_provider")
def provider() -> type[ModelAPI]:
    return MockLLM


@task
def task_file_provider_task() -> Task:
    return Task()
