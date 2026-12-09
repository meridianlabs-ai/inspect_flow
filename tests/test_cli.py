import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner
from inspect_ai.model import GenerateConfig, get_model
from inspect_flow._cli.check import check_command
from inspect_flow._cli.config import config_command
from inspect_flow._cli.main import flow
from inspect_flow._cli.options import _options_to_overrides
from inspect_flow._cli.run import run_command
from inspect_flow._cli.store import store_command
from inspect_flow._config.load import ConfigOptions, _apply_overrides
from inspect_flow._launcher.launch import CheckLaunchResult
from inspect_flow._runner.run import LaunchResult
from inspect_flow._types.flow_types import (
    FlowDefaults,
    FlowEpochs,
    FlowFactory,
    FlowModel,
    FlowSpec,
    FlowTask,
)
from inspect_flow._util.subprocess_util import SpawnResult
from inspect_flow._version import __version__
from pydantic import ValidationError

CONFIG_FILE = "./tests/config/mock_flow.py"
CONFIG_FILE_RESOLVED = Path(CONFIG_FILE).resolve().as_posix()
CONFIG_FILE_DIR = Path(CONFIG_FILE).parent.resolve().as_posix()

COMMON_DEFAULTS = {
    "dry_run": False,
    "handle_file": None,
}


def test_flow_help() -> None:
    runner = CliRunner()
    result = runner.invoke(
        flow,
        [],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    assert result.output.startswith("Usage:")


def test_flow_version() -> None:
    runner = CliRunner()
    result = runner.invoke(
        flow,
        ["--version"],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    assert result.output == __version__ + "\n"


def test_run_command_overrides() -> None:
    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ) as mock_run,
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
    ):
        # Mock the config object
        mock_config_obj = MagicMock()
        mock_config.return_value = mock_config_obj

        result = runner.invoke(
            run_command,
            [
                CONFIG_FILE,
                "--set",
                "dependencies.additional_dependencies=dep1",
                "--set",
                "defaults.solver.args.tool_calls=none",
                "--log-dir",
                "s3://my-bucket/flow-logs",
                "--store",
                "s3://my-bucket/flow-db",
            ],
            catch_exceptions=False,
        )

        # Check that the command executed successfully
        assert result.exit_code == 0

        # Verify that load_spec was called with the correct file
        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED,
            options=ConfigOptions(
                overrides=[
                    "dependencies.additional_dependencies=dep1",
                    "defaults.solver.args.tool_calls=none",
                    "store=s3://my-bucket/flow-db",
                    "log_dir=s3://my-bucket/flow-logs",
                ],
                args={},
            ),
        )

        # Verify that run was called with the config object and file path
        mock_run.assert_called_once_with(
            mock_config_obj, **COMMON_DEFAULTS, base_dir=CONFIG_FILE_DIR
        )


def test_run_command_handle_file() -> None:
    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ) as mock_run,
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
    ):
        mock_config_obj = MagicMock()
        mock_config.return_value = mock_config_obj

        result = runner.invoke(
            run_command,
            [CONFIG_FILE, "--handle-file", "run-handle.json"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        # The raw value is passed through; launch() resolves it relative to
        # base_dir, matching the run() API's documented semantics.
        mock_run.assert_called_once_with(
            mock_config_obj,
            dry_run=False,
            base_dir=CONFIG_FILE_DIR,
            handle_file="run-handle.json",
        )


def test_run_command_log_dir_create_unique() -> None:
    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ) as mock_run,
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
    ):
        # Mock the config object
        mock_config_obj = MagicMock()
        mock_config.return_value = mock_config_obj

        result = runner.invoke(
            run_command,
            [
                CONFIG_FILE,
                "--log-dir-create-unique",
            ],
            catch_exceptions=False,
        )

        # Check that the command executed successfully
        assert result.exit_code == 0

        # Verify that load_spec was called with the correct file
        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED,
            options=ConfigOptions(
                overrides=["log_dir_create_unique=True"],
                args={},
            ),
        )

        # Verify that run was called with the config object and file path
        mock_run.assert_called_once_with(
            mock_config_obj,
            **COMMON_DEFAULTS,
            base_dir=CONFIG_FILE_DIR,
        )


def test_no_log_dir_create_unique_overrides_spec() -> None:
    spec = FlowSpec(tasks=["task"], log_dir="logs", log_dir_create_unique=True)
    overrides = _options_to_overrides(log_dir_create_unique=False)
    result = _apply_overrides(spec, overrides)
    assert not result.log_dir_create_unique


def test_override_inside_object_with_required_fields() -> None:
    spec = FlowSpec(
        defaults=FlowDefaults(
            task=FlowTask(epochs=FlowEpochs(epochs=2, reducer="mean")),
            model=FlowModel(factory=FlowFactory(get_model, model="mockllm/model")),
        )
    )
    result = _apply_overrides(
        spec,
        [
            "defaults.task.epochs.reducer=max",
            'defaults.model.factory.args={"model": "mockllm/other"}',
        ],
    )
    assert result.defaults
    assert result.defaults.task == FlowTask(epochs=FlowEpochs(epochs=2, reducer="max"))
    assert result.defaults.model == FlowModel(
        factory=FlowFactory(get_model, model="mockllm/other")
    )


def test_override_of_set_field_must_validate() -> None:
    spec = FlowSpec(defaults=FlowDefaults(config=GenerateConfig(temperature=0.5)))
    with pytest.raises(ValidationError, match="temperature"):
        _apply_overrides(spec, ['defaults.config={"temperature": "hot"}'])


@pytest.mark.parametrize(("start", "valid"), [(260, True), (350, False)])
def test_override_validates_against_set_siblings(
    tmp_path: Path, start: int, valid: bool
) -> None:
    spec_file = tmp_path / "flow.yaml"
    spec_file.write_text(
        "defaults:\n  config:\n    adaptive_connections:\n"
        "      min: 200\n      start: 250\n      max: 300\n"
        "tasks:\n  - mod/task\n"
    )
    result = CliRunner().invoke(
        config_command,
        [
            str(spec_file),
            "--set",
            f"defaults.config.adaptive_connections.start={start}",
            "--json",
        ],
    )
    if valid:
        assert result.exit_code == 0, result.output
        [task] = json.loads(result.output)["tasks"]
        concurrency = task["config"]["adaptive_connections"]
        assert concurrency == {"min": 200, "start": start, "max": 300}
    else:
        assert isinstance(result.exception, ValidationError)
        assert "must be within [min=200, max=300]" in str(result.exception)


def test_check_command_disables_log_dir_create_unique() -> None:
    runner = CliRunner()
    with patch("inspect_flow._cli.check.launch_check") as mock_check:
        mock_check.return_value = CheckLaunchResult(is_complete=True, find_result=None)
        result = runner.invoke(
            check_command,
            [CONFIG_FILE, "--set", "log_dir_create_unique=True"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        spec = mock_check.call_args.args[0]
        assert not spec.log_dir_create_unique


def test_config_command_overrides() -> None:
    runner = CliRunner()
    with (
        patch("inspect_flow._cli.config.int_load_spec") as mock_config,
    ):
        mock_config.return_value = FlowSpec()

        result = runner.invoke(
            config_command,
            [
                CONFIG_FILE,
                "--set",
                "dependencies.additional_dependencies=dep1",
                "--set",
                "defaults.solver.args.tool_calls=none",
            ],
            catch_exceptions=False,
        )

        # Check that the command executed successfully
        assert result.exit_code == 0

        # Verify that load_spec was called with the correct file
        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED,
            options=ConfigOptions(
                overrides=[
                    "dependencies.additional_dependencies=dep1",
                    "defaults.solver.args.tool_calls=none",
                ],
                args={},
            ),
        )


def test_config_command_overrides_envvars(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    monkeypatch.setenv(
        "INSPECT_FLOW_SET",
        "dependencies.additional_dependencies=dep1 defaults.solver.args.tool_calls=none",
    )
    with (
        patch("inspect_flow._cli.config.int_load_spec") as mock_config,
    ):
        mock_config.return_value = FlowSpec()

        result = runner.invoke(
            config_command,
            [CONFIG_FILE],
            catch_exceptions=False,
        )

        # Check that the command executed successfully
        assert result.exit_code == 0

        # Verify that load_spec was called with the correct file
        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED,
            options=ConfigOptions(
                overrides=[
                    "dependencies.additional_dependencies=dep1",
                    "defaults.solver.args.tool_calls=none",
                ],
                args={},
            ),
        )


def test_run_command_dry_run() -> None:
    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ) as mock_run,
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
    ):
        mock_config_obj = MagicMock()
        mock_config.return_value = mock_config_obj

        result = runner.invoke(run_command, [CONFIG_FILE, "--dry-run"])

        assert result.exit_code == 0

        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED, options=ConfigOptions(args={}, overrides=[])
        )

        mock_run.assert_called_once_with(
            mock_config_obj,
            **(COMMON_DEFAULTS | {"dry_run": True}),
            base_dir=CONFIG_FILE_DIR,
        )


def test_run_command_args() -> None:
    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ) as mock_run,
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
    ):
        mock_config_obj = MagicMock()
        mock_config.return_value = mock_config_obj

        result = runner.invoke(
            run_command, [CONFIG_FILE, "--arg", "var1=value1", "--arg", "var2=value2"]
        )

        assert result.exit_code == 0

        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED,
            options=ConfigOptions(
                args={"var1": "value1", "var2": "value2"},
                overrides=[],
            ),
        )

        mock_run.assert_called_once_with(
            mock_config_obj,
            **COMMON_DEFAULTS,
            base_dir=CONFIG_FILE_DIR,
        )


def test_run_command_venv() -> None:
    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ) as mock_run,
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
    ):
        mock_config_obj = MagicMock()
        mock_config.return_value = mock_config_obj

        result = runner.invoke(run_command, [CONFIG_FILE, "--venv"])

        assert result.exit_code == 0

        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED,
            options=ConfigOptions(
                overrides=["execution_type=venv"],
            ),
        )

        mock_run.assert_called_once_with(
            mock_config_obj,
            **COMMON_DEFAULTS,
            base_dir=CONFIG_FILE_DIR,
        )


def test_run_command_allow_dirty() -> None:
    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ) as mock_run,
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
    ):
        mock_config_obj = MagicMock()
        mock_config.return_value = mock_config_obj

        result = runner.invoke(run_command, [CONFIG_FILE, "--log-dir-allow-dirty"])

        assert result.exit_code == 0

        # Verify that load_spec was called with the correct file
        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED,
            options=ConfigOptions(
                overrides=[
                    "options.log_dir_allow_dirty=True",
                ],
                args={},
            ),
        )

        mock_run.assert_called_once_with(
            mock_config_obj,
            **(COMMON_DEFAULTS),
            base_dir=CONFIG_FILE_DIR,
        )


def test_options_to_overrides() -> None:
    overrides = _options_to_overrides(
        log_dir="option_dir",
        limit=1,
        set=["log_dir=set_dir", "options.limit=5"],
        log_dir_allow_dirty=True,
    )

    assert len(overrides) == 5
    assert overrides == [
        "log_dir=set_dir",
        "options.limit=5",
        "log_dir=" + Path("option_dir").resolve().as_posix(),
        "options.limit=1",
        "options.log_dir_allow_dirty=True",
    ]


@pytest.mark.parametrize("store_value", ["auto", "none", "Auto", "NONE"])
def test_options_to_overrides_store_keywords(store_value: str) -> None:
    overrides = _options_to_overrides(store=store_value)
    assert overrides == [f"store={store_value}"]


def test_inspect_object_overrides() -> None:
    runner = CliRunner()

    result = runner.invoke(
        config_command,
        [
            "./tests/config/inspect_objects_flow.py",
            "--set",
            "defaults.solver.args.tool_calls=none",
        ],
        catch_exceptions=False,
    )

    # Check that the command executed successfully
    assert result.exit_code == 0


def test_417_invalid_run() -> None:
    runner = CliRunner()

    result = runner.invoke(
        run_command,
        [
            "./tests/config/invalid_run_flow.py",
        ],
    )

    assert result.exit_code != 0
    assert isinstance(result.exception, RuntimeError)
    assert "run() cannot be called from within a flow spec file" in str(
        result.exception
    )


def test_run_command_exit_code_incomplete(tmp_path: Path) -> None:
    runner = CliRunner()
    with patch("inspect_flow._runner.run.eval_set", return_value=(False, [])):
        result = runner.invoke(run_command, [CONFIG_FILE, "--log-dir", str(tmp_path)])
    assert result.exit_code == 3


def test_run_command_exit_code_success(tmp_path: Path) -> None:
    runner = CliRunner()
    with patch("inspect_flow._runner.run.eval_set", return_value=(True, [])):
        result = runner.invoke(run_command, [CONFIG_FILE, "--log-dir", str(tmp_path)])
    assert result.exit_code == 0


def test_check_command_exit_code_incomplete(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(check_command, [CONFIG_FILE, "--log-dir", str(tmp_path)])
    assert result.exit_code == 3


def test_check_command_exit_code_complete(tmp_path: Path) -> None:
    runner = CliRunner()
    run_result = runner.invoke(
        run_command, [CONFIG_FILE, "--log-dir", str(tmp_path)], catch_exceptions=False
    )
    assert run_result.exit_code == 0
    check_result = runner.invoke(
        check_command, [CONFIG_FILE, "--log-dir", str(tmp_path)], catch_exceptions=False
    )
    assert check_result.exit_code == 0


@pytest.mark.parametrize("is_complete,expected_code", [(True, 0), (False, 3)])
def test_check_command_venv_exit_code(
    tmp_path: Path, is_complete: bool, expected_code: int
) -> None:
    runner = CliRunner()
    with patch(
        "inspect_flow._launcher.launch.venv_check",
        return_value=SpawnResult(ok=is_complete, json_result=None),
    ) as mock_venv_check:
        result = runner.invoke(
            check_command,
            [CONFIG_FILE, "--log-dir", str(tmp_path), "--set", "execution_type=venv"],
            catch_exceptions=False,
        )
    mock_venv_check.assert_called_once()
    assert result.exit_code == expected_code


def test_store_commands() -> None:
    log_dir = "tests/test_logs/logs1"
    runner = CliRunner()
    result = runner.invoke(store_command, ["import", log_dir, "--log-level", "error"])
    assert result.exit_code == 0
    result = runner.invoke(store_command, ["list", "--log-level", "error"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert (
        lines[-2]
        == log_dir
        + "/2025-12-11T18-00-43+00-00_gpqa-diamond_NL3aygdanSgqAJfzoMFuH6.eval"
    )
    assert (
        lines[-1]
        == log_dir
        + "/2026-01-09T18-27-59+00-00_gpqa-diamond_nbjF337MtumE8dao4wZ3vj.eval"
    )


def test_store_info() -> None:
    log_dir = "tests/test_logs/logs1"
    runner = CliRunner()
    runner.invoke(store_command, ["import", log_dir, "--log-level", "error"])
    result = runner.invoke(store_command, ["info", "--log-level", "error"])
    assert result.exit_code == 0
    assert "2 logs" in result.output
    assert "1 log dir" in result.output
    assert "0.2.0" in result.output


def test_store_info_empty() -> None:
    runner = CliRunner()
    result = runner.invoke(store_command, ["info", "--log-level", "error"])
    assert result.exit_code == 0
    assert "Store not found" in result.output


def test_store_delete() -> None:
    log_dir = "tests/test_logs/logs1"
    runner = CliRunner()
    runner.invoke(store_command, ["import", log_dir, "--log-level", "error"])
    with patch("inspect_flow._cli.store.stdin_is_interactive", return_value=True):
        result = runner.invoke(
            store_command, ["delete", "--log-level", "error"], input="y\n"
        )
    assert result.exit_code == 0
    assert "Deleted store" in result.output
    result = runner.invoke(store_command, ["info", "--log-level", "error"])
    assert "Store not found" in result.output


def test_store_delete_yes_flag() -> None:
    log_dir = "tests/test_logs/logs1"
    runner = CliRunner()
    runner.invoke(store_command, ["import", log_dir, "--log-level", "error"])
    result = runner.invoke(store_command, ["delete", "--yes", "--log-level", "error"])
    assert result.exit_code == 0
    assert "Deleted store" in result.output


def test_store_delete_abort() -> None:
    log_dir = "tests/test_logs/logs1"
    runner = CliRunner()
    runner.invoke(store_command, ["import", log_dir, "--log-level", "error"])
    with patch("inspect_flow._cli.store.stdin_is_interactive", return_value=True):
        result = runner.invoke(
            store_command, ["delete", "--log-level", "error"], input="n\n"
        )
    assert result.exit_code != 0
    result = runner.invoke(store_command, ["info", "--log-level", "error"])
    assert "2 logs" in result.output


def test_store_delete_non_tty_requires_yes() -> None:
    log_dir = "tests/test_logs/logs1"
    runner = CliRunner()
    runner.invoke(store_command, ["import", log_dir, "--log-level", "error"])
    with patch("inspect_flow._cli.store.stdin_is_interactive", return_value=False):
        result = runner.invoke(store_command, ["delete", "--log-level", "error"])
    assert result.exit_code != 0
    assert "--yes" in result.output
    # The store must be left intact when confirmation is refused.
    result = runner.invoke(store_command, ["info", "--log-level", "error"])
    assert "2 logs" in result.output


def test_store_delete_not_found() -> None:
    runner = CliRunner()
    result = runner.invoke(store_command, ["delete", "--log-level", "error"])
    assert result.exit_code == 0
    assert "Store not found" in result.output


def test_store_list_format_flat() -> None:
    log_dir = "tests/test_logs/logs1"
    runner = CliRunner()
    runner.invoke(store_command, ["import", log_dir, "--log-level", "error"])
    result = runner.invoke(
        store_command, ["list", "--format", "flat", "--log-level", "error"]
    )
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert (
        lines[-2]
        == log_dir
        + "/2025-12-11T18-00-43+00-00_gpqa-diamond_NL3aygdanSgqAJfzoMFuH6.eval"
    )


def test_store_list_format_tree() -> None:
    log_dir = "tests/test_logs/logs1"
    runner = CliRunner()
    runner.invoke(store_command, ["import", log_dir, "--log-level", "error"])
    result = runner.invoke(
        store_command, ["list", "--format", "tree", "--log-level", "error"]
    )
    assert result.exit_code == 0
    assert "logs1" in result.output
    assert "gpqa-diamond" in result.output


def test_run_display_passed_to_eval_set(mock_eval_set: MagicMock) -> None:
    runner = CliRunner()
    result = runner.invoke(
        run_command,
        [CONFIG_FILE, "--display", "rich", "--log-dir-allow-dirty"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    mock_eval_set.assert_called_once()
    assert mock_eval_set.call_args.kwargs["display"] == "rich"


@pytest.mark.parametrize(
    "display", ["full", "conversation", "rich", "plain", "log", "none"]
)
def test_run_display_accepts_full_inspect_set(
    display: str, mock_eval_set: MagicMock
) -> None:
    runner = CliRunner()
    result = runner.invoke(
        run_command,
        [CONFIG_FILE, "--display", display, "--log-dir-allow-dirty"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    mock_eval_set.assert_called_once()
    assert mock_eval_set.call_args.kwargs["display"] == display


def test_run_command_resume() -> None:
    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ),
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
    ):
        mock_config_obj = MagicMock()
        mock_config.return_value = mock_config_obj

        result = runner.invoke(
            run_command,
            [CONFIG_FILE, "--resume"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0

        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED,
            options=ConfigOptions(
                overrides=[],
                args={},
                resume=True,
            ),
        )


def test_run_command_resume_and_log_dir_mutually_exclusive() -> None:
    runner = CliRunner()
    result = runner.invoke(
        run_command,
        [CONFIG_FILE, "--resume", "--log-dir", "/tmp/logs"],
    )
    assert result.exit_code != 0
    assert "--resume and --log-dir are mutually exclusive" in result.output


def test_run_command_multiple_store_filters() -> None:
    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ),
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
    ):
        mock_config_obj = MagicMock()
        mock_config.return_value = mock_config_obj

        result = runner.invoke(
            run_command,
            [
                CONFIG_FILE,
                "--store-filter",
                "tests/local_eval/src/local_eval/my_filters.py@only_success",
                "--store-filter",
                "tests/local_eval/src/local_eval/my_filters.py@only_anthropic",
            ],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        mock_config.assert_called_once_with(
            CONFIG_FILE_RESOLVED,
            options=ConfigOptions(
                store_filter=(
                    "tests/local_eval/src/local_eval/my_filters.py@only_success",
                    "tests/local_eval/src/local_eval/my_filters.py@only_anthropic",
                ),
                overrides=[],
                args={},
            ),
        )


def test_no_duplicate_short_flags() -> None:
    """Regression test for #656: -s was used by both --set and --store."""
    import warnings

    runner = CliRunner()
    with (
        patch(
            "inspect_flow._cli.run.launch",
            return_value=LaunchResult(success=True, logs=[]),
        ),
        patch("inspect_flow._cli.run.int_load_spec") as mock_config,
        warnings.catch_warnings(record=True) as caught,
    ):
        warnings.simplefilter("always")
        mock_config.return_value = MagicMock()
        runner.invoke(run_command, [CONFIG_FILE], catch_exceptions=False)

    duplicates = [w for w in caught if "is used more than once" in str(w.message)]
    assert duplicates == [], [str(w.message) for w in duplicates]
