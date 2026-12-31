import json
import os
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from logging import getLogger
from pathlib import Path
from typing import Any, NamedTuple, Sequence
from urllib.parse import urlparse

import boto3
import pyarrow as pa
import pyarrow.compute as pc
from botocore.exceptions import ClientError
from deltalake import DeltaTable, Field, write_deltalake
from deltalake.exceptions import DeltaError, TableNotFoundError
from deltalake.schema import PrimitiveType
from inspect_ai._eval.evalset import (
    TASK_IDENTIFIER_VERSION,
    list_all_eval_logs,
    task_identifier,
)
from inspect_ai._util._async import run_coroutine, tg_collect
from inspect_ai._util.file import absolute_file_path, exists, filesystem
from inspect_ai.log import EvalLog, read_eval_log, read_eval_log_async
from rich.progress import Progress, SpinnerColumn, TextColumn
from semver import Version
from typing_extensions import override

from inspect_flow._display.path_progress import PathProgressDisplay, ReadLogsProgress
from inspect_flow._store.store import FlowStoreInternal, StoreLogMatch, is_better_log
from inspect_flow._types.flow_types import LogFilter
from inspect_flow._util.console import (
    console,
    flow_print,
    path,
    quantity,
)
from inspect_flow._util.constants import PKG_NAME
from inspect_flow._util.error import NoLogsError
from inspect_flow._util.logging import PrefixLogger
from inspect_flow._util.path_util import path_str
from inspect_flow._util.util import now

logger = PrefixLogger(getLogger(__name__), prefix="flow-store")


def to_uri(path_or_uri: str) -> str:
    """Convert a file path to a URI. Already-URI inputs are returned as-is."""
    parsed = urlparse(path_or_uri)
    if parsed.scheme:
        return path_or_uri
    return "file://" + str(Path(path_or_uri).absolute())


def _task_id_col() -> str:
    return f"task_identifier_{TASK_IDENTIFIER_VERSION}"


def _escape_sql_string(s: str) -> str:
    return s.replace("'", "''")


def _get_bucket_region(bucket_name: str) -> str | None:
    """Get the region for an S3 bucket using the AWS API."""
    try:
        import boto3

        s3_client = boto3.client("s3")
        response = s3_client.get_bucket_location(Bucket=bucket_name)
        # LocationConstraint is None for us-east-1
        return response.get("LocationConstraint") or "us-east-1"
    except Exception as e:
        logger.warning(f"Failed to get bucket region for {bucket_name}: {e}")
        return None


@dataclass
class TableDef:
    name: str
    version: str
    schema: pa.Schema


LOGS = "_table_logs"


@dataclass
class LogRecord:
    log_path: str
    task_identifier: str
    ts: datetime | None = None

    def __post_init__(self) -> None:
        if self.ts is None:
            self.ts = now()

    def to_dict(self) -> dict[str, Any]:
        return {
            "log_path": self.log_path,
            _task_id_col(): self.task_identifier,
            "ts": self.ts,
        }

    @classmethod
    def to_schema(cls) -> pa.Schema:
        return pa.schema(
            [
                ("log_path", pa.string()),
                (_task_id_col(), pa.string()),
                ("ts", pa.timestamp("ms")),
            ]
        )


TABLES: list[TableDef] = [
    TableDef(
        name=LOGS,
        version="0.2.0",
        schema=LogRecord.to_schema(),
    ),
]


def _create_table_description(table: TableDef) -> str:
    description = {"name": table.name, "version": table.version}
    return json.dumps(description)


def _check_table_description(table: TableDef, description: str) -> None:
    parsed = json.loads(description)
    if parsed.get("name") != table.name:
        raise ValueError(
            f"Table name mismatch: expected {table.name}, got {parsed.get('name')}"
        )
    if parsed.get("version") != table.version:
        stored = Version.parse(parsed.get("version"), optional_minor_and_patch=True)
        code = Version.parse(table.version, optional_minor_and_patch=True)
        if stored.major > code.major or stored.minor > code.minor:
            raise ValueError(
                f"Table {table.name} version mismatch: supported {table.version}, got {parsed.get('version')}. {PKG_NAME} upgrade required."
            )


class LogEntry(NamedTuple):
    task_identifier: str
    log_path: str


def _file_to_log_entry(log_file: str) -> LogEntry:
    header = read_eval_log(log_file, header_only=True)
    tid = task_identifier(header, None)
    assert tid
    return LogEntry(task_identifier=tid, log_path=to_uri(log_file))


def _add_log_dir(
    log_dir: str, recursive: bool, entries: list[LogEntry], verbose: bool
) -> None:
    with ReadLogsProgress() as progress:
        dir_logs = list_all_eval_logs(
            log_dir=log_dir, recursive=recursive, progress=progress
        )
    if not dir_logs:
        raise NoLogsError(f"No logs found in directory: {log_dir}")
    if verbose:
        for log in dir_logs:
            flow_print(path(log.info.name))
    entries.extend(
        LogEntry(task_identifier=log.task_identifier, log_path=to_uri(log.info.name))
        for log in dir_logs
    )


def _remove_prefix(
    prefix: str,
    recursive: bool,
    logs: set[str],
    logs_to_remove: set[str],
) -> None:
    is_dir = prefix.endswith(("/", os.sep))
    if not urlparse(prefix).scheme:
        # Resolve local paths as import_log_path does; URIs keep a trailing sep.
        prefix = absolute_file_path(prefix)
    prefix = to_uri(prefix)
    sep = filesystem(prefix).sep
    if is_dir and not prefix.endswith(sep):
        # Resolving a local path drops its trailing separator; keep it so that
        # "logs/run_1/" does not also match "logs/run_10/".
        prefix += sep
    if prefix in logs:
        logs_to_remove.add(prefix)
        return
    prefix_len = len(prefix)
    for log in list(logs):
        if log.startswith(prefix):
            remainder = log[prefix_len:]
            if remainder.startswith(sep):
                remainder = remainder[len(sep) :]
            if recursive:
                logs_to_remove.add(log)
            elif sep not in remainder:
                logs_to_remove.add(log)


class DeltaLakeStore(FlowStoreInternal):
    """Delta Lake implementation of FlowStore.

    Stores log directory paths in a Delta Lake table for scalable,
    concurrent-safe storage with S3 compatibility.
    """

    def __init__(
        self,
        store_path: str,
        create: bool = False,
        log_filter: LogFilter | None = None,
    ) -> None:
        self._log_filter = log_filter
        self._root_path = store_path
        self._store_path = store_path + filesystem(store_path).sep + "flow_store"

        self._fs = filesystem(self._store_path)
        self._storage_options = self._get_storage_options()
        self.exists = False
        found = [self._init_table(table, create=create) for table in TABLES]
        if any(found):
            logger.info("Using store: %s", path(store_path))
            self.exists = True
        else:
            logger.info("Store not found")
            if create:
                logger.info("Creating store: %s", path(store_path))
                self.exists = True

    def _filter_logs(self, logs: set[str], filter: LogFilter | None) -> set[str]:
        if filter and self._log_filter:
            raise ValueError(
                "Cannot specify both a per-call filter and a store-level filter."
            )
        filter = filter or self._log_filter
        if not filter:
            return logs

        async def _read(log: str) -> tuple[str, EvalLog | None]:
            try:
                return log, await read_eval_log_async(log, header_only=True)
            except Exception as e:
                logger.info(f"Failed to read log {path_str(log)} for filtering. {e}")
                return log, None

        results = run_coroutine(tg_collect([partial(_read, log) for log in logs]))
        return {
            log
            for log, eval_log in results
            if eval_log is not None and filter(eval_log)
        }

    def _get_storage_options(self) -> dict[str, str] | None:
        if not self._fs.is_s3():
            return None
        bucket_name, _, _ = self._fs.fs.split_path(self._store_path)
        region = _get_bucket_region(bucket_name)

        options: dict[str, str] = {}
        if region:
            options["AWS_REGION"] = region

        for env_key in (
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_SESSION_TOKEN",
        ):
            if value := os.environ.get(env_key):
                options[env_key] = value

        # Support custom S3 endpoints (e.g., moto for testing, MinIO, LocalStack)
        if endpoint_url := os.environ.get("AWS_ENDPOINT_URL"):
            options["AWS_ENDPOINT_URL"] = endpoint_url
            # Allow HTTP for local testing endpoints
            if endpoint_url.startswith("http://127.0.0.1"):
                options["AWS_ALLOW_HTTP"] = "true"

        return options if options else None

    def _table_path(self, table_name: str) -> str:
        return f"{self._store_path}/{table_name}"

    def _open_table(self, table_name: str) -> DeltaTable:
        return DeltaTable(
            self._table_path(table_name),
            storage_options=self._storage_options,
        )

    def _get_table(self, table_path: str) -> DeltaTable | None:
        try:
            return DeltaTable(table_path, storage_options=self._storage_options)
        except (TableNotFoundError, OSError):
            return None
        except DeltaError:
            # deltalake >= 1.8 raises a plain DeltaError, not TableNotFoundError, for a missing bucket
            if self._fs.is_s3() and self._bucket_missing():
                return None
            raise

    def _bucket_missing(self) -> bool:
        bucket, _, _ = self._fs.fs.split_path(self._store_path)
        endpoint = (self._storage_options or {}).get("AWS_ENDPOINT_URL")
        try:
            boto3.client("s3", endpoint_url=endpoint).head_bucket(Bucket=bucket)
            return False
        except ClientError as e:
            return e.response["ResponseMetadata"]["HTTPStatusCode"] == 404
        except Exception:
            # a bucket we cannot check (no credentials, local failure) is not a missing one
            return False

    def _init_table(self, table: TableDef, create: bool) -> bool:
        table_path = self._table_path(table.name)
        if dt := self._get_table(table_path):
            logger.info(f"Existing table: {table_path}")
            _check_table_description(table, dt.metadata().description)
            return True
        elif create:
            logger.info(f"Creating table: {table_path}")
            fs = filesystem(table_path)
            # Create _store_path first to make it less likely to need to create an s3 bucket, which can cause errors
            fs.mkdir(self._store_path, exist_ok=True)
            fs.mkdir(table_path, exist_ok=True)
            metadata = _create_table_description(table)
            empty_table = pa.Table.from_pylist([], schema=table.schema)
            write_deltalake(
                table_path,
                empty_table,
                description=metadata,
                storage_options=self._storage_options,
            )
            return False
        else:
            return False

    @property
    @override
    def store_path(self) -> str:
        return self._root_path

    @property
    @override
    def version(self) -> str:
        dt = self._open_table(LOGS)
        desc = json.loads(dt.metadata().description)
        return desc.get("version", "unknown")

    @override
    def add_run_logs(self, eval_logs: list[EvalLog]) -> None:
        entries = [
            LogEntry(
                task_identifier=task_identifier(log, None),
                log_path=to_uri(log.location),
            )
            for log in eval_logs
        ]
        self._add_logs(entries, dry_run=False)

    @override
    def import_log_path(
        self,
        log_path: str | Sequence[str],
        recursive: bool = False,
        dry_run: bool = False,
        verbose: bool = False,
    ) -> None:
        if isinstance(log_path, str):
            log_path = [log_path]
        # Collect dirs and logs to add
        flow_print("\nImporting logs to store")
        entries: list[LogEntry] = []
        for p in log_path:
            p = absolute_file_path(p)
            fs = filesystem(p)
            if not fs.exists(p):
                flow_print("Error: Path", path(p), "does not exist", format="error")
                continue
            info = fs.info(p)
            if info.type == "file":
                if verbose:
                    flow_print(path(p))
                entries.append(_file_to_log_entry(p))
            else:
                dir = to_uri(p)
                _add_log_dir(
                    log_dir=dir, recursive=recursive, entries=entries, verbose=verbose
                )
        num_added = self._add_logs(entries, dry_run=dry_run)
        flow_print(
            f"Imported {quantity(num_added, 'new log')} to store",
            format="success" if num_added > 0 else "warning",
        )

    @override
    def remove_log_prefix(
        self,
        prefix: str | Sequence[str],
        missing: bool = False,
        recursive: bool = False,
        dry_run: bool = False,
        verbose: bool = True,
        filter: LogFilter | None = None,
    ) -> None:
        if isinstance(prefix, str):
            prefix = [prefix]

        flow_print("\nRemoving logs from store")
        logs = self.get_logs()
        logs_to_remove: set[str] = set()
        for p in prefix:
            _remove_prefix(p, recursive, logs, logs_to_remove)
        if missing:
            logs_list = list(logs)
            with PathProgressDisplay(
                "Scanning for missing logs", len(logs_list)
            ) as display:
                for log in logs_list:
                    try:
                        if exists(log):
                            continue
                    except Exception as e:
                        logger.warning(f"Failed to check existence of log {log}: {e}")
                    finally:
                        display.advance(log)
                    logs_to_remove.add(log)

        logs_to_remove = self._filter_logs(logs_to_remove, filter)

        if not logs_to_remove:
            flow_print("No logs found to remove from store", format="warning")
        else:
            if verbose:
                for log in sorted(logs_to_remove):
                    flow_print(path(log))
            if dry_run:
                flow_print(
                    f"Removed {quantity(len(logs_to_remove), 'log')} from store",
                    format="success",
                )
            else:
                num_deleted_rows = self._remove_logs(list(logs_to_remove))
                flow_print(
                    f"Removed {quantity(num_deleted_rows, 'log')} from store",
                    format="success",
                )

    def _remove_logs(self, logs_to_remove: Sequence[str]) -> int:
        if not logs_to_remove:
            return 0
        dt = self._open_table(LOGS)
        quoted_logs = ", ".join(
            f"'{_escape_sql_string(log)}'" for log in logs_to_remove
        )
        metrics = dt.delete(predicate=f"log_path IN ({quoted_logs})")
        return metrics.get("num_deleted_rows", 0)

    def _add_logs(self, entries: list[LogEntry], dry_run: bool) -> int:
        if not entries:
            return 0
        task_ids = {e.task_identifier for e in entries}
        existing_logs = self._get_logs(task_ids, write=not dry_run)
        new_entries = [
            e
            for e in entries
            if e.log_path not in existing_logs.get(e.task_identifier, set())
        ]
        if not new_entries:
            return 0
        if dry_run:
            return len(new_entries)

        new_data = pa.Table.from_pylist(
            [
                LogRecord(
                    log_path=e.log_path,
                    task_identifier=e.task_identifier,
                ).to_dict()
                for e in new_entries
            ],
            schema=LogRecord.to_schema(),
        )

        write_deltalake(
            self._table_path(LOGS),
            new_data,
            mode="append",
            schema_mode="merge",
            storage_options=self._storage_options,
        )
        return len(new_entries)

    @override
    def search_for_logs(self, task_ids: set[str]) -> dict[str, StoreLogMatch]:
        results: dict[str, StoreLogMatch] = {}
        indexed_logs = self._get_logs(set(task_ids), write=False)
        for task_id in task_ids:
            if task_id not in indexed_logs:
                continue
            logs = indexed_logs[task_id]
            best_log: str | None = None
            best_eval_log: EvalLog | None = None
            task_duplicates: list[str] = []
            for log in logs:
                try:
                    eval_log = read_eval_log(log, header_only=True)
                except Exception as e:
                    logger.info(
                        f"Failed to read log {path_str(log)} referenced from the store. {e}"
                    )
                    continue
                if self._log_filter and not self._log_filter(eval_log):
                    continue
                if is_better_log(eval_log, best_eval_log):
                    if best_log:
                        task_duplicates.append(best_log)
                    best_log = log
                    best_eval_log = eval_log
                else:
                    task_duplicates.append(log)
            if best_log:
                results[task_id] = StoreLogMatch(
                    log_file=best_log, duplicate_logs=task_duplicates
                )
        return results

    @override
    def get_logs(self, filter: LogFilter | None = None) -> set[str]:
        dt = self._open_table(LOGS)
        table = dt.to_pyarrow_table()
        logs = {path for path in table["log_path"].to_pylist() if path is not None}
        return self._filter_logs(logs, filter)

    def _get_logs(self, task_ids: set[str], write: bool = True) -> dict[str, set[str]]:
        if write:
            self._set_task_identifiers()
        dt = self._open_table(LOGS)
        computed = {} if write else self._compute_task_identifiers(dt)

        result: dict[str, set[str]] = {}
        for log_path, task_id in computed.items():
            if task_id in task_ids:
                result.setdefault(task_id, set()).add(log_path)

        if _task_id_col() not in [f.name for f in dt.schema().fields]:
            return result
        # deltalake 1.6 writes string columns as parquet `string_view`, and
        # pyarrow 24's Acero scanner has no comparison kernels for that type,
        # so every form of pushdown filter (isin, equal, cast.isin, deltalake's
        # own `filters=` arg) fails. We materialize the two needed columns —
        # Acero casts string_view→string during scan — then filter in Python.
        # Retest with later pyarrow versions: once the missing kernels land
        # (or deltalake stops emitting string_view), switch back to passing
        # `filter=pc.field(_task_id_col()).isin(task_ids)` to to_table for
        # proper predicate pushdown.
        table = dt.to_pyarrow_dataset().to_table(columns=[_task_id_col(), "log_path"])
        mask = pc.is_in(table[_task_id_col()], value_set=pa.array(list(task_ids)))
        table = table.filter(mask)

        for task_id, log_path in zip(
            table[_task_id_col()].to_pylist(),
            table["log_path"].to_pylist(),
            strict=True,
        ):
            if task_id is None or log_path is None or log_path in computed:
                continue
            if task_id not in result:
                result[task_id] = set()
            result[task_id].add(log_path)
        return result

    def _ensure_task_id_col(self) -> DeltaTable:
        """Add the current task identifier column to a store written by older code."""
        dt = self._open_table(LOGS)
        if _task_id_col() not in [f.name for f in dt.schema().fields]:
            dt.alter.add_columns(Field(_task_id_col(), PrimitiveType("string")))
            dt = self._open_table(LOGS)
        return dt

    def _set_task_identifiers(self) -> None:
        """Find logs with missing task_identifier and compute it from the log header."""
        dt = self._ensure_task_id_col()
        logs_to_update = {
            path: task_id
            for path, task_id in self._compute_task_identifiers(dt).items()
            if task_id
        }
        if not logs_to_update:
            return

        update_table = pa.Table.from_pydict(
            {
                "log_path": list(logs_to_update.keys()),
                _task_id_col(): list(logs_to_update.values()),
            }
        )

        dt.merge(
            source=update_table,
            predicate="target.log_path = source.log_path",
            source_alias="source",
            target_alias="target",
        ).when_matched_update({_task_id_col(): f"source.{_task_id_col()}"}).execute()

    def _compute_task_identifiers(self, dt: DeltaTable) -> dict[str, str | None]:
        table = dt.to_pyarrow_table()
        log_paths = table["log_path"].to_pylist()
        task_ids = (
            table[_task_id_col()].to_pylist()
            if _task_id_col() in table.column_names
            else [None] * len(log_paths)
        )

        log_paths_to_update: list[str] = [
            log_path
            for log_path, task_id in zip(log_paths, task_ids, strict=True)
            if not task_id and log_path is not None
        ]

        if not log_paths_to_update:
            return {}

        flow_print("\nComputing store task identifiers")
        logs_to_update: dict[str, str | None] = dict.fromkeys(log_paths_to_update)
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            TextColumn("[progress.percentage]{task.completed}/{task.total}"),
            console=console,
            transient=True,
        ) as progress:
            progress_task = progress.add_task(
                "Computing", total=len(log_paths_to_update)
            )
            for log_path in log_paths_to_update:
                try:
                    entry = _file_to_log_entry(log_path)
                    logs_to_update[log_path] = entry.task_identifier
                except Exception as e:
                    logger.info(f"Failed to read log {path_str(log_path)}: {e}")
                progress.advance(progress_task)
        return logs_to_update
