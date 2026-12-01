"""Tests for the Build and Release workflows."""

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOWS = Path(__file__).parent.parent / ".github/workflows"


def _needs(job: dict[str, Any]) -> list[str]:
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else needs


BUILD = WORKFLOWS / "build.yaml"
LOCK_STEP = "Check uv.lock package sources"

# The `main rules` ruleset's required checks from build.yaml (the other one,
# `lint / lint`, is pr-title-lint.yml's).
REQUIRED_CHECKS = {
    f"{job} ({python})"
    for job in ("py-ruff", "py-type", "py-test", "py-build", "check-type-gen")
    for python in ("3.11", "3.14")
}


def _writes(permissions: dict[str, str]) -> set[str]:
    return {scope for scope, level in permissions.items() if level == "write"}


def test_build_jobs_hold_no_write_permission() -> None:
    """A PR may change pyproject.toml and uv.lock, and Build runs them: no job
    holds a write permission or leaves the job token in .git/config."""
    workflow = yaml.safe_load(BUILD.read_text())
    assert workflow["permissions"] == {"contents": "read"}
    for name, job in workflow["jobs"].items():
        assert not _writes(job.get("permissions", workflow["permissions"])), name
        for step in job["steps"]:
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False, name


def test_build_keeps_the_required_check_names() -> None:
    workflow = yaml.safe_load(BUILD.read_text())
    checks = {
        f"{name} ({python})"
        for name, job in workflow["jobs"].items()
        for python in job.get("strategy", {})
        .get("matrix", {})
        .get("python-version", [])
    }
    assert checks == REQUIRED_CHECKS


def _check_lock(tmp_path: Path, lock: str) -> subprocess.CompletedProcess[str]:
    steps = {
        s.get("name"): s
        for s in yaml.safe_load(BUILD.read_text())["jobs"]["py-build"]["steps"]
    }
    step = steps[LOCK_STEP]
    assert step["shell"] == "python3 {0}"
    (tmp_path / "uv.lock").write_text(lock)
    return subprocess.run(
        [sys.executable, "-c", step["run"]],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )


def test_lock_source_check_runs_before_the_checkout_code() -> None:
    steps = yaml.safe_load(BUILD.read_text())["jobs"]["py-build"]["steps"]
    assert steps[0]["uses"].startswith("actions/checkout@")
    assert steps[1]["name"] == LOCK_STEP


def test_lock_source_check_passes_this_repository(tmp_path: Path) -> None:
    lock = (WORKFLOWS.parent.parent / "uv.lock").read_text()

    result = _check_lock(tmp_path, lock)

    assert result.returncode == 0, result.stdout + result.stderr


PYPI_PACKAGE = """
[[package]]
name = "six"
version = "1.17.0"
source = { registry = "https://pypi.org/simple" }
sdist = { url = "https://files.pythonhosted.org/packages/six-1.17.0.tar.gz", hash = "sha256:ff" }
wheels = [
    { url = "https://files.pythonhosted.org/packages/six-1.17.0-py2.py3-none-any.whl", hash = "sha256:4f" },
]
"""


@pytest.mark.parametrize(
    "package",
    [
        'source = { registry = "https://example.com/simple" }',
        'source = { git = "https://github.com/x/y?rev=main#abc" }',
        'source = { url = "https://example.com/y-1.0.tar.gz" }',
        'source = { path = "vendor/y-1.0.whl" }',
        'source = { directory = "vendor/y" }',
        'source = { editable = "vendor/y" }',
        'source = { virtual = "." }',
        "",
        'source = { registry = "https://pypi.org/simple" }\n'
        'wheels = [{ url = "https://example.com/y-1.0-py3-none-any.whl", hash = "sha256:00" }]',
        'source = { registry = "https://pypi.org/simple" }\n'
        'sdist = { path = "y-1.0.tar.gz", hash = "sha256:00" }',
    ],
)
def test_lock_source_check_refuses_other_sources(tmp_path: Path, package: str) -> None:
    lock = f'version = 1\n{PYPI_PACKAGE}\n[[package]]\nname = "y"\nversion = "1.0"\n{package}\n'

    result = _check_lock(tmp_path, lock)

    assert result.returncode == 1
    assert result.stdout.count("::error file=uv.lock::y 1.0: ") == 1, result.stdout
    assert "six" not in result.stdout


def test_release_is_announced_only_after_it_is_published() -> None:
    """The Slack announcement waits for the PyPI publish, which waits for
    approval on the `pypi` environment, so a rejected or failed publish is
    never announced."""
    jobs = yaml.safe_load((WORKFLOWS / "release.yaml").read_text())["jobs"]
    announce = jobs["announce"]
    assert "publish" in _needs(announce)
    assert "always()" not in announce["if"]
    assert jobs["publish"]["environment"]["name"] == "pypi"


def test_docs_job_runs_only_the_shared_docs_workflow() -> None:
    """The docs deploy waits for the PyPI publish and renders the release tag.

    The run's ref is main, so the shared workflow is passed the tag to render.
    """
    jobs = yaml.safe_load((WORKFLOWS / "release.yaml").read_text())["jobs"]
    docs = jobs["docs"]
    assert docs["permissions"] == {
        "contents": "read",
        "pages": "write",
        "id-token": "write",
    }
    assert docs["needs"] == ["release-please", "publish"]
    assert docs["if"] == jobs["publish"]["if"]
    workflow, ref = docs["uses"].split("@")
    assert workflow == "meridianlabs-ai/actions/.github/workflows/publish-docs.yml"
    assert re.fullmatch(r"[0-9a-f]{40}", ref), "pin a 40-character SHA"
    assert docs["with"]["tag"] == "${{ needs.release-please.outputs.tag_name }}"
