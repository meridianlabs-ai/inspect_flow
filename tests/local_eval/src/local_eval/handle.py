from inspect_ai import Task, enqueue_task, samples_from_handle, task
from inspect_ai.dataset import Sample
from inspect_ai.solver import Generate, Solver, TaskState, solver


@solver
def _fail(message: str) -> Solver:
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        raise ValueError(message)

    return solve


def _rollout(fail: bool) -> Task:
    return Task(
        dataset=samples_from_handle(),
        solver=[_fail("rollout fails")] if fail else [],
        name="rollout",
    )


@solver
def _feed_rollout(fail: bool) -> Solver:
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        [handle] = enqueue_task(_rollout(fail))
        async with handle:
            await handle.enqueue_sample(Sample(input="x"))
        return state

    return solve


@task
def search(fail_rollout: bool = False, fail_search: bool = False) -> Task:
    return Task(
        dataset=[Sample(input="search")],
        solver=[_feed_rollout(fail_rollout)]
        + ([_fail("search fails")] if fail_search else []),
    )
