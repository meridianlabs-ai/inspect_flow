import json
import re
from pathlib import Path

import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake
from inspect_ai._util.file import to_uri
from inspect_flow._store.deltalake import (
    LOGS,
    TABLES,
    DeltaLakeStore,
    LogEntry,
    LogRecord,
    TableDef,
    _check_table_description,
    _create_table_description,
    _file_to_log_entry,
    _task_id_col,
)
from rich.console import Console
from semver import Version

parent = str(Path.cwd() / "tests/test_logs")
dir1base = str(Path.cwd() / "tests/test_logs/logs1")
dir2base = str(Path.cwd() / "tests/test_logs/logs2")
dir1 = "file://" + dir1base
dir2 = "file://" + dir2base
log1_name = "2025-12-11T18-00-43+00-00_gpqa-diamond_NL3aygdanSgqAJfzoMFuH6.eval"
log1_path = dir1 + "/" + log1_name
log2_name = "2026-01-09T18-27-59+00-00_mmlu-0-shot_AaMwC64MK8EccYgfhUqy3n.eval"


def test_version_maintained(tmp_path: Path) -> None:
    """Test that opening a table with a higher patch version maintains that version."""
    store_path = str(tmp_path)
    # Create a table with a higher patch version
    table_def = TABLES[0]
    assert table_def.name == LOGS
    old_version = table_def.version
    new_version = str(Version.parse(old_version).bump_patch())
    table_def.version = new_version
    DeltaLakeStore(store_path=store_path, create=True)

    def check_version(store: DeltaLakeStore, version: str) -> None:
        table_path = store._table_path(table_def.name)
        dt = store._get_table(table_path)
        assert dt
        description = dt.metadata().description
        parsed = json.loads(description)
        assert parsed.get("version") == version

    # Restore the old version and open the store
    table_def.version = old_version
    store = DeltaLakeStore(store_path=store_path)
    check_version(store, new_version)
    store.import_log_path("tests/test_logs/logs1")
    check_version(store, new_version)
    store = DeltaLakeStore(store_path=store_path)
    check_version(store, new_version)

    # test that we can change the table description
    table_path = store._table_path(table_def.name)
    metadata = _create_table_description(table_def)
    dt = store._get_table(table_path)
    assert dt
    dt.alter.set_table_description(metadata)
    store = DeltaLakeStore(store_path=store_path)
    check_version(store, old_version)


def test_missing_task_identifier(tmp_path: Path) -> None:
    store_path = str(tmp_path)
    store = DeltaLakeStore(store_path=store_path)
    table_def = TABLES[0]
    assert table_def.name == LOGS

    record = LogRecord(
        log_path=to_uri(log1_path),
        task_identifier="invalid",
    )
    dict = record.to_dict()
    dict.pop(_task_id_col())  # don't set the task_identifier

    new_data = pa.Table.from_pylist(
        [dict],
        schema=LogRecord.to_schema(),
    )

    write_deltalake(
        store._table_path(LOGS),
        new_data,
        mode="append",
        storage_options=store._storage_options,
    )

    entry = _file_to_log_entry(log1_path)

    logs = store.search_for_logs({entry.task_identifier})
    assert logs[entry.task_identifier].log_file == log1_path


def test_task_identifier_version_bump(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recording_console: Console
) -> None:
    """Newer code finds logs in a store created at an older task-identifier version."""
    store_path = str(tmp_path)

    def set_version(version: int) -> str:
        monkeypatch.setattr(
            "inspect_flow._store.deltalake.TASK_IDENTIFIER_VERSION", version
        )
        col = f"task_identifier_{version}"
        assert _task_id_col() == col
        return col

    # Create the store and import logs at an older task-identifier version. Pin the
    # version explicitly so the test does not depend on inspect-ai's current value.
    old_col = set_version(1)
    store = DeltaLakeStore(store_path=store_path, create=True)
    store.import_log_path(dir1base, recursive=True)

    entry = _file_to_log_entry(log1_path)

    dt = store._open_table(LOGS)
    old_table = dt.to_pyarrow_table()
    assert old_col in old_table.column_names
    assert "task_identifier_2" not in old_table.column_names
    old_ids = {
        log: tid
        for log, tid in zip(
            old_table["log_path"].to_pylist(),
            old_table[old_col].to_pylist(),
            strict=True,
        )
    }
    assert old_ids[log1_path] == entry.task_identifier

    # Bump the task identifier version: newer code reads/writes the new column.
    new_col = set_version(2)

    # A lookup computes the missing identifiers in memory and writes nothing, so a
    # read-only store works and `--no-store-write` is honoured.
    store = DeltaLakeStore(store_path=store_path)
    revision = store._open_table(LOGS).version()
    logs = store.search_for_logs({entry.task_identifier})
    assert logs[entry.task_identifier].log_file == log1_path
    assert store._open_table(LOGS).version() == revision

    # A dry-run import recognizes the logs already in the store and writes nothing.
    recording_console.export_text()
    store.import_log_path(dir1base, recursive=True, dry_run=True)
    assert "Imported 0 new logs to store" in recording_console.export_text()
    assert store._open_table(LOGS).version() == revision

    # Appending new logs migrates: the new column is added and backfilled.
    store.import_log_path(dir2base, recursive=True)
    migrated = store._open_table(LOGS).to_pyarrow_table()
    assert new_col in migrated.column_names
    migrated_ids = {
        log: (tid_old, tid_new)
        for log, tid_old, tid_new in zip(
            migrated["log_path"].to_pylist(),
            migrated[old_col].to_pylist(),
            migrated[new_col].to_pylist(),
            strict=True,
        )
    }
    # The old column is preserved and the new column is backfilled.
    assert migrated_ids[log1_path][0] == entry.task_identifier
    assert migrated_ids[log1_path][1] == entry.task_identifier

    # Logs appended under the bumped version are found.
    log2_path = dir2 + "/" + log2_name
    entry2 = _file_to_log_entry(log2_path)
    logs2 = store.search_for_logs({entry2.task_identifier})
    assert logs2[entry2.task_identifier].log_file == log2_path


class TestCheckTableDescription:
    """Tests for _check_table_description version validation."""

    def test_newer_major_version_raises(self) -> None:
        """A stored major version newer than code raises ValueError."""
        table = TABLES[0]
        newer = str(Version.parse(table.version).bump_major())
        desc = json.dumps({"name": table.name, "version": newer})
        with pytest.raises(ValueError, match="upgrade required"):
            _check_table_description(table, desc)

    def test_newer_minor_version_raises(self) -> None:
        """A stored minor version newer than code raises ValueError."""
        table = TABLES[0]
        newer = str(Version.parse(table.version).bump_minor())
        desc = json.dumps({"name": table.name, "version": newer})
        with pytest.raises(ValueError, match="upgrade required"):
            _check_table_description(table, desc)

    def test_newer_patch_version_passes(self) -> None:
        """A stored patch version newer than code is allowed (backward compatible)."""
        table = TABLES[0]
        newer = str(Version.parse(table.version).bump_patch())
        desc = json.dumps({"name": table.name, "version": newer})
        _check_table_description(table, desc)

    def test_older_stored_version_passes(self) -> None:
        """A stored version older than the code version is allowed."""
        table = TABLES[0]
        newer_code = str(Version.parse(table.version).bump_minor())
        desc = json.dumps({"name": table.name, "version": table.version})
        newer_table = TableDef(name=table.name, version=newer_code, schema=table.schema)
        _check_table_description(newer_table, desc)

    def test_name_mismatch_raises(self) -> None:
        table = TABLES[0]
        desc = json.dumps({"name": "wrong_name", "version": table.version})
        with pytest.raises(ValueError, match="Table name mismatch"):
            _check_table_description(table, desc)

    def test_newer_major_on_open_raises(self, tmp_path: Path) -> None:
        """Opening a store whose table has a newer major version raises."""
        table_def = TABLES[0]
        old_version = table_def.version

        # Create store with bumped major version
        table_def.version = str(Version.parse(old_version).bump_major())
        try:
            DeltaLakeStore(store_path=str(tmp_path), create=True)
        finally:
            table_def.version = old_version

        # Opening with current (lower) code version should fail
        with pytest.raises(ValueError, match="upgrade required"):
            DeltaLakeStore(store_path=str(tmp_path))


def test_read_only_reads_use_one_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recording_console: Console
) -> None:
    """Read-only lookups that race a concurrent remove and import see one revision."""
    version = "inspect_flow._store.deltalake.TASK_IDENTIFIER_VERSION"
    log2_file = dir2base + "/" + log2_name

    # Two stores holding log1 under an older identifier version.
    monkeypatch.setattr(version, 1)
    stores = [str(tmp_path / name) for name in ("lookup", "import")]
    for store_path in stores:
        DeltaLakeStore(store_path=store_path, create=True).import_log_path(log1_path)
    monkeypatch.setattr(version, 2)

    # After the first read, another process replaces log1 with log2.
    compute = DeltaLakeStore._compute_task_identifiers

    def race(store_path: str) -> None:
        def racing(self: DeltaLakeStore, dt: DeltaTable) -> dict[str, str | None]:
            result = compute(self, dt)
            monkeypatch.setattr(DeltaLakeStore, "_compute_task_identifiers", compute)
            other = DeltaLakeStore(store_path=store_path)
            other.remove_log_prefix(log1_path)
            other.import_log_path(log2_file)
            return result

        monkeypatch.setattr(DeltaLakeStore, "_compute_task_identifiers", racing)

    id1 = _file_to_log_entry(log1_path).task_identifier
    id2 = _file_to_log_entry(log2_file).task_identifier

    race(stores[0])
    logs = DeltaLakeStore(store_path=stores[0]).search_for_logs({id1, id2})
    assert set(logs) == {id1}

    race(stores[1])
    DeltaLakeStore(store_path=stores[1]).import_log_path(
        [log1_path, log2_file], dry_run=True
    )
    # The last import report is the dry run's; the racing import prints before it.
    reports = re.findall(r"Imported (\d+) new log", recording_console.export_text())
    assert reports[-1] == "1"


def test_read_only_lookup_ignores_stale_identifier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A path with a row lacking the identifier is matched only by its file's identifier."""
    store = DeltaLakeStore(store_path=str(tmp_path), create=True)
    log2_file = dir2base + "/" + log2_name
    id1 = _file_to_log_entry(log1_path).task_identifier
    id2 = _file_to_log_entry(log2_file).task_identifier

    # Newer code imported log2 at log1's path; older code then overwrote the file
    # with log1 and added a row without the current identifier.
    stale = LogRecord(log_path=log1_path, task_identifier=id2).to_dict()
    missing = LogRecord(log_path=log1_path, task_identifier="").to_dict()
    missing[_task_id_col()] = None
    write_deltalake(
        store._table_path(LOGS),
        pa.Table.from_pylist([stale, missing], schema=LogRecord.to_schema()),
        mode="append",
    )
    revision = store._open_table(LOGS).version()

    assert store.search_for_logs({id2}) == {}
    assert set(store.search_for_logs({id1, id2})) == {id1}
    assert store._open_table(LOGS).version() == revision

    # The stale identifier is not matched when the file's header cannot be read.
    def unreadable(log_file: str) -> LogEntry:
        raise OSError(f"cannot read {log_file}")

    monkeypatch.setattr("inspect_flow._store.deltalake._file_to_log_entry", unreadable)
    assert store.search_for_logs({id2}) == {}
    assert store._open_table(LOGS).version() == revision
