"""Everything the plugin needs from private APIs of lamindb and its dependencies.

A test plugin has to do things lamindb doesn't offer a public API for: create
local instances without contacting LaminHub, move a cached instance to another
directory, switch django between instances with other modules within one
process, and reset the state that lamindb keeps per process between tests. The
plugin therefore relies on private functions, attributes, environment variables
and the database schema of lamindb-setup and lamindb, and on internals of django
and the standard library.

All of these are bundled in this module, so that it is clear what a new release
of these packages can break, and every helper explains why it is needed. The
``tests (..., lamindb-core latest)`` CI job runs the test suite against the
newest releases to catch such breakage early.
"""

from __future__ import annotations

import contextlib
import importlib
import operator
import os
import sys
import typing
import weakref
from collections.abc import Generator
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any

import pytest

if TYPE_CHECKING:
    from uuid import UUID

    from lamindb_setup.core._settings_instance import InstanceSettings


# === logging =================================================================


def lamin_logger() -> Any:
    """Return the logger of lamindb.

    lamindb-setup 1.26 (lamindb-core 2.11) replaced the logger of the archived
    lamin-utils package with its own, so muting the lamin-utils logger no
    longer mutes lamindb. Older lamindb-setup releases depend on lamin-utils
    and log via its logger, so it is always installed there.
    """
    import lamindb_setup

    logger = getattr(lamindb_setup, "logger", None)
    if logger is None:  # lamindb-setup < 1.26
        logger = importlib.import_module("lamin_utils").logger
    return logger


# === instances without LaminHub ==============================================


@contextlib.contextmanager
def offline_hub_storage_lookup() -> Generator[None, None, None]:
    """Skip the hub storage lookup during `init` for local anonymous instances.

    When initializing a fresh instance, `lamindb_setup.init` calls
    `init_storage` -> `init_storage_hub`, which for an anonymous user issues a
    read-only ``SELECT`` against the hub's ``storage`` table over HTTPS to check
    whether the storage root is already registered. For a local test instance
    the storage root is a fresh local filesystem path that can never be on the
    hub, so the lookup is guaranteed to return ``"hub-record-not-created"``.

    This wraps `init_storage_hub` so that for a local, anonymous, tokenless call
    it returns that guaranteed result directly (skipping the network round-trip
    and its flakiness), while delegating every other case to the original
    implementation unchanged.
    """
    from lamindb_setup.core import _hub_core

    original_init_storage_hub = _hub_core.init_storage_hub

    def _init_storage_hub(ssettings, *args, **kwargs):  # type: ignore[no-untyped-def]
        import lamindb_setup

        settings = lamindb_setup.settings  # type: ignore[reportPrivateImportUsage]
        is_anonymous = (
            settings.user.handle == "anonymous" and kwargs.get("access_token") is None
        )
        if is_anonymous and not ssettings.type_is_cloud:
            # local storage root is never registered on the hub for tests
            return "hub-record-not-created"
        return original_init_storage_hub(ssettings, *args, **kwargs)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(_hub_core, "init_storage_hub", _init_storage_hub)
        yield


@contextlib.contextmanager
def storage_uid_for_init(uid: str) -> Generator[None, None, None]:
    """Make ``lamindb_setup.init`` use ``uid`` as the storage uid.

    The plugin names the storage root of an instance after its storage uid,
    which is how it finds the uid of an extracted cached instance again. ``init``
    generates a random uid unless this private environment variable is set.
    """
    had_env_key = "LAMINDB_STORAGE_LNID_INIT" in os.environ
    old_env_value = os.environ.get("LAMINDB_STORAGE_LNID_INIT")
    try:
        os.environ["LAMINDB_STORAGE_LNID_INIT"] = uid
        yield
    finally:
        if had_env_key and old_env_value is not None:
            os.environ["LAMINDB_STORAGE_LNID_INIT"] = old_env_value
        else:
            os.environ.pop("LAMINDB_STORAGE_LNID_INIT", None)


def new_storage_uid() -> str:
    """Return a random storage uid, generated like lamindb-setup generates them."""
    from lamindb_setup.core._settings_storage import base62

    return base62(12)


def delete_instance_offline(name: str) -> None:
    """Delete the settings of a local instance without contacting LaminHub.

    ``lamindb_setup.delete`` checks whether the instance is registered on
    LaminHub, which a local test instance never is.
    """
    import lamindb_setup
    from lamindb_setup.errors import InstanceNotFoundError

    with (
        pytest.MonkeyPatch.context() as mp,
        lamin_logger().mute(),
        contextlib.suppress(InstanceNotFoundError),
    ):
        mp.setattr(
            "lamindb_setup.core._settings_instance.InstanceSettings.is_on_hub",
            property(lambda _: False),
        )
        lamindb_setup.delete(name, force=True)  # type: ignore[reportPrivateImportUsage]


# === relocatable cached instances ============================================


def local_instance_settings(
    root: Path,
    name: str,
    slug: str,
    storage_uid: str,
    modules: Sequence[str],
) -> InstanceSettings:
    """Build the settings of a local anonymous instance at ``root``.

    lamindb-setup only creates instance settings in ``init`` and ``connect``,
    which would re-run django ``migrate`` or ask LaminHub. A cached instance is
    extracted to a new location, so the plugin reconstructs its settings from
    deterministic values instead.
    """
    import uuid

    from lamindb_setup.core._settings_instance import InstanceSettings
    from lamindb_setup.core._settings_storage import StorageSettings

    # `init` derives the instance id deterministically from the slug (see
    # `lamindb_setup._init_instance.process_connect_response`)
    instance_id = uuid.uuid5(uuid.NAMESPACE_URL, slug)
    ssettings = StorageSettings(
        uid=storage_uid,
        root=root,
        instance_id=instance_id,
    )
    return InstanceSettings(
        id=instance_id,
        owner="anonymous",
        name=name,
        modules=",".join(modules),
        storage=ssettings,
    )


def persist_instance_settings(isettings: InstanceSettings) -> None:
    """Write the settings file of an instance and make it the current instance.

    With the settings file in place, ``lamindb_setup.connect(slug)`` resolves
    the instance locally instead of asking LaminHub. Because it is the current
    instance, ``connect`` then re-points django's default database instead of
    rebuilding django.
    """
    isettings._persist(write_to_disk=True)


def save_instance_settings_file(isettings: InstanceSettings) -> None:
    """Write the settings file of an instance without making it the current one.

    Instances of ``instance_factory`` are only reached by their slug: the test
    process stays connected to the instance of the ``instance`` fixture.
    """
    from lamindb_setup.core._settings_save import save_instance_settings

    save_instance_settings(isettings, isettings._get_settings_file())


def relocate_storage_record(root: Path, storage_uid: str, root_as_str: str) -> None:
    """Point the storage record of an extracted cached instance at its new root.

    The cached database still holds the absolute storage root of the directory
    it was built in (another xdist worker, another checkout, or another
    ``--lamindb-db-dir``). lamindb looks the default storage up by its root, e.g.
    whenever an artifact is saved, so a stale root raises
    ``Storage.DoesNotExist``. The extracted copy is private to this worker, so
    it is safe to rewrite. Uses ``sqlite3`` directly because django is not set
    up for the instance yet.
    """
    import sqlite3

    sqlite_file = root / ".lamindb" / "lamin.db"
    with contextlib.closing(sqlite3.connect(sqlite_file)) as connection, connection:
        connection.execute(
            "UPDATE lamindb_storage SET root = ? WHERE uid = ?",
            (root_as_str, storage_uid),
        )


def rekey_storage(root: Path, cached_uid: str, isettings: InstanceSettings) -> None:
    """Give an instance extracted under a new name its own storage identity.

    Rewrites the storage record's uid, root and managing instance uid, which
    lamindb uses to find the default storage of the instance, and the storage
    marker file, which records the storage uid and the instance it belongs to.
    Uses ``sqlite3`` directly because django is not set up for the instance.
    """
    import sqlite3

    ssettings = isettings.storage
    assert ssettings is not None
    sqlite_file = root / ".lamindb" / "lamin.db"
    with contextlib.closing(sqlite3.connect(sqlite_file)) as connection, connection:
        connection.execute(
            "UPDATE lamindb_storage SET uid = ?, root = ?, instance_uid = ?"
            " WHERE uid = ?",
            (ssettings.uid, ssettings.root_as_str, isettings.uid, cached_uid),
        )
    _rewrite_storage_marker(root, ssettings.uid, isettings._id, isettings.slug)


def _rewrite_storage_marker(
    root: Path,
    storage_uid: str,
    instance_id: UUID,
    slug: str,
) -> None:
    """Point the storage marker file at a new storage uid and instance.

    The first line holds the storage uid, the ``key=value`` lines below record
    the instance that created the storage. Unknown lines are kept as they are.
    """
    from lamindb_setup.core._settings_storage import instance_uid_from_uuid

    marker = root / ".lamindb" / "storage_uid.txt"
    if not marker.is_file():
        return
    values = {
        "instance_slug": slug,
        "instance_id": instance_id.hex,
        "instance_uid": instance_uid_from_uuid(instance_id),
    }
    lines = [storage_uid]
    for line in marker.read_text().splitlines()[1:]:
        key, sep, _ = line.partition("=")
        lines.append(f"{key}={values[key]}" if sep and key in values else line)
    marker.write_text("\n".join(lines))


# === django within one process ===============================================


def prepare_django_for_modules(modules: Sequence[str]) -> bool:
    """Make the django setup of this process fit an instance with ``modules``.

    lamindb is imported once per session: switching to another instance with
    the same modules only re-points django's default database (lamindb-setup's
    ``reconnect_django``) and keeps the model classes, so module-level imports of
    lamindb in test modules stay valid. An instance with other modules needs
    other django apps, so django is rebuilt. Returns ``True`` in that case; the
    caller then has to rebind module-level references after connecting.
    """
    from lamindb_setup.core import django as django_lamin

    if not django_lamin.IS_SETUP:
        return False

    from django.conf import settings as django_settings

    installed_apps = frozenset(django_settings.INSTALLED_APPS)
    if installed_apps == {"lamindb", *modules}:
        return False

    reset_run_context()
    django_lamin.reset_django()  # type: ignore[no-untyped-call]
    release_module_generation(frozenset({"django", *installed_apps}))
    return True


def rebind_module_references() -> None:
    """Point module-level references to lamindb at the rebuilt modules.

    After django was rebuilt, ``import lamindb as ln`` or ``from lamindb import
    ULabel`` at the top of a test module still refer to the discarded modules
    and model classes. lamindb-setup rebinds such module attributes the same
    way after ``ln.connect()`` switched to an instance with other modules.
    """
    from lamindb_setup._connect_instance import reset_django_module_variables

    reset_django_module_variables()  # type: ignore[no-untyped-call]


def close_db_connections(root: Path) -> None:
    """Close django's connections to the database of the instance at ``root``.

    django stays set up for the whole session, so a connection that
    ``ln.DB(slug)`` opened to an instance would outlive the instance. Instances
    of later tests reuse its slug, and with it the connection alias, at another
    path, so such aliases are dropped instead of only being closed.
    """
    from lamindb_setup.core import django as django_lamin

    if not django_lamin.IS_SETUP:
        return

    from django.db import connections

    for alias, db_settings in list(connections.settings.items()):
        if not Path(str(db_settings.get("NAME") or "")).is_relative_to(root):
            continue
        if hasattr(connections._connections, alias):
            connections[alias].close()
            if alias != "default":
                del connections[alias]
        if alias != "default":
            del connections.settings[alias]


def release_module_generation(package_roots: frozenset[str]) -> None:
    """Drop process-global references into the module generation just discarded.

    ``reset_django()`` drops django and the lamindb modules from ``sys.modules``
    so the next instance gets a fresh set of them, but the previous set is only
    reclaimed if nothing outside of it still points at it. Three process-global
    registries do:

    * ``weakref.finalize._registry`` -- ``Signal.connect(weak=True)`` registers a
      finalizer whose callback is bound to the signal instance, so every reset
      generation of ``django.dispatch`` stays reachable together with the ~90
      model classes lamindb builds on top of it.
    * ``typing``'s parametrization caches -- annotations such as
      ``Union[str, DeferredAttribute]`` are memoized per class object, which pins
      one generation per cache entry.
    * ``typing._overload_registry`` -- ``@overload`` declarations are recorded per
      module for the lifetime of the process.

    Without this every module set switch leaks roughly 18 MB.
    """
    for finalizer in list(getattr(weakref.finalize, "_registry", ())):
        peeked = finalizer.peek()
        if peeked is None:
            continue
        callback_module = getattr(peeked[1], "__module__", "") or ""
        if callback_module.partition(".")[0] in package_roots:
            finalizer.detach()

    for clear_cache in getattr(typing, "_cleanups", ()):
        clear_cache()

    overload_registry = getattr(typing, "_overload_registry", None)
    if overload_registry is not None:
        for module_name in list(overload_registry):
            if module_name.partition(".")[0] in package_roots:
                del overload_registry[module_name]


# === lamindb state of the process ============================================


def reset_run_context() -> None:
    """Forget a run that a test started with ``ln.track()`` but did not finish.

    The ``lamindb`` module is shared by the whole session, so its run context
    would otherwise carry a run of a deleted instance into the next test.
    """
    context = getattr(sys.modules.get("lamindb"), "context", None)
    if context is None:
        return
    if getattr(context, "_run", None) is None and (
        getattr(context, "_transform", None) is None
    ):
        return
    with contextlib.suppress(Exception):
        context._stream_tracker.finish()
    # reinitialize in place: `ln.track` and `ln.finish` are bound to this object
    context.__init__()


def reset_default_branch_and_space() -> None:
    """Forget the default branch and space records that lamindb-setup caches.

    They are cached in private attributes of ``lamindb_setup.settings`` and
    would otherwise still be the records of the previous test's instance.
    """
    import lamindb_setup

    settings = lamindb_setup.settings  # type: ignore[reportPrivateImportUsage]
    settings._branch = None
    settings._space = None


# module-level settings objects of lamindb and its modules, as (module, attribute
# path), which the plugin restores after each test, class and module
_SETTINGS_OBJECTS: tuple[tuple[str, str], ...] = (
    ("lamindb", "settings"),
    ("lamindb", "settings.creation"),
    ("lamindb", "settings.annotation"),
    ("bionty", "settings"),
    ("bionty.base", "settings"),
)


class SettingsSnapshot(typing.NamedTuple):
    """The settings of lamindb and its modules at one point in time."""

    verbosity: int | None
    values: dict[tuple[str, str], dict[str, Any]]


def _lamindb_settings_objects() -> dict[tuple[str, str], object]:
    """Return the settings objects of the lamindb modules imported so far."""
    objects: dict[tuple[str, str], object] = {}
    for module_name, path in _SETTINGS_OBJECTS:
        module = sys.modules.get(module_name)
        if module is None:
            continue
        with contextlib.suppress(AttributeError):  # not in every version
            objects[module_name, path] = operator.attrgetter(path)(module)
    return objects


def snapshot_lamindb_settings() -> SettingsSnapshot:
    """Record the settings of lamindb and its modules.

    lamindb and its modules keep their settings, like ``ln.settings`` or
    ``bt.settings``, in the attributes of module-level objects, and the
    verbosity of ``ln.settings`` in the lamin logger. Before lamindb-setup is
    imported, there is nothing to record: the autouse fixtures that call this
    must not import it in sessions that don't use lamindb.
    """
    if "lamindb_setup" not in sys.modules:
        return SettingsSnapshot(verbosity=None, values={})
    return SettingsSnapshot(
        verbosity=getattr(lamin_logger(), "_verbosity", None),
        values={
            key: dict(vars(obj)) for key, obj in _lamindb_settings_objects().items()
        },
    )


def restore_lamindb_settings(snapshot: SettingsSnapshot) -> None:
    """Restore the settings of lamindb and its modules to a snapshot.

    The values are written to the current settings objects, which are new ones
    if django was rebuilt for an instance with other modules since the
    snapshot. A module imported after the snapshot gets the settings of a fresh
    import. Attributes are restored directly, because some setters query the
    database, like the one of ``bt.settings.organism``.
    """
    # restore the logger first: lamindb's `Settings()` reads its verbosity
    if snapshot.verbosity is not None:
        lamin_logger().set_verbosity(snapshot.verbosity)
    for key, obj in _lamindb_settings_objects().items():
        values = snapshot.values.get(key)
        if values is None:
            values = vars(type(obj)())
        state = vars(obj)
        state.clear()
        state.update(values)


@contextlib.contextmanager
def restored_lamindb_settings() -> Generator[None, None, None]:
    """Restore the settings of lamindb and its modules on exit."""
    snapshot = snapshot_lamindb_settings()
    try:
        yield
    finally:
        restore_lamindb_settings(snapshot)
