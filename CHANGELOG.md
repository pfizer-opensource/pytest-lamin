# pytest-lamin changelog
All notable changes to this project will be documented here :blue_heart:.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).


## [Unreleased]

...

## [0.11.0]

### Added

- Added Python 3.15 to the test matrix.

### Fixed

- pytest no longer fails with an `INTERNALERROR` when the plugin is installed
  without `lamindb-core` or `lamindb`. Requesting an instance fixture without
  them fails the test with a clear error instead.

### Removed

- Dropped support for Python 3.10, which reached its end of life, and for Python
  3.11 releases before 3.11.4, which lack the `tarfile` extraction filters that
  the plugin uses to unpack cached instances.

### Changed

- The plugin requires pytest 8.0 or newer and lamindb-setup 1.23.0 or newer,
  the oldest versions that CI tests against.
- The plugin only activates in test sessions that use its fixtures. Other
  sessions no longer import lamindb-setup, log out, print messages or create the
  `.pytest_lamin` directory. Disable the plugin completely with
  `-p no:pytest_lamin.plugin`.
- Renamed the project and Python package from `pytest-lamindb` and
  `pytest_lamindb` to `pytest-lamin` and `pytest_lamin`.
- Migrated the documentation from MkDocs and Material for MkDocs to Sphinx,
  MyST, and Furo. The documentation now includes the README instead of separate
  tutorial and fixtures pages, which were outdated.


## [0.10.0]

### Fixed

- The plugin restores the settings of lamindb and its modules, like
  `ln.settings`, `ln.settings.creation` and `bt.settings`, after every test, and
  after every class and module for the changes of class- and module-scoped
  fixtures. Since 0.10.0a1, a change made in one test was visible in the
  following ones. A change made at import time or in a fixture is now also kept
  when django is rebuilt for an instance with other modules, which used to
  reset the settings to their defaults


## [0.10.0a1]

### Changed

- lamindb is imported once per test session instead of once per test. Instances
  with the same modules share the django models, and switching to the next
  instance only points django at its database, so a test module can now
  `import lamindb as ln` at the top and use it with the function-scoped
  `instance` fixture. Setting up an instance with other modules rebuilds the
  django models and rebinds module-level names such as `ln` or `ULabel`. The
  `ln` fixture returns the same module, and tests that use the same modules no
  longer rebuild django, which makes them several times faster
- Changes that a test makes to lamindb's global state, like `ln.settings`, are
  no longer discarded after the test. A run started with `ln.track()` and not
  finished is still reset
- A cache miss of the `instance` fixtures is built in a subprocess, like the
  ones of `instance_factory`, so that building it does not rebuild django in
  the test process


## [0.9.1]

### Changed

- The plugin no longer depends on `lamin-utils`, which is
  [archived](https://github.com/laminlabs/lamin-utils) and was integrated into
  lamindb-setup 1.26 (lamindb-core 2.11). It now logs via `lamindb_setup.logger`,
  and falls back to the logger of `lamin-utils` with older lamindb-setup
  releases, which still install it themselves

### Fixed

- With lamindb-core 2.11 or newer, the log messages that the plugin mutes, like
  `→ logged out` at the start of a test session, are muted again. lamindb-setup
  1.26 replaced the `lamin-utils` logger with its own, so muting the
  `lamin-utils` logger had no effect anymore


## [0.9.0]

### Added

- An `instance_factory` fixture that creates additional local instances in a
  test, for testing code that works across instances, like syncing or
  transferring records between a source and a target instance. Each call
  `instance_factory(name, modules=())` returns a separately named instance with
  its own path, slug and storage, built from the instance cache. The test
  process is not connected to it, so `ln` stays connected to `instance`. It is
  reached by its slug, via `ln.DB(slug)` in the test or `ln.connect(slug)` in a
  subprocess, and deleted after the test
- An `InstanceFactory` type in `pytest_lamin.types` to annotate the
  `instance_factory` fixture, and `DB` in the typing stub of the `ln` fixture,
  so `ln.DB(slug)` type checks

### Fixed

- With lamindb-setup 1.27 or newer, building an instance for the cache no
  longer writes a `.lamin/current_instance` marker into the working directory.
  `lamindb_setup.init` now makes the working directory a development directory
  of the new instance, which left a stale marker in your project, could replace
  a marker of your own, and raised a `ValueError` when the working directory was
  `$HOME`. The plugin now runs `init` from a temporary directory
- The `typing` check passes with `ty` >= 0.0.90, which reports annotating the
  return type of a `@contextmanager` function as `Iterator` as deprecated


## [0.8.0]

### Added

- Dependabot opens a PR that bumps `uv.lock` whenever a new `lamindb-core`,
  `lamindb-setup`, `lamin-utils`, `bionty` or `pertdb` release is available, so
  the test suite runs against it before the update is merged
- A `tests (3.14, lamindb-core latest)` CI job that runs the test suite against
  the newest lamindb-core and lamindb module releases instead of the versions
  pinned in `uv.lock`, and a matching `just update-lamindb` recipe
- Document the oldest supported versions: `lamindb-core` 2.3.0 (or `lamindb`
  2.3.0), `bionty` 2.3.0 and `pertdb` 2.2.0. A `tests (3.10, lamindb-core oldest)`
  CI job tests against them, and `just downgrade-lamindb` installs them locally

### Fixed

- Saving an artifact or tracking a run no longer raises `Storage.DoesNotExist`
  on an instance extracted from the cache in a different directory than the one
  it was built in. This affected every `pytest-xdist` worker except the one that
  built the cache, a CI cache restored into another checkout path, and a shared
  `--lamindb-db-dir`. The cached database kept the building directory's storage
  root, and it is now rewritten to the extracted location before connecting
- The CI test matrix now runs on the Python version of each job. Previously uv
  picked up `.python-version`, so every job ran on Python 3.12
- The typing stubs for the `ln`, `bt` and `pt` fixture types now declare their
  members as protocol attributes instead of re-exporting them via imports in the
  class body, which `ty` >= 0.0.82 reports as `ambiguous-protocol-member`. The
  lamindb, bionty and pertdb imports are guarded by `TYPE_CHECKING`. As a side
  effect, `pt.BiologicType` and `pt.GeneticPerturbationSystem` are now typed as
  `object`, since they are `Literal` aliases and not classes

### Changed

- Rewrote the README. The examples that failed on lamindb 2.x (bionty genes
  need an organism, `Transform` has no `name` and `ln.add` no longer exists) and
  the CI cache snippet, which cached the no longer used `.databases` directory,
  are fixed. The README now also documents the supported lamindb versions, all
  fixtures, type checking, parallel tests, the `.pytest_lamin` directory and
  its configuration, and the `just` commands


## [0.7.0]

### Added

- Track `uv.lock` in version control so dependency versions are reproducible
  across development and CI

### Fixed

- The `instance`/`ln` fixtures no longer leak roughly 18 MB per test. Every
  teardown discards the django/lamindb modules so the next test rebuilds them,
  but three process-global registries kept every previous generation of model
  classes reachable: `weakref.finalize._registry` (populated by django's
  `Signal.connect(weak=True)`), `typing`'s generic-alias caches and
  `typing._overload_registry`. The teardown now releases all three, which keeps
  the number of live model-class generations flat instead of growing with the
  test count

### Changed

- Pin the versions of the CI tooling installed via `pip` (`rust-just`, `uv`,
  `pre-commit`, `pip`, `build`) in the GitHub Actions workflows


## [0.6.2]

### Fixed

- Drop `LAMIN_API_KEY` from the environment in `pytest_configure`, so a
  developer's or CI runner's API key can no longer silently log the test session
  back in and undo the anonymous instance setup

### Removed

- Removed the unnecessary `os.environ` restore logic for the dropped API key


## [0.6.1]

### Fixed

- Fixed a `ValueError: ... "Storage.space" must be a "Space" instance` raised
  during instance setup with `lamindb-core >= 2.8.0` when the loaded module set
  changed between tests. The cached default `Branch`/`Space` in `lamindb_setup`
  are now cleared immediately after `reset_django()` in the `ln` fixture
  teardown, so a stale `Space` is no longer injected into the next instance's
  `register_storage_in_instance()`


## [0.6.0]

### Added

- Per-worker isolation for parallel test runs. `LAMIN_SETTINGS_DIR` is now set to
  a repo-local `.pytest_lamin/<worker>/settings` directory before `lamindb` is
  imported, isolating tests from the user's `~/.lamin` and isolating
  `pytest-xdist` workers from each other. Test databases live in a per-worker
  `databases/` subdir while the instance-tarball cache is shared (built once
  across workers). Class-scoped instances require `--dist loadscope` under xdist


## [0.5.0]

### Changed

- Reuse the cached SQLite database on a cache hit instead of re-running the
  migrations
- Skip the hub storage lookup for local anonymous instances


## [0.4.0]

### Added

- Added support for testing against `lamindb-core` alone

### Fixed

- Prevented pytest from collecting `TestInstanceInfo` as a test class


## [0.3.1]

### Fixed

- Fixed typing issues in the plugin and package types

### Changed

- Removed obsolete connect-disabling logic
- Added Python 3.14 to the test matrix

### Added

- Added `.models` to typing stubs


## [0.3.0]

### Fixed

- Fixed warning regarding `auto_connect` on `lamindb>=1.11.0`
- Fixed error with class-scoped instances
- Fixed minor typing warnings

### Added

- Added agent skills for working with the plugin


## [0.2.0]

### Added

- Added support for `lamindb` 2.0


## [0.1.7]

### Fixed

- Update to support `lamindb>=1.11.0`


## [0.1.6]

### Fixed

- Enable IDEs to auto-complete on the fixtures

### Changed

- Cleaned up module code


## [0.1.5]

### Added

- Better user facing error when no instance fixture is used
- Added documentation


## [0.1.4]

### Fixed

- Fixed sporadically stale `branch` and `space` objects


## [0.1.3]

### Fixed

- Fixed error in `monkeypatch` fixture usage


## [0.1.2]

### Fixed

- Suppress outgoing server call in `lamindb_setup.delete`


## [0.1.1]

### Fixed

- Better option handling and fixture improvements


## [0.1.0]

### Added

- Initial release of `pytest-lamin`


[Unreleased]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.11.0...HEAD
[0.11.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.10.0...0.11.0
[0.10.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.10.0a1...0.10.0
[0.10.0a1]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.9.1...0.10.0a1
[0.9.1]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.9.0...0.9.1
[0.9.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.8.0...0.9.0
[0.8.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.7.0...0.8.0
[0.7.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.6.2...0.7.0
[0.6.2]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.6.1...0.6.2
[0.6.1]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.6.0...0.6.1
[0.6.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.5.0...0.6.0
[0.5.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.4.0...0.5.0
[0.4.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.3.1...0.4.0
[0.3.1]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.3.0...0.3.1
[0.3.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.2.0...0.3.0
[0.2.0]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.1.7...0.2.0
[0.1.7]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.1.6...0.1.7
[0.1.6]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.1.5...0.1.6
[0.1.5]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.1.4...0.1.5
[0.1.4]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.1.3...0.1.4
[0.1.3]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.1.2...0.1.3
[0.1.2]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.1.1...0.1.2
[0.1.1]: https://github.com/pfizer-opensource/pytest-lamin/compare/0.1.0...0.1.1
[0.1.0]: https://github.com/pfizer-opensource/pytest-lamin/tree/0.1.0
