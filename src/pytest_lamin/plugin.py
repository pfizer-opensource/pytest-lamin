"""pytest_lamin.plugin

This module provides fixtures and hooks for testing with LaminDB.
It sets up a local LaminDB instance for testing purposes, allowing for
isolation and control over the database environment during tests.

"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import warnings
from collections.abc import Generator
from collections.abc import Iterator
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from pytest_lamin._internals import close_db_connections
from pytest_lamin._internals import delete_instance_offline
from pytest_lamin._internals import lamin_logger
from pytest_lamin._internals import local_instance_settings
from pytest_lamin._internals import new_storage_uid
from pytest_lamin._internals import offline_hub_storage_lookup
from pytest_lamin._internals import persist_instance_settings
from pytest_lamin._internals import prepare_django_for_modules
from pytest_lamin._internals import rebind_module_references
from pytest_lamin._internals import rekey_storage
from pytest_lamin._internals import relocate_storage_record
from pytest_lamin._internals import reset_default_branch_and_space
from pytest_lamin._internals import reset_run_context
from pytest_lamin._internals import restore_lamindb_settings
from pytest_lamin._internals import restored_lamindb_settings
from pytest_lamin._internals import save_instance_settings_file
from pytest_lamin._internals import snapshot_lamindb_settings
from pytest_lamin._internals import storage_uid_for_init
from pytest_lamin.types import TestInstanceInfo

if TYPE_CHECKING:
    from pytest_lamin.types import BiontyModuleType
    from pytest_lamin.types import InstanceFactory
    from pytest_lamin.types import LamindbModuleType
    from pytest_lamin.types import PertdbModuleType


__all__ = [
    # instance fixtures
    "instance",
    "instance_class_scope",
    "instance_factory",
    # lamindb module fixtures
    "ln",
    "bt",
    "pt",
    # extras
    "instances_db_path",
    "instances_db_cache_path",
]

# === global constants ========================================================

DEFAULT_TEST_LAMIN_DIR: str = ".pytest_lamin"
DEFAULT_INSTANCE_PREFIX: str = "test-db-local"
_INSTANCE_FACTORY_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# the plugin activates in sessions that request one of these fixtures
_PLUGIN_FIXTURES = frozenset(
    {
        "instance",
        "instance_class_scope",
        "instance_factory",
        "ln",
        "bt",
        "pt",
        "instances_db_path",
        "instances_db_cache_path",
    }
)
_activated = pytest.StashKey[bool]()


# === plugin setup ============================================================


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add options to control the lamindb testing."""

    group = parser.getgroup("lamindb", "lamindb testing support")
    group.addoption(
        "--lamindb-db-dir",
        action="store",
        default=None,
        metavar="PATH",
        help=(
            "Base directory for test databases. Default: "
            f"<rootdir>/{DEFAULT_TEST_LAMIN_DIR}/<worker>/databases"
        ),
    )


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Isolate the lamin settings dir per worker before lamindb is imported.

    lamindb keeps global connection state in a shared home dir (``~/.lamin``)
    and creates instances with deterministic names. Pointing
    ``LAMIN_SETTINGS_DIR`` at a repo-local, per-worker directory keeps tests
    from touching the user's real settings and stops parallel ``pytest-xdist``
    workers from clobbering each other's connection state.

    This is the only part of the plugin that is not lazy: test modules may
    ``import lamindb`` during collection, before the plugin knows whether the
    session uses its fixtures, and lamindb reads the settings dir at import time.
    It only changes ``os.environ``; lamindb-setup creates the directory when it
    is imported.

    ``LAMIN_API_KEY`` is dropped for the same reason: ``lamindb_setup.logout()``
    only deletes ``current_user.env``, so the next access to ``settings.user``
    would silently log back in via the API key and undo the anonymous setup.
    It is discarded rather than restored -- ``os.environ`` is process-local, and
    keeping a copy of the credential alive for the whole session to restore it
    is not worth it.
    """
    settings_dir = _test_lamin_root(config) / _worker_id(config) / "settings"
    os.environ["LAMIN_SETTINGS_DIR"] = str(settings_dir)
    os.environ.pop("LAMIN_API_KEY", None)


def pytest_collection_finish(session: pytest.Session) -> None:
    """Activate the plugin if a collected test uses one of its fixtures."""
    if session.config.option.collectonly:
        return
    for item in session.items:
        if _PLUGIN_FIXTURES.intersection(getattr(item, "fixturenames", ())):
            _activate(session.config)
            return


def _activate(config: pytest.Config) -> None:
    """Run the tests of this session as the anonymous user.

    Called once, when the first test that uses the plugin's fixtures is
    collected, or when one of them is requested dynamically. Sessions that don't
    use the plugin never import lamindb-setup or print anything.

    The settings dir is isolated, so this never logs the user out of their own
    lamin settings, and there is nothing to restore after the session.
    """
    if config.stash.get(_activated, False):
        return
    config.stash[_activated] = True

    import lamindb_setup

    logger = lamin_logger()

    logger.important("lamindb pytest plugin is active")

    settings = lamindb_setup.settings  # type: ignore[reportPrivateImportUsage]

    with logger.mute():
        lamindb_setup.logout()  # type: ignore[no-untyped-call]
        assert settings.user.handle == "anonymous"

    logger.important("lamindb pytest plugin switched to anonymous user")


# === auto-used fixtures ======================================================


@pytest.fixture(scope="function", autouse=True)
def _lamindb_fix_stale_branch_space_function_scope(
    request: pytest.FixtureRequest,
) -> Iterator[None]:
    """fixes a bug with stale default branch and space objects in tests."""
    test_uses_lamindb_instance = "instance" in request.fixturenames
    if not test_uses_lamindb_instance:
        yield  # noop
    else:
        # wait for other fixtures to be set up
        for fixture_name in request.fixturenames:
            if fixture_name in {"bt", "pt", "ln", "instance"}:
                request.getfixturevalue(fixture_name)

        reset_default_branch_and_space()
        yield


@pytest.fixture(scope="class", autouse=True)
def _lamindb_fix_stale_branch_space_class_scope(
    request: pytest.FixtureRequest,
) -> Iterator[None]:
    """fixes a bug with stale default branch and space objects in tests."""
    test_uses_lamindb_instance = "instance_class_scope" in request.fixturenames
    if not test_uses_lamindb_instance:
        yield  # noop
    else:
        # wait for the class-scoped instance fixture to be set up
        # (only request class-scoped fixtures to avoid ScopeMismatch)
        request.getfixturevalue("instance_class_scope")

        reset_default_branch_and_space()
        yield


@pytest.fixture(scope="function", autouse=True)
def _lamindb_restore_settings_function_scope() -> Iterator[None]:
    """Undo the changes a test makes to the settings of lamindb and its modules."""
    with restored_lamindb_settings():
        yield


@pytest.fixture(scope="class", autouse=True)
def _lamindb_restore_settings_class_scope() -> Iterator[None]:
    """Undo the changes class-scoped fixtures make to the settings."""
    with restored_lamindb_settings():
        yield


@pytest.fixture(scope="module", autouse=True)
def _lamindb_restore_settings_module_scope() -> Iterator[None]:
    """Undo the changes module-scoped fixtures make to the settings."""
    with restored_lamindb_settings():
        yield


# === fixtures ================================================================


@pytest.fixture(scope="session")
def instances_db_path(request: pytest.FixtureRequest) -> Iterator[Path]:
    """per-worker directory for test databases.

    Each ``pytest-xdist`` worker gets its own subdirectory so that the
    deterministically named instances built by different workers do not collide.
    """
    _activate(request.config)
    override = request.config.getoption("--lamindb-db-dir") or os.environ.get(
        "PYTEST_LAMIN_DATABASES_DIR_PATH"
    )
    worker = _worker_id(request.config)
    if override:
        db_path = Path(override).resolve() / worker
    else:
        db_path = _test_lamin_root(request.config) / worker / "databases"
    db_path.mkdir(parents=True, exist_ok=True)
    yield db_path


@pytest.fixture(scope="session")
def instances_db_cache_path(request: pytest.FixtureRequest) -> Iterator[Path]:
    """shared cache directory for instance tarballs.

    The cache is shared across ``pytest-xdist`` workers so a given instance is
    only built once in total; warm cache hits are read-only and require no lock.
    """
    _activate(request.config)
    override = request.config.getoption("--lamindb-db-dir") or os.environ.get(
        "PYTEST_LAMIN_DATABASES_DIR_PATH"
    )
    if override:
        cache_path = Path(override).resolve() / ".cache"
    else:
        cache_path = _test_lamin_root(request.config) / "cache"
    cache_path.mkdir(parents=True, exist_ok=True)
    yield cache_path


def _lamindb_instance_fixture_common(
    request: pytest.FixtureRequest,
    test_db_path: Path,
    test_db_cache_path: Path,
) -> Iterator[TestInstanceInfo]:
    """Common fixture helper used in the instance fixtures."""
    modules = list(filter(None, getattr(request, "param", "").split(",")))

    instance = _create_local_instance(
        base_dir=test_db_path,
        cache_dir=test_db_cache_path,
        modules=modules,
    )
    try:
        yield instance
    finally:
        reset_run_context()
        _delete_local_instance(instance)


@pytest.fixture(scope="function")
def instance(
    request: pytest.FixtureRequest,
    instances_db_path: Path,
    instances_db_cache_path: Path,
) -> Iterator[TestInstanceInfo]:
    yield from _lamindb_instance_fixture_common(
        request, instances_db_path, instances_db_cache_path
    )


@pytest.fixture(scope="class")
def instance_class_scope(
    request: pytest.FixtureRequest,
    instances_db_path: Path,
    instances_db_cache_path: Path,
) -> Iterator[TestInstanceInfo]:
    yield from _lamindb_instance_fixture_common(
        request, instances_db_path, instances_db_cache_path
    )


@pytest.fixture(scope="function")
def instance_factory(
    instances_db_path: Path,
    instances_db_cache_path: Path,
) -> Iterator[InstanceFactory]:
    """Create additional, independently named local instances for this test.

    Call the returned factory as ``instance_factory(name, modules=())``. It
    returns a `TestInstanceInfo` for a fresh local SQLite instance named
    ``test-db-local-<name>--lamindb@...``, with its own path, slug and storage.
    ``modules`` is a sequence of module names or a comma-separated string, like
    the parameter of the ``instance`` fixture.

    The test process is not connected to the new instance, and the ``instance``
    the ``ln`` fixture connects to stays the current one. The instance's
    settings file is written to the isolated lamin settings directory, so it can
    be reached by its slug, via ``ln.DB(slug)`` in the test process or
    ``ln.connect(slug)`` in a subprocess that inherits the environment. All
    instances are deleted after the test.
    """
    created: set[str] = set()
    with contextlib.ExitStack() as cleanup:

        def make(name: str, modules: str | Sequence[str] = ()) -> TestInstanceInfo:
            if not isinstance(name, str) or not _INSTANCE_FACTORY_NAME.fullmatch(name):
                raise ValueError(
                    f"invalid instance name {name!r}: use lowercase letters and"
                    " digits, separated by single hyphens"
                )
            if name in created:
                raise ValueError(
                    f"an instance named {name!r} was already created in this test"
                )
            if isinstance(modules, str):
                modules = modules.split(",")
            info = _create_extra_instance(
                base_dir=instances_db_path,
                cache_dir=instances_db_cache_path,
                name=name,
                modules=[m for m in modules if m],
            )
            created.add(name)
            cleanup.callback(_delete_local_instance, info)
            return info

        yield make


@pytest.fixture(scope="function")
def ln(request: pytest.FixtureRequest) -> Iterator[LamindbModuleType]:
    """fixture equivalent to `import lamindb as ln`

    Returns the ``lamindb`` module shared by the whole test session, connected
    to the test's instance. It is the same module object that a module-level
    ``import lamindb`` in a test module refers to.
    """
    if "instance" in request.fixturenames:
        request.getfixturevalue("instance")
    elif "instance_class_scope" in request.fixturenames:
        request.getfixturevalue("instance_class_scope")
    else:
        raise RuntimeError(
            f"{request.node.name} requires explicit use of"
            " `instance` or `instance_class_scope` fixture."
        )

    _ln = pytest.importorskip("lamindb")
    try:
        yield _ln
    finally:
        reset_run_context()


@pytest.fixture(scope="function")
def bt(ln: LamindbModuleType) -> BiontyModuleType:
    """fixture equivalent to `import bionty as bt`"""
    return pytest.importorskip("bionty")


@pytest.fixture(scope="function")
def pt(ln: LamindbModuleType) -> PertdbModuleType:
    """fixture equivalent to `import pertdb as pt`"""
    return pytest.importorskip("pertdb")


# === helper functions ========================================================


def _worker_id(config: pytest.Config) -> str:
    """Return the current worker id (``gw0``, ``gw1``, ...) or ``"master"``."""
    workerinput = getattr(config, "workerinput", None)
    if workerinput is not None:
        return str(workerinput["workerid"])
    return os.environ.get("PYTEST_XDIST_WORKER", "master")


def _test_lamin_root(config: pytest.Config) -> Path:
    """Return the repo-local root directory used for lamin test artifacts."""
    override = os.environ.get("PYTEST_LAMIN_DIR")
    if override:
        base = Path(override)
    else:
        base = Path(config.rootpath) / DEFAULT_TEST_LAMIN_DIR
    return base.resolve()


@contextlib.contextmanager
def _cache_build_lock(cache_file: Path) -> Generator[None, None, None]:
    """Serialize concurrent builds of the same cached instance across workers.

    Uses an advisory file lock keyed on the (per module-set) cache file, so
    workers building different instances still run in parallel. POSIX only; if
    ``fcntl`` is unavailable the lock is a no-op.
    """
    try:
        import fcntl
    except ImportError:  # pragma: no cover - non-POSIX platforms
        yield
        return
    lock_path = cache_file.with_name(f"{cache_file.name}.lock")
    with open(lock_path, "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _extract_cached_instance(cache_file: Path, instance_path: Path) -> str:
    """Extract a cached instance tarball and return its storage uid."""
    with tarfile.open(cache_file, "r") as tar:
        tar.extractall(
            path=instance_path.parent,
            filter=tarfile.data_filter,
        )
    (uid,) = [x.name for x in instance_path.glob("*")]
    return uid


def _init_instance(
    instance_path_with_uid: Path,
    instance_name: str,
    modules: Sequence[str],
    uid: str,
) -> None:
    """Initialize a fresh local instance with a predefined storage uid."""
    import lamindb_setup

    with warnings.catch_warnings():
        warnings.filterwarnings(
            action="ignore",
            category=DeprecationWarning,
            module="anndata._settings",
        )

        with (
            storage_uid_for_init(uid),
            offline_hub_storage_lookup(),
            _scratch_working_directory(instance_path_with_uid.parent.parent),
        ):
            lamindb_setup.init(  # type: ignore[reportPrivateImportUsage]
                storage=instance_path_with_uid,
                name=instance_name,
                modules=",".join(modules),
            )
        assert len(list(instance_path_with_uid.parent.glob("*"))) == 1


@contextlib.contextmanager
def _scratch_working_directory(parent: Path) -> Generator[None, None, None]:
    """Change into a temporary directory under ``parent`` for the duration.

    Since lamindb-setup 1.27, `lamindb_setup.init` turns the working directory
    into a development directory of the new instance by writing a
    ``.lamin/current_instance`` marker into it, which takes precedence over the
    current instance settings file. Run from the user's project, it would leave
    a stale marker behind or overwrite the user's own one, and it raises if the
    working directory is ``$HOME``, as in a ``pytester`` run.
    """
    parent.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory(prefix=".init-", dir=parent) as tmp,
        pytest.MonkeyPatch.context() as mp,
    ):
        mp.chdir(tmp)
        yield


def _write_cache_atomic(
    cache_file: Path,
    instance_path: Path,
    instance_name: str,
) -> None:
    """Write the instance tarball atomically so readers never see a partial file."""
    tmp = cache_file.with_name(f"{cache_file.name}.{os.getpid()}.tmp")
    with tarfile.open(tmp, "w") as tar:
        tar.add(instance_path, arcname=instance_name)
    os.replace(tmp, cache_file)


def _lamindb_version() -> str | None:
    """Return the installed version of lamindb-core or lamindb, if any.

    The plugin only depends on lamindb-setup, so a project can install it
    without lamindb.
    """
    for distribution in ("lamindb-core", "lamindb"):
        try:
            return version(distribution)
        except PackageNotFoundError:
            continue
    return None


def _instance_name(prefix: str, modules: Sequence[str]) -> str:
    """Return the instance name for a prefix and the installed module versions."""
    lamindb_version = _lamindb_version()
    if lamindb_version is None:
        raise RuntimeError(
            "pytest-lamin requires lamindb-core or lamindb to create test instances"
        )
    versions = [f"lamindb@{lamindb_version}"]
    for module in sorted(modules):
        versions.append(f"{module}@{version(module)}")
    return f"{prefix}--{'--'.join(versions)}"


def _cache_file(cache_dir: Path, instance_name: str) -> Path:
    """Return the path of the cached tarball of an instance."""
    return cache_dir.joinpath(f"{instance_name}--lndb.cached.tar")


def _create_local_instance(
    base_dir: Path,
    cache_dir: Path | None,
    prefix: str = DEFAULT_INSTANCE_PREFIX,
    modules: Sequence[str] = (),
) -> TestInstanceInfo:
    """Create a local LaminDB instance for testing."""
    mods = sorted(modules)
    instance_name = _instance_name(prefix, mods)
    instance_path = base_dir.joinpath(instance_name)
    slug = f"anonymous/{instance_name}"

    if cache_dir is None:
        # caching disabled (e.g. direct use in tests): build in this process
        uid = new_storage_uid()
        _init_instance(instance_path.joinpath(uid), instance_name, mods, uid)
    else:
        # A cache miss is built in a subprocess, once across all workers: an
        # in-process `lamindb_setup.init` would rebuild django and discard the
        # lamindb modules that test modules may have imported. A warm cache is
        # read-only and safe for concurrent workers. The extracted SQLite file is
        # already fully migrated, so we connect to it instead of calling
        # `lamindb_setup.init`; `init` would re-seed the database and re-run
        # django `migrate`, the dominant setup cost.
        cache_file = _ensure_cached_instance(base_dir, cache_dir, mods, prefix)
        uid = _extract_cached_instance(cache_file, instance_path)
        _connect_cached_instance(
            root=instance_path.joinpath(uid),
            name=instance_name,
            slug=slug,
            storage_uid=uid,
            modules=mods,
        )

    return TestInstanceInfo(
        path=instance_path.joinpath(uid),
        name=instance_name,
        slug=slug,
    )


def _connect_cached_instance(
    root: Path,
    name: str,
    slug: str,
    storage_uid: str,
    modules: Sequence[str],
) -> None:
    """Connect to a cached local instance without re-running django migrate.

    Reconstructs the instance settings from the deterministic, relocatable
    values (the instance slug determines the instance id, the storage uid equals
    the extracted directory name) so the settings file is regenerated for the
    current location. The only absolute path inside the cached database, the
    storage record's root, is rewritten to the same location. Connecting then
    loads the already-migrated SQLite file via django without a `migrate` call.
    """
    import lamindb_setup

    isettings = local_instance_settings(root, name, slug, storage_uid, modules)
    relocate_storage_record(root, storage_uid, isettings.storage.root_as_str)
    settings = snapshot_lamindb_settings()
    rebuilt = prepare_django_for_modules(modules)
    persist_instance_settings(isettings)
    lamindb_setup.connect(slug)  # type: ignore[reportPrivateImportUsage]
    if rebuilt:
        rebind_module_references()
        # the rebuilt modules start with fresh settings: keep the current ones
        restore_lamindb_settings(settings)


def _delete_local_instance(instance: TestInstanceInfo) -> None:
    """Delete a local test instance, its directory and its settings file."""
    close_db_connections(instance.path)
    if instance.path.parent.is_dir():
        shutil.rmtree(instance.path.parent)
    delete_instance_offline(instance.name)
    with contextlib.suppress(FileNotFoundError, OSError):
        os.rmdir(instance.path.parent)


def _create_extra_instance(
    base_dir: Path,
    cache_dir: Path,
    name: str,
    modules: Sequence[str],
) -> TestInstanceInfo:
    """Create a separately named instance from the cache without connecting to it.

    Extracts the cached instance of the module set under the new name and gives
    it its own storage uid, so it does not share any identifier with the
    ``instance`` fixture's instance or another extra instance. Only the
    instance's own settings file is written: neither the current instance
    settings file nor the in-process lamindb settings are changed.
    """
    mods = sorted(modules)
    cache_file = _ensure_cached_instance(base_dir, cache_dir, mods)

    instance_name = _instance_name(f"{DEFAULT_INSTANCE_PREFIX}-{name}", mods)
    instance_path = base_dir.joinpath(instance_name)
    slug = f"anonymous/{instance_name}"
    storage_uid = new_storage_uid()
    root = instance_path.joinpath(storage_uid)

    if instance_path.exists():  # left behind by an aborted test run
        shutil.rmtree(instance_path)
    try:
        cached_uid = _extract_cached_instance_to(cache_file, root)
        isettings = local_instance_settings(
            root, instance_name, slug, storage_uid, mods
        )
        rekey_storage(root, cached_uid, isettings)
        save_instance_settings_file(isettings)
    except BaseException:
        shutil.rmtree(instance_path, ignore_errors=True)
        raise

    return TestInstanceInfo(path=root, name=instance_name, slug=slug)


def _ensure_cached_instance(
    base_dir: Path,
    cache_dir: Path,
    modules: Sequence[str],
    prefix: str = DEFAULT_INSTANCE_PREFIX,
) -> Path:
    """Return the cached tarball of the module set, building it if necessary.

    A cache miss is built in a subprocess: ``lamindb_setup.init`` connects to the
    new instance and rebuilds django, which would discard the lamindb modules
    that the test process already imported.
    """
    instance_name = _instance_name(prefix, modules)
    cache_file = _cache_file(cache_dir, instance_name)
    if cache_file.is_file():
        return cache_file
    with _cache_build_lock(cache_file):
        if not cache_file.is_file():
            _build_cached_instance_in_subprocess(cache_file, base_dir, modules, prefix)
    return cache_file


def _build_cached_instance_in_subprocess(
    cache_file: Path,
    base_dir: Path,
    modules: Sequence[str],
    prefix: str = DEFAULT_INSTANCE_PREFIX,
) -> None:
    """Build the cached tarball of a module set in a separate python process.

    The subprocess gets throwaway lamin settings and database directories, so
    that it does not change the current instance of this worker.
    """
    code = (
        "import sys\n"
        "from pytest_lamin.plugin import _build_cached_instance\n"
        "_build_cached_instance(*sys.argv[1:])\n"
    )
    with tempfile.TemporaryDirectory(prefix=".build-", dir=base_dir) as tmp:
        settings_dir = Path(tmp, "settings")
        settings_dir.mkdir()
        env = {**os.environ, "LAMIN_SETTINGS_DIR": str(settings_dir)}
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                code,
                str(cache_file),
                str(Path(tmp, "databases")),
                ",".join(modules),
                prefix,
            ],
            cwd=tmp,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    if result.returncode != 0:
        raise RuntimeError(
            f"building the cached instance {cache_file.name} failed:\n"
            f"{result.stdout}{result.stderr}"
        )


def _build_cached_instance(
    cache_file: str,
    base_dir: str,
    modules: str,
    prefix: str = DEFAULT_INSTANCE_PREFIX,
) -> None:
    """Initialize an instance and write its cached tarball (run in a subprocess)."""
    mods = sorted(filter(None, modules.split(",")))
    instance_name = _instance_name(prefix, mods)
    instance_path = Path(base_dir).joinpath(instance_name)
    uid = new_storage_uid()
    _init_instance(instance_path.joinpath(uid), instance_name, mods, uid)
    _write_cache_atomic(Path(cache_file), instance_path, instance_name)


def _extract_cached_instance_to(cache_file: Path, root: Path) -> str:
    """Extract a cached instance's storage root to ``root``, return its old uid.

    The tarball contains ``<cached name>/<storage uid>/``, which is moved to
    ``root`` so the instance can be extracted under another name and storage uid.
    """
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".extract-", dir=root.parent) as tmp:
        with tarfile.open(cache_file, "r") as tar:
            tar.extractall(path=tmp, filter=tarfile.data_filter)
        (cached_root,) = Path(tmp).glob("*/*")
        cached_root.rename(root)
    return cached_root.name
