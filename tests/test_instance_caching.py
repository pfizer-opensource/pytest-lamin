"""Tests documenting the cache-hit behaviour of the ``instance`` fixture.

The ``instance`` fixture creates a local LaminDB instance for every test. To
avoid paying the full cost repeatedly, ``_create_local_instance`` caches a
freshly initialised instance as a tar archive and extracts it on subsequent
runs (a *cache hit*).

The tests here measure that a cache hit actually reuses the cached SQLite file
instead of re-running the (expensive) django ``migrate`` step. For an instance
with many models (``bionty,pertdb``) re-running ``migrate`` is multiple times
slower than for a plain instance, which is exactly the runtime gap we want to
close.
"""

from __future__ import annotations

import contextlib
import shutil
import time
from pathlib import Path

import pytest

from pytest_lamin._internals import lamin_logger
from pytest_lamin._internals import release_module_generation
from pytest_lamin.plugin import _create_local_instance


def _create_and_teardown(
    base_dir: Path,
    cache_dir: Path | None,
    modules: list[str],
    migrate_calls: list[str],
) -> float:
    """Create an instance, record its setup time and django ``migrate`` calls.

    Resets django before and after, so the function can be called repeatedly
    within a single process, independently of the instance set up before.
    """
    import django.core.management
    import lamindb_setup
    from lamindb_setup.errors import InstanceNotFoundError

    orig_call_command = django.core.management.call_command

    def _counting_call_command(name: str, *args: object, **kwargs: object) -> object:
        if name == "migrate":
            migrate_calls.append(name)
        return orig_call_command(name, *args, **kwargs)

    # ensure a clean django state before measuring
    lamindb_setup.core.django.reset_django()  # type: ignore[no-untyped-call]

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(django.core.management, "call_command", _counting_call_command)
        start = time.perf_counter()
        info = _create_local_instance(
            base_dir=base_dir, cache_dir=cache_dir, modules=modules
        )
        elapsed = time.perf_counter() - start

    # delete the instance and reset django
    try:
        if info.path.parent.is_dir():
            shutil.rmtree(info.path.parent)
        with (
            pytest.MonkeyPatch.context() as mp,
            lamin_logger().mute(),
            contextlib.suppress(InstanceNotFoundError),
        ):
            mp.setattr(
                "lamindb_setup.core._settings_instance.InstanceSettings.is_on_hub",
                property(lambda _: False),
            )
            lamindb_setup.delete(info.name, force=True)  # type: ignore[reportPrivateImportUsage]
    finally:
        lamindb_setup.core.django.reset_django()  # type: ignore[no-untyped-call]
        release_module_generation(frozenset({"django", "lamindb", *modules}))

    return elapsed


def test_cache_hit_reuses_sqlite_without_migrate(tmp_path: Path) -> None:
    """A cache hit must not re-run django ``migrate``.

    This reproduces (and guards against) the runtime gap between a plain
    instance and a ``bionty,pertdb`` instance: on a cache hit the SQLite file is
    already fully migrated, yet the old code re-ran ``migrate`` on every setup,
    which is the dominant cost and scales with the number of models.
    """
    base_dir = tmp_path / "dbs"
    cache_dir = tmp_path / "cache"
    base_dir.mkdir()
    cache_dir.mkdir()

    # warm the tar caches (first creation is a cache miss that writes the tar)
    _create_and_teardown(base_dir, cache_dir, [], [])
    _create_and_teardown(base_dir, cache_dir, ["bionty", "pertdb"], [])

    # measure cache hits
    plain_migrate: list[str] = []
    heavy_migrate: list[str] = []
    plain = _create_and_teardown(base_dir, cache_dir, [], plain_migrate)
    heavy = _create_and_teardown(
        base_dir, cache_dir, ["bionty", "pertdb"], heavy_migrate
    )

    ratio = heavy / plain if plain else float("inf")
    print(
        f"\ncache-hit setup: plain={plain:.2f}s "
        f"bionty,pertdb={heavy:.2f}s (ratio={ratio:.1f}x)\n"
        f"migrate calls: plain={len(plain_migrate)} "
        f"bionty,pertdb={len(heavy_migrate)}"
    )

    # On a cache hit both instances must reuse the cached SQLite file and skip
    # the expensive django `migrate` reconstruction entirely.
    assert plain_migrate == [], "plain instance re-ran migrate on a cache hit"
    assert heavy_migrate == [], "bionty,pertdb instance re-ran migrate on a cache hit"


def _create_and_teardown_counting_hub(
    base_dir: Path,
    cache_dir: Path | None,
    modules: list[str],
    hub_calls: list[object],
) -> None:
    """Create an instance while counting hub client connections."""
    import lamindb_setup
    from lamindb_setup.core import _hub_client
    from lamindb_setup.errors import InstanceNotFoundError

    orig_connect_hub = _hub_client.connect_hub

    def _counting_connect_hub(*args: object, **kwargs: object) -> object:
        hub_calls.append((args, kwargs))
        return orig_connect_hub(*args, **kwargs)

    lamindb_setup.core.django.reset_django()  # type: ignore[no-untyped-call]

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(_hub_client, "connect_hub", _counting_connect_hub)
        info = _create_local_instance(
            base_dir=base_dir, cache_dir=cache_dir, modules=modules
        )

    try:
        if info.path.parent.is_dir():
            shutil.rmtree(info.path.parent)
        with (
            pytest.MonkeyPatch.context() as mp,
            lamin_logger().mute(),
            contextlib.suppress(InstanceNotFoundError),
        ):
            mp.setattr(
                "lamindb_setup.core._settings_instance.InstanceSettings.is_on_hub",
                property(lambda _: False),
            )
            lamindb_setup.delete(info.name, force=True)  # type: ignore[reportPrivateImportUsage]
    finally:
        lamindb_setup.core.django.reset_django()  # type: ignore[no-untyped-call]
        release_module_generation(frozenset({"django", "lamindb", *modules}))


def test_local_instance_creation_does_not_call_hub(tmp_path: Path) -> None:
    """Creating a local instance must not perform any hub HTTPS call.

    The storage-existence lookup that `lamindb_setup.init` runs against the hub
    is pointless for a local test instance (its storage root can never be
    registered), so it is skipped both on a cache miss (via the offline hub
    patch) and on a cache hit (which connects to a purely local instance).
    """
    base_dir = tmp_path / "dbs"
    cache_dir = tmp_path / "cache"
    base_dir.mkdir()
    cache_dir.mkdir()

    # cache miss: fresh init, previously issued a hub storage lookup. The
    # fixtures build a cache miss in a subprocess; build it in this process
    # instead (no cache), so that the hub calls of `init` are counted
    miss_calls: list[object] = []
    _create_and_teardown_counting_hub(base_dir, None, ["bionty"], miss_calls)

    # cache hit: connects to the local instance
    hit_calls: list[object] = []
    _create_and_teardown_counting_hub(base_dir, cache_dir, ["bionty"], hit_calls)

    assert miss_calls == [], "cache-miss init made a hub call"
    assert hit_calls == [], "cache-hit connect made a hub call"


def test_cache_miss_leaves_working_directory_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Building an instance must not write lamin files into the working directory.

    Since lamindb-setup 1.27, `lamindb_setup.init` writes a dev-dir marker
    (``.lamin/current_instance``) into the working directory, i.e. the user's
    project, where it would outlive the test instance.
    """
    project = tmp_path / "project"
    base_dir = tmp_path / "dbs"
    for path in (project, base_dir):
        path.mkdir()
    monkeypatch.chdir(project)

    # build in this process (no cache), the fixtures build in a subprocess
    _create_and_teardown(base_dir, None, [], [])

    assert list(project.iterdir()) == []
    assert list(base_dir.glob(".init-*")) == []
