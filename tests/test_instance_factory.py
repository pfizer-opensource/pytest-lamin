"""Tests for the ``instance_factory`` fixture.

Code that works across instances, e.g. syncing records from a source to a target
instance, needs more than the one instance the ``instance`` fixture provides.
The factory creates further, independently named instances that can be reached
by slug, without changing the instance that ``ln`` is connected to.
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from pytest_lamin.plugin import _build_cached_instance_in_subprocess
from pytest_lamin.types import BiontyModuleType
from pytest_lamin.types import InstanceFactory
from pytest_lamin.types import LamindbModuleType
from pytest_lamin.types import TestInstanceInfo


def _settings_file(info: TestInstanceInfo) -> Path:
    from lamindb_setup.core._settings_store import instance_settings_file

    owner, name = info.slug.split("/")
    return instance_settings_file(name, owner)


def _current_instance_settings() -> str | None:
    from lamindb_setup.core._settings_store import current_instance_settings_file

    path = current_instance_settings_file()
    return path.read_text() if path.is_file() else None


def _storage_records(info: TestInstanceInfo) -> list[tuple[str, str, str]]:
    sqlite_file = info.path / ".lamindb" / "lamin.db"
    with contextlib.closing(sqlite3.connect(sqlite_file)) as connection:
        return connection.execute(
            "SELECT uid, root, instance_uid FROM lamindb_storage"
        ).fetchall()


def test_extra_instances_do_not_change_the_connected_instance(
    instance: TestInstanceInfo,
    ln: LamindbModuleType,
    instance_factory: InstanceFactory,
) -> None:
    import lamindb_setup

    current = _current_instance_settings()

    source = instance_factory("source")
    target = instance_factory("target")

    assert len({instance.slug, source.slug, target.slug}) == 3
    assert len({instance.path.parent, source.path.parent, target.path.parent}) == 3
    assert source.name.startswith("test-db-local-source--lamindb@")
    assert source.slug == f"anonymous/{source.name}"
    assert _settings_file(source).is_file()
    assert _settings_file(target).is_file()
    # `ln` is still connected to `instance`
    assert _current_instance_settings() == current
    assert lamindb_setup.settings.instance.slug == instance.slug  # type: ignore[reportPrivateImportUsage]
    ln.ULabel(name="in-instance").save()
    assert ln.ULabel.filter(name="in-instance").count() == 1
    assert ln.DB(source.slug).ULabel.filter(name="in-instance").count() == 0


def test_extra_instances_have_their_own_storage(
    instance_factory: InstanceFactory,
) -> None:
    from lamindb_setup.core._settings_storage import instance_uid_from_uuid

    source = instance_factory("source")
    target = instance_factory("target")

    assert source.path.name != target.path.name
    for info in (source, target):
        instance_id = uuid.uuid5(uuid.NAMESPACE_URL, info.slug)
        ((uid, root, instance_uid),) = _storage_records(info)
        assert uid == info.path.name
        assert Path(root) == info.path
        assert instance_uid == instance_uid_from_uuid(instance_id)
        marker = (info.path / ".lamindb" / "storage_uid.txt").read_text()
        assert marker.splitlines()[0] == uid
        assert f"instance_slug={info.slug}" in marker.splitlines()
        assert f"instance_id={instance_id.hex}" in marker.splitlines()


def test_subprocess_connects_to_extra_instance_by_slug(
    instance: TestInstanceInfo,
    ln: LamindbModuleType,
    instance_factory: InstanceFactory,
) -> None:
    source = instance_factory("source")
    current = _current_instance_settings()
    code = (
        "import sys\n"
        "import lamindb as ln\n"
        "ln.connect(sys.argv[1])\n"
        "ln.ULabel(name='from-subprocess').save()\n"
        # saving an artifact looks the default storage up by its root and checks
        # that it is managed by the connected instance
        "storage = ln.setup.settings.storage\n"
        "assert storage.record.uid == storage.uid\n"
        "assert storage.record.instance_uid == ln.setup.settings.instance.uid\n"
    )

    result = subprocess.run(
        [sys.executable, "-c", code, source.slug],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert ln.DB(source.slug).ULabel.filter(name="from-subprocess").count() == 1
    assert ln.ULabel.filter(name="from-subprocess").count() == 0
    assert _current_instance_settings() == current


@pytest.mark.parametrize("instance", ["bionty"], indirect=True)
def test_extra_instance_with_modules(
    instance: TestInstanceInfo,
    ln: LamindbModuleType,
    bt: BiontyModuleType,
    instance_factory: InstanceFactory,
) -> None:
    source = instance_factory("source", modules=["bionty"])

    assert "--bionty@" in source.name
    bt.Organism(name="Nyan Cat").save()  # pyright: ignore[reportCallIssue]
    source_db = ln.DB(source.slug)
    assert source_db.bionty.Organism.filter(name="Nyan Cat").count() == 0


@pytest.mark.parametrize("name", ["", "Source", "source--a", "-source", "a/b", "a_b"])
def test_invalid_name_raises(instance_factory: InstanceFactory, name: str) -> None:
    with pytest.raises(ValueError, match="invalid instance name"):
        instance_factory(name)


def test_duplicate_name_raises(instance_factory: InstanceFactory) -> None:
    instance_factory("source")
    with pytest.raises(ValueError, match="already created"):
        instance_factory("source", modules="bionty")


def test_failed_cache_build_raises(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="building the cached instance"):
        _build_cached_instance_in_subprocess(
            tmp_path / "x.tar", tmp_path, ["not-an-installed-module"]
        )
    assert list(tmp_path.iterdir()) == []


INNER_TESTS = """
import json
import os
from pathlib import Path


def test_factory_only(instance_factory):
    source = instance_factory("source", modules="bionty")
    settings_dir = Path(os.environ["LAMIN_SETTINGS_DIR"], ".lamin")
    owner, name = source.slug.split("/")
    record = {
        "path": str(source.path),
        "settings_file": str(settings_dir / f"instance--{owner}--{name}.env"),
    }
    assert Path(record["path"]).is_dir()
    assert Path(record["settings_file"]).is_file()
    Path("record.json").write_text(json.dumps(record))
"""


def test_cold_cache_and_teardown(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "PYTEST_XDIST_WORKER",
        "PYTEST_LAMIN_DIR",
        "PYTEST_LAMIN_DATABASES_DIR_PATH",
    ):
        monkeypatch.delenv(name, raising=False)
    pytester.makeini("[pytest]\n")
    pytester.makepyfile(INNER_TESTS)

    pytester.runpytest_subprocess().assert_outcomes(passed=1)

    record = json.loads((pytester.path / "record.json").read_text())
    root = pytester.path / ".pytest_lamin"
    # the cache was built without connecting the worker to an instance
    assert len(list(root.glob("cache/test-db-local--*--bionty@*.tar"))) == 1
    assert not (root / "master/settings/.lamin/current_instance.env").exists()
    # the instance was deleted after the test
    assert not Path(record["path"]).parent.exists()
    assert not Path(record["settings_file"]).exists()
    assert os.listdir(root / "master" / "databases") == []
