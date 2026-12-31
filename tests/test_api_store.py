import json
import os
import shutil
from collections.abc import Generator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import boto3
import pytest
from botocore.client import BaseClient
from deltalake.exceptions import DeltaError
from inspect_flow._store import deltalake
from inspect_flow.api import FlowStore, store_get
from s3fs import S3FileSystem

from tests.conftest import MotoServer

parent = str(Path.cwd() / "tests/test_logs")
dir1base = str(Path.cwd() / "tests/test_logs/logs1")
dir2base = str(Path.cwd() / "tests/test_logs/logs2")
dir1 = "file://" + dir1base
dir2 = "file://" + dir2base
log1_name = "2025-12-11T18-00-43+00-00_gpqa-diamond_NL3aygdanSgqAJfzoMFuH6.eval"
log1_path = dir1base + "/" + log1_name


def test_store_import() -> None:
    store: FlowStore = store_get()
    assert len(store.get_logs()) == 0
    store.import_log_path(dir1)
    assert len(store.get_logs()) == 2
    store.import_log_path(dir2)
    assert len(store.get_logs()) == 3
    store.import_log_path(dir1)
    assert len(store.get_logs()) == 3
    store.import_log_path(dir2, recursive=True)
    assert len(store.get_logs()) == 4
    store.import_log_path(dir1)
    assert len(store.get_logs()) == 4


def test_store_import_recursive() -> None:
    store: FlowStore = store_get()
    assert len(store.get_logs()) == 0
    store.import_log_path(parent, recursive=True)
    assert len(store.get_logs()) == 4


def test_store_import_add_recursive() -> None:
    store: FlowStore = store_get()
    assert len(store.get_logs()) == 0
    store.import_log_path(dir2, recursive=False)
    logs = store.get_logs()
    assert len(logs) == 1
    store.remove_log_prefix(list(logs))
    assert len(store.get_logs()) == 0

    store.import_log_path(dir2, recursive=True)
    logs = store.get_logs()
    assert len(logs) == 2
    store.remove_log_prefix(list(logs))
    logs = store.get_logs()
    assert len(logs) == 0


def test_store_remove() -> None:
    store: FlowStore = store_get()
    store.import_log_path(dir1)
    logs = store.get_logs()
    assert len(logs) == 2
    store.remove_log_prefix(logs.pop())
    assert len(store.get_logs()) == 1
    store.remove_log_prefix(dir1)
    assert len(store.get_logs()) == 0


def test_store_trailing_slash() -> None:
    store: FlowStore = store_get()
    store.import_log_path(dir1 + "/")
    assert len(store.get_logs()) == 2
    store.remove_log_prefix(dir1 + "/")
    assert len(store.get_logs()) == 0


def test_store_remove_trailing_slash_skips_sibling_dirs(tmp_path: Path) -> None:
    for name in ["run_1", "run_10"]:
        (tmp_path / name).mkdir()
        shutil.copy(log1_path, tmp_path / name)
    store: FlowStore = store_get()
    store.import_log_path(str(tmp_path), recursive=True)
    assert len(store.get_logs()) == 2

    store.remove_log_prefix(str(tmp_path / "run_1") + "/", recursive=True)
    assert store.get_logs() == {"file://" + str(tmp_path / "run_10" / log1_name)}

    # Without the trailing slash the prefix is still a plain string prefix.
    store.remove_log_prefix(str(tmp_path / "run_1"), recursive=True)
    assert len(store.get_logs()) == 0


@pytest.mark.parametrize("recursive", [True, False])
def test_store_remove_trailing_slash_windows_sep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recursive: bool
) -> None:
    for name in ["run_1", "run_10"]:
        (tmp_path / name).mkdir()
        shutil.copy(log1_path, tmp_path / name)
    store: FlowStore = store_get()
    store.import_log_path(str(tmp_path), recursive=True)

    # On Windows os.sep is a backslash, but stored paths use forward slashes.
    monkeypatch.setattr(deltalake, "os", SimpleNamespace(sep="\\", environ=os.environ))
    store.remove_log_prefix(str(tmp_path / "run_1") + "/", recursive=recursive)
    assert store.get_logs() == {"file://" + str(tmp_path / "run_10" / log1_name)}


def test_store_remove_escaping(mock_s3: BaseClient) -> None:
    dir = "s3://test-bucket/user's logs"
    log_name = "2025-12-11T18-00-43+00-00_gpqa-diamond_NL3aygdanSgqAJfzoMFuH6.eval"
    local_path = dir1base + "/" + log_name
    mock_s3.upload_file(local_path, "test-bucket", "user's logs/" + log_name)

    store: FlowStore = store_get()
    assert len(store.get_logs()) == 0
    store.import_log_path(dir)
    store.remove_log_prefix(dir)
    assert len(store.get_logs()) == 0


def test_local_log_remote_store(mock_s3: BaseClient) -> None:
    store: FlowStore = store_get(store="s3://test-bucket/test-store")
    assert len(store.get_logs()) == 0
    store.import_log_path(dir1)
    assert len(store.get_logs()) == 2


def test_store_reopen_encoded_uri(tmp_path: Path) -> None:
    store_dir = tmp_path / "team store"
    store_get(str(store_dir)).import_log_path(dir1)
    assert len(store_get(store_dir.as_uri(), create=False).get_logs()) == 2


def test_store_reopen_encoded_uri_damaged(tmp_path: Path) -> None:
    store_dir = tmp_path / "team store"
    store_get(str(store_dir)).import_log_path(dir1)
    log_dir = store_dir / "flow_store" / "_table_logs" / "_delta_log"
    max(log_dir.glob("*.json")).write_text("{")
    with pytest.raises(DeltaError):
        store_get(store_dir.as_uri(), create=False)


@pytest.fixture
def public_s3_store(
    mock_s3: BaseClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[str, None, None]:
    store = "s3://test-bucket/store"
    store_get(store).import_log_path(dir1)
    mock_s3.put_bucket_policy(
        Bucket="test-bucket",
        Policy=json.dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": "*",
                        "Action": ["s3:GetObject", "s3:ListBucket"],
                        "Resource": [
                            "arn:aws:s3:::test-bucket/*",
                            "arn:aws:s3:::test-bucket",
                        ],
                    }
                ],
            }
        ),
    )
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AWS_SKIP_SIGNATURE", "true")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "missing"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    config = tmp_path / "aws_config"
    config.write_text("[default]\ncredential_process = /missing/helper\n")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(config))
    # s3fs caches clients, and a cached client would keep the old credentials
    S3FileSystem.clear_instance_cache()
    yield store
    S3FileSystem.clear_instance_cache()


def test_store_reopen_s3_unsigned(public_s3_store: str) -> None:
    assert len(store_get(public_s3_store, create=False).get_logs()) == 2


def test_store_s3_unsigned_damaged(public_s3_store: str, mock_s3: BaseClient) -> None:
    mock_s3.put_object(
        Bucket="test-bucket",
        Key="store/flow_store/_table_logs/_delta_log/00000000000000000001.json",
        Body=b"{",
    )
    with pytest.raises(DeltaError):
        store_get(public_s3_store, create=False)


def test_store_s3_damaged_other_endpoint(
    mock_s3: BaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    store_get("s3://test-bucket/store").import_log_path(dir1)
    server_b = MotoServer()
    try:
        monkeypatch.setenv("AWS_ENDPOINT_URL", server_b.url)
        client_b = boto3.client("s3")
        client_b.create_bucket(Bucket="bucket-b")
        client_b.put_object(
            Bucket="bucket-b",
            Key="store/flow_store/_table_logs/_delta_log/00000000000000000000.json",
            Body=b"{",
        )
        with pytest.raises(DeltaError):
            store_get("s3://bucket-b/store")
    finally:
        server_b.stop()
    assert "bucket-b" not in [b["Name"] for b in mock_s3.list_buckets()["Buckets"]]


def test_store_s3_delta_error_unchecked_bucket(public_s3_store: str) -> None:
    error = DeltaError("Kernel error: File not found")
    with patch.object(deltalake, "DeltaTable", side_effect=error):
        with pytest.raises(DeltaError):
            store_get(public_s3_store, create=False)


def test_refresh_removes(tmp_path: Path) -> None:
    store: FlowStore = store_get()
    dir1 = tmp_path / "logs1"
    dir1.mkdir()
    shutil.copy(log1_path, dir1)
    dir2 = tmp_path / "logs2"
    dir2.mkdir()
    shutil.copy(log1_path, dir2)

    store.import_log_path(str(dir1 / log1_name))
    store.import_log_path(str(dir2))
    assert len(store.get_logs()) == 2

    shutil.rmtree(dir1)
    shutil.rmtree(dir2)
    store.remove_log_prefix([], missing=True)
    assert len(store.get_logs()) == 0
