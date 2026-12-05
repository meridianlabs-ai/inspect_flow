# Contributing to Inspect Flow

Thanks for contributing to Inspect Flow! This guide covers local setup, the checks
we run, and how commits and releases work.

## Development setup

Inspect Flow requires Python 3.11 or later. Clone the repository and sync the
environment:

```bash
git clone https://github.com/meridianlabs-ai/inspect_flow
cd inspect_flow
uv sync --locked
source .venv/bin/activate
```

`uv sync --locked` creates `.venv` with the exact versions in `uv.lock` and
installs Flow editable. It fails if `uv.lock` is out of date with
`pyproject.toml`. The default `dev` dependency group brings in the `dev` extra (the dev
tools) and the `local-eval` test package.

Optionally install the pre-commit hooks:

```bash
make hooks
```

Note: don't use `uv run` to execute Python commands — it re-syncs the lockfile and
can overwrite editable installs. Use `python` directly instead.

### Dependencies

[DEPENDENCIES.md](https://github.com/meridianlabs-ai/actions/blob/main/DEPENDENCIES.md)
in meridianlabs-ai/actions tells how the Inspect repositories install and change
dependencies. It covers the lock file, the cooldown, Dependabot, the canaries,
the release build tools, and the procedures to add or update a dependency.
Follow it. It is the same for every Inspect repository, so this file does not
repeat it.

For this repository:

- Inspect Flow uses only released inspect_ai: `inspect-ai` comes from PyPI.
  Dependabot ignores it. `inspect-update` PRs update it and advance
  `inspect-reconciled-version` in `pyproject.toml`.
- In `[tool.uv.exclude-newer-package]` in `pyproject.toml`, Inspect packages
  (`inspect-ai`, `inspect-scout`) have no uv cooldown (`false`), and model
  provider SDKs stay at 6 hours.

## Checks and tests

Run linting, formatting, and type checking (ruff + pyright):

```bash
make check
```

Run the test suite:

```bash
make test
```

To run a single test:

```bash
pytest tests/path/to/test_file.py::test_function_name -v
```

For a coverage report, use `make cov`.

Every PR must state that you ran the tests that cover your change, name them,
and give their results. `make test` skips the slow venv and end-to-end tests; run
them with `pytest --runslow`, as CI does, when they cover your change. A PR
without that statement is not ready for review.

## Commit messages and releases

We use [Conventional Commits](https://www.conventionalcommits.org/). Because we
squash-merge, **the PR title becomes the commit message** — so the title is what
matters. Format it as `<type>: <description>`.

Releases are automated with [Release Please](https://github.com/googleapis/release-please):
**don't edit `CHANGELOG.md` or bump the version by hand.** Release Please reads the
merged commit types, opens a release PR that updates the changelog and version, and
merging that PR tags the release; the publish then runs once a maintainer approves
the deployment.

Choose the type deliberately — `feat:` and `fix:` drive the version bump and
headline the release notes:

| Type | Effect |
| --- | --- |
| `feat:` | a user-facing feature — bumps the minor version |
| `fix:` | a user-facing bug fix — bumps the patch version |
| `feat!:` / `BREAKING CHANGE:` footer | bumps the minor version (pre-1.0 policy) and is called out in the release notes |
| `perf:`, `revert:` | appear in the release notes (no bump on their own) |
| `docs:`, `refactor:`, `chore:`, `build:`, `ci:`, `test:`, `style:` | hidden from the release notes |

Anything that isn't a user-facing feature or fix should avoid `feat:`/`fix:` so it
stays out of the headline sections.

## Reporting issues

Found a bug or have a feature request? Please open an issue on the
[GitHub issue tracker](https://github.com/meridianlabs-ai/inspect_flow/issues).
