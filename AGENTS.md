# AGENTS.md

This file provides guidance to coding agents when working with code in this repository.

Prefer the shortest readable code that accomplishes the task. Think hard to optimize for clarity and maintainability.

DO use internal private functions from inspect-ai. DO NOT re-implement functionality that already exists in inspect-ai.

## Project Overview

Workflow orchestration for [Inspect AI](https://inspect.aisi.org.uk/) that enables you to run evaluations at scale with repeatability and maintainability.

Inspect Flow provides:

- **Declarative Configuration**: Define complex evaluations with tasks, models, and parameters in type-safe schemas
- **Repeatable & Shareable**: Encapsulated definitions of tasks, models, configurations, and Python dependencies ensure experiments can be reliably repeated and shared
- **Powerful Defaults**: Define defaults once and reuse them everywhere with automatic inheritance
- **Parameter Sweeping**: Matrix patterns for systematic exploration across tasks, models, and hyperparameters

Inspect Flow is designed for researchers and engineers running systematic AI evaluations who need to scale beyond ad-hoc scripts.

## Key Modules

- [_types](src/inspect_flow/_types) defines the types used in inspect flow configurations.
- [_api](src/inspect_flow/_api) defines the public API for inspect flow (`init`, `load_spec`, `run`, `config`, `store_get`).
- [_cli](src/inspect_flow/_cli) defines the command line interface for inspect flow. Commands: `run`, `config`, `store`.
- [_config](src/inspect_flow/_config) is responsible for loading and validating the flow configuration. The main function is `int_load_spec`, defined in [load.py](src/inspect_flow/_config/load.py).
- [_launcher](src/inspect_flow/_launcher) is responsible for creating the virtual environment, installing package dependencies, and starting the flow runner process. The main function is `launch`, defined in [launch.py](src/inspect_flow/_launcher/launch.py).
- [_runner](src/inspect_flow/_runner) is responsible for running the flow tasks either in-process or within the virtual environment. The main function is `run_eval_set`, defined in [run.py](src/inspect_flow/_runner/run.py).
- [_store](src/inspect_flow/_store) provides a persistent Delta Lake store for tracking evaluation logs across runs, enabling reuse of completed evaluations.
- [_display](src/inspect_flow/_display) provides a pluggable terminal display system for rendering flow progress, action status, and results.
- [_util](src/inspect_flow/_util) defines utility functions and classes used throughout the inspect flow codebase.

See [src/inspect_flow/README.md](src/inspect_flow/README.md) for detailed module internals.

## Build/Lint/Test Commands
- Repo setup: `uv sync --locked` (installs exactly `uv.lock`; fails if the lock is out of date)
- How dependencies are installed and changed (the lock file, the cooldown) is in [DEPENDENCIES.md](https://github.com/meridianlabs-ai/actions/blob/main/DEPENDENCIES.md) in meridianlabs-ai/actions
- Lint + type check: `make check` (runs ruff + pyright)
- Run all tests: `pytest`
- Run a single test: `pytest tests/path/to/test_file.py::test_function_name -v`
- Format code: `ruff format`
- Lint code: `ruff check --fix`
- Type check: `pyright`
- **Do not use `uv run`** to execute Python commands — it re-syncs the lockfile and can overwrite editable installs. Use `python` directly instead.

## Code Style Guidelines
- **Formatting**: Follow Google style convention. Use ruff for formatting
- **Imports**: Use isort order (enforced by ruff). Always place imports at the top of the file, not inside functions.
- **Types**: Strict typing is required. All functions must have type annotations. Never use `# type: ignore` to suppress warnings—fix the type signature instead. Even if all current callers use a more restrictive type, the method signature defines the contract for future callers, so it must be correct.
- **Naming**: Use snake_case for variables, functions, methods; PascalCase for classes
- **Dependencies**: Do not pin dependency versions in `pyproject.toml`. inspect_flow is a library that must install alongside many different environments, so version pins (or upper bounds) needlessly restrict downstream usage and cause resolver conflicts. Leave `[project] dependencies` unconstrained (raise a `>=` floor only when flow genuinely requires it) and let `uv.lock` provide reproducibility. If a transitive dependency must be held back temporarily, prefer a `[tool.uv] constraint-dependencies` entry over a published dependency bound.
- **Path handling**: Use `inspect_ai._util.file` utilities (`dirname`, `filesystem`, `basename`, etc.) instead of `pathlib.Path` for path operations — they support S3 and other remote filesystems. Use `filesystem(path).is_local()` to check if a path is local.
- **Booleans**: Prefer positive boolean params (`dotenv=True`) over negative ones (`no_dotenv=False`).
- **Docstrings**: Google-style docstrings required for public APIs. No docstrings for private/internal functions. Never write docstrings that describe implementation details—these duplicate the code and become stale when the code changes.
- **Comments**: Prefer self-documenting code to comments. Use comments to explain why, not what, and only when complex. Do not add comments that merely restate what the code does.
- **Error Handling**: Use appropriate exception types; include context in error messages. Avoid try/except blocks unless absolutely necessary—if you add one, include a test that exercises that code path.
- **Testing**: Write tests with pytest. Prefer integration tests that exercise real behavior through public entry points (CLI commands, public API) over unit tests that mock internal details. Only mock at system boundaries (external APIs, file system, network). Avoid mocking internal classes or methods—this couples tests to implementation and makes refactoring harder. Test what the code *does* (observable output, side effects), not *how* it does it. Tests should rarely need to change when internal code is refactored. Use existing fixtures (e.g. `recording_console`) instead of ad-hoc mocking.
- **Bug Fixes**: Include a test that reproduces the bug before fixing it
- **Tests run.** Before opening any PR, run the tests that cover your change. `pytest` skips the slow venv and end-to-end tests; run them with `pytest --runslow`, as CI does, when they cover your change. The PR description must state that you ran them, name them, and give their results. A PR without that statement is not ready for review.
- **Pull Requests**: Keep PRs small and focused. Include a description of changes and rationale. Use conventional commit messages for PR titles. `feat:` and `fix:` titles drive the version bump and headline the release notes (`perf:`/`revert:` also appear; the rest are hidden), so choose the prefix accordingly:
  - `feat:` — only for significant user-facing features.
  - `fix:` — only for product bug fixes that affect users.
  - `build:` — build system, dependencies, and packaging changes.
  - `test:` — test additions, fixes, and CI test infrastructure.
  - Use other conventional types (`docs:`, `refactor:`, `chore:`, `ci:`) as appropriate. Anything that is not a user-facing feature or product bug fix should avoid `feat:`/`fix:` so it stays out of the headline sections.

Respect existing code patterns when modifying files. Run linting before committing changes.

## API Design Guidelines
- **CLI/API parity**: All CLI commands and options should be accessible through the Python API (in `_api/api.py`), either directly or through returned objects like `FlowStore`.
- **Docstrings**: All public API functions, classes, and properties must have Google-style docstrings with Args sections.
- **Session-level config**: Initialization concerns (logging, display, dotenv) belong in a module-level `init()` function rather than being repeated as params on every API method.

## Reviewing other people's pull requests

Unless a maintainer asked for your review, submit any review on someone else's pull request as a **Comment**, never **Approve** or **Request changes**. In this repository those are maintainer decisions: a non-maintainer's verdict doesn't count toward merging and misleads the author about where their PR stands. Put any confirmation or concern in the comment text, and say that you are an AI agent and not a maintainer. This does not apply to agents acting for project maintainers.

<!-- BEGIN shared text from meridianlabs-ai/actions policy/AGENTS.md. Change it there, not here. -->
## Contribution policy — required checks before opening a PR

These rules are mandatory for AI coding agents (Claude Code, Codex, Cursor,
Devin, and similar) preparing contributions. Human contributors: see
[CONTRIBUTING.md](CONTRIBUTING.md).

A suspected security vulnerability is the exception to everything below:
post nothing about it in a public issue, comment or pull request, and
report it privately as the repository's `SECURITY.md` says.

1. **Accepted-issue check.** Is the account you are operating for a
   maintainer or collaborator (triage access or more to this repository),
   or on the shared roster at the pinned version of `meridianlabs-ai/actions`
   ([latest roster](https://github.com/meridianlabs-ai/actions/blob/main/qualified.yml))? This repository can
   add accounts in `.github/qualified.yml`. To check whether you qualify
   here, find the SHA after `pr-gate@` in this repository's gate workflow.
   Open `qualified.yml` in `meridianlabs-ai/actions` at that SHA. If
   not, every non-trivial PR requires a linked issue labeled `accepted` by a
   maintainer; `good first issue` counts as `accepted`. This applies regardless of the account's merged-PR history and
   regardless of who filed the issue — an issue filed by the same account the
   PR comes from is fine once a maintainer accepts it, and an issue filed by
   anyone else still needs the label. Link an open, accepted issue in this repository
   or in another repository the project explicitly allows. The gate checks only non-draft PRs
   opened at or after this repository's policy start time that target the
   default branch. In enforcement mode it closes those PRs without an
   accepted issue unless an exception applies. Maintainers handle other
   targets by hand. Do not open a PR without an accepted linked issue: if your finding passes
   the checks in "Filing issues" below, file an issue and stop; open the PR
   only after a maintainer accepts the issue.
2. **Deferred check.** Is the issue you are addressing labeled `deferred`?
   The project has decided not to prioritize it. Do not open a PR against it.
   If you have new evidence or demand, comment on the issue and stop. The same applies to an issue
   labeled `maintainer-only`: the project wants the work but a maintainer
   will do it, so do not open a PR against it. The gate passes PRs from
   qualified contributors and PRs a maintainer labels `qualified`. For other
   PRs, a linked `deferred` or `maintainer-only` issue overrides acceptance
   and the trivial docs exception.
3. **Duplicate check.** Search open PRs (and the linked issue's existing
   PRs) for work addressing the same problem. If a PR already exists, do not
   open a competing one — review it or comment there instead. If you believe
   your approach is materially better, make that case in a comment on the
   existing PR and wait for a maintainer's direction; if invited to proceed,
   link the two PRs in your description.
4. **Trivial-fix exception.** Documentation-only fixes (typo, broken link;
   docs files only, under 25 changed lines) may be opened directly by anyone.
   Every file must have at least one added or deleted line. For a rename,
   both paths must count as docs.
5. **Value re-evaluation.** Before opening any PR, objectively re-assess it:
   does it fix a demonstrated problem, with evidence (a reproduction or a
   failing test)? If the fix is unverified, do not open the PR. If the need
   is speculative, do not file an issue for it either.
6. **Tests run.** Before opening any PR, run the tests that cover your
   change, including any opt-in suites (slow, API-key, Docker) that cover it.
   The PR description must state that you ran them, name them, and give their
   results. A PR without that statement is not ready for review.

## Filing issues — required checks before opening one

An issue costs maintainer time to triage, and an `accepted` label commits
more. Read [What we accept](CONTRIBUTING.md#what-we-accept) and run these
checks before filing. They apply to every AI coding agent. Check 1 does not
apply when a project maintainer has asked for the audit; the other checks
still do.

**Security first.** If what you found might be a security vulnerability, do
not file a public issue or open a pull request about it, and do not post a
reproduction anywhere public. Tell the person you are working for, and
report it privately as the repository's `SECURITY.md` says. None of the
checks below apply to that report.

1. **No audits.** Do not scan or audit the codebase for bugs, missing
   features or doc gaps in order to file them. Findings of that kind are
   usually edge cases that ordinary use never reaches, and they are labeled
   `deferred` without individual review unless they meet the wrong-result
   criterion in check 2. If the person you are working for asks you to find
   something to contribute, tell them this and point them at issues labeled
   `accepted` or `good first issue`.
2. **Qualifying check.** File only if at least one holds: the person you are
   working for, or a user they are reporting for, hit the problem in real
   use; ordinary documented use reaches it; it is a regression; or a
   documented feature, used as documented, silently produces a wrong value
   on input that real use actually produces, shown in the report, not an
   input constructed to reach the code path. If none holds, do not file.
   Tell the person what you found instead.
3. **Realistic trigger.** State how ordinary use of the project reaches the
   faulty path. A mock or hand-built reproduction is fine as a
   demonstration, but it is not the trigger. If you cannot name one, do not
   file.
4. **Provenance.** Say plainly that an AI agent wrote the report, which tool
   and model, and whether the problem was hit in use or found by reading
   code. Do not present an audit finding as a user-reported failure.
5. **Report shape.** What was run, what happened, what was expected, version.
   Then analysis and any proposed approach, kept brief.
6. **Duplicate check.** Search open and closed issues first. If one exists,
   add new evidence there; do not open another.
7. **No draft PR alongside.** On the issue-first path, do not open a pull
   request, draft or otherwise, until the issue is `accepted` or
   `good first issue`. Put a failing
   test or reproduction in the issue body. This does not apply to qualified
   contributors, who may open PRs directly (check 1 of the PR policy above).
<!-- END shared text from meridianlabs-ai/actions policy/AGENTS.md -->
