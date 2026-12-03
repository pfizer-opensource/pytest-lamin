# pytest-lamin

<img src="https://raw.githubusercontent.com/pfizer-opensource/pytest-lamin/main/docs/assets/pytest-lamin-logo.png" alt="pytest-lamin logo" width="200" height="200">

[![Tests](https://github.com/pfizer-opensource/pytest-lamin/actions/workflows/tests.yml/badge.svg)](https://github.com/pfizer-opensource/pytest-lamin/actions/workflows/tests.yml)
[![Docs](https://img.shields.io/badge/docs-online-green)](https://pfizer-opensource.github.io/pytest-lamin/)

<!-- the documentation includes the README from here on -->
<!-- docs-start -->

**pytest-lamin** is a pytest plugin for [lamindb](https://docs.lamin.ai). It gives every test its own fresh, local
lamindb instance and provides connected `lamindb`, `bionty` and `pertdb` modules as fixtures.

Setting up lamindb for reproducible tests is surprisingly tricky. lamindb connects to only one instance per Python
session and keeps its connection state in `~/.lamin`. The django models it exposes are rebuilt when you connect to an
instance with other modules, which leaves a top-level `import lamindb` in a test module pointing at stale models. The
plugin handles all of this for you:

- **A fresh instance per test**: each test gets a clean local SQLite instance, which is deleted after the test. Each
  combination of lamindb and module versions is built only once and then restored from a cache, so this stays fast.
- **Connected modules**: the `ln`, `bt` and `pt` fixtures work like `import lamindb as ln`, `import bionty as bt` and
  `import pertdb as pt`, already connected to the test instance. A plain `import lamindb as ln` at the top of a test
  module works too.
- **No side effects on your setup**: tests run as the anonymous user, with lamin settings kept in a repo-local
  `.pytest_lamin/` directory, so your `~/.lamin` settings and login are never touched.
- **Parallel tests**: works with [pytest-xdist](https://pytest-xdist.readthedocs.io), and each worker is isolated.

## Requirements

- Python 3.11.4 or newer, on Linux or macOS
- pytest 8.0 or newer
- `lamindb-core` 2.3.0 or newer. `lamindb` 2.3.0 or newer also works, because it installs `lamindb-core`.
- Optionally, `bionty` 2.3.0 or newer and `pertdb` 2.2.0 or newer.

The plugin doesn't install lamindb or its modules, so you test against the versions your project already depends on.

## Installation

Install the plugin as a development dependency:

```shell
uv add --dev pytest-lamin
```

## Usage

pytest discovers the plugin automatically. It activates in test sessions that use its fixtures, and you'll see this
after the tests are collected:

```console
$ uv run -m pytest
============================== test session starts ==============================
...
collected 3 items
→ lamindb pytest plugin is active
→ lamindb pytest plugin switched to anonymous user
...
```

Test sessions that don't use the fixtures don't import lamindb and don't create any files. To keep a module-level
`import lamindb` during collection away from your own lamin settings, the plugin always points `LAMIN_SETTINGS_DIR`
at the `.pytest_lamin` directory and removes `LAMIN_API_KEY` from the environment of the test process, though. To
disable the plugin completely, for example to run integration tests against a real lamindb instance, pass
`-p no:pytest_lamin.plugin` to pytest.

### Quick start

```python
def test_create_ulabel(instance, ln):
    """Every test starts with an empty database."""
    assert ln.ULabel.objects.count() == 0

    ln.ULabel(name="My Label").save()

    assert ln.ULabel.objects.count() == 1
```

The `instance` fixture creates a local lamindb instance for this test. The `ln` fixture gives you the `lamindb` module,
connected to it.

### Fixtures

| Fixture                   | Scope    | Description                                                               |
|---------------------------|----------|---------------------------------------------------------------------------|
| `instance`                | function | A fresh local SQLite lamindb instance, deleted after the test             |
| `instance_class_scope`    | class    | Same as `instance`, but shared by all tests in a class                    |
| `instance_factory`        | function | Creates additional, separately named instances, deleted after the test    |
| `ln`                      | function | Connected `lamindb` module, like `import lamindb as ln`                   |
| `bt`                      | function | Connected `bionty` module, like `import bionty as bt`                     |
| `pt`                      | function | Connected `pertdb` module, like `import pertdb as pt`                     |
| `instances_db_path`       | session  | Directory the test databases are created in (one per xdist worker)        |
| `instances_db_cache_path` | session  | Directory of the instance cache (shared by all xdist workers)             |

`ln`, `bt` and `pt` require an instance, so always request `instance` or `instance_class_scope` in the same test.

### Loading lamindb modules

By default, an instance only has the core lamindb registries. To load modules like `bionty` or `pertdb`, parametrize
the instance fixture indirectly. To load several modules, use a comma-separated string:

```python
import pytest


@pytest.mark.parametrize("instance", ["bionty"], indirect=True)
def test_with_bionty(instance, bt):
    organism = bt.Organism(name="Nyan Cat").save()
    bt.Gene(symbol="BRCA1", organism=organism).save()
    assert bt.Gene.filter().count() == 1


@pytest.mark.parametrize("instance", ["bionty,pertdb"], indirect=True)
def test_with_pertdb(instance, pt):
    pt.Compound(name="My new compound").save()
    assert pt.Compound.filter().count() == 1
```

### Sharing an instance across a class

If several tests need the same, expensive setup, use `instance_class_scope`. It accepts the same parameters as
`instance`, and all tests in the class share one instance:

```python
class TestMySuite:
    def test_create(self, instance_class_scope, ln):
        ln.ULabel(name="Shared Label").save()
        assert ln.ULabel.filter(name="Shared Label").count() == 1

    def test_persists(self, instance_class_scope, ln):
        # the record created by the previous test is still there
        assert ln.ULabel.filter(name="Shared Label").count() == 1
```

### Using more than one instance

To test code that works across instances, for example code that syncs or transfers records from a source to a target
instance, create more instances with `instance_factory`:

```python
import subprocess


def test_sync(instance, ln, instance_factory):
    source = instance_factory("source")
    target = instance_factory("target", modules="bionty")

    # connect to the instances by slug in a subprocess, e.g. to test a CLI
    subprocess.run(["my-cli", "sync", source.slug, target.slug], check=True)

    # query them from the test
    assert ln.DB(target.slug).ULabel.count() == ln.DB(source.slug).ULabel.count()
```

Each call creates a fresh local instance named `test-db-local-<name>--lamindb@…`, with its own path, slug and storage,
and returns its `TestInstanceInfo`. Names consist of lowercase letters and digits, separated by single hyphens, and each
name can only be used once per test. `modules` loads lamindb modules, as a list or as a comma-separated string, like
the parameter of `instance`. The instances are restored from the same cache as `instance`, and deleted after the test.

The test process isn't connected to these instances, so `ln` stays connected to `instance`, and you don't need
`instance` to use the factory. Reach the instances by their slug instead:

- In the test, query them with `ln.DB(slug)`. Don't call `ln.connect(slug)`, because that switches `ln` to the other
  instance.
- Subprocesses, for example a CLI under test, can connect to them with `ln.connect(slug)`. They inherit the plugin's
  `LAMIN_SETTINGS_DIR`, so they find the instances without any configuration.

### Importing lamindb at module level

You can also import lamindb and its modules at the top of a test module, as long as each test requests an instance:

```python
import lamindb as ln


def test_create_ulabel(instance):
    ln.ULabel(name="My Label").save()
    assert ln.ULabel.filter().count() == 1
```

The plugin imports lamindb once per test session. Switching between instances with the same modules only points django
at the next database, so the models you imported stay valid, and `ln` is the same module the `ln` fixture returns. An
instance with other modules, like a `bionty` instance after a plain one, needs other django apps: the plugin then
rebuilds the django models, which takes a few hundred milliseconds, and rebinds module-level names such as `ln` or
`from lamindb import ULabel` to the rebuilt modules.

### Changing settings

The plugin restores the settings of lamindb and its modules, like `ln.settings` and `bt.settings`, after every test.
Change them in a test or in a fixture, without undoing the change yourself:

```python
import lamindb as ln
import pytest


@pytest.fixture(scope="module", autouse=True)
def no_name_search():
    ln.settings.creation.search_names = False


def test_create_ulabel(instance):
    ln.settings.verbosity = "error"
    ln.ULabel(name="My Label").save()
```

A change lasts until the end of the test, class or module that made it, also if a test in between uses an instance with
other modules. The changes of a package- or session-scoped fixture last until the end of the session. Settings that
are stored in the instance, like `ln.settings.storage`, go away with the instance.

### Things to avoid

- Don't store lamindb modules or models where the plugin can't rebind them, like in class attributes, default
  arguments or session-scoped fixtures. Module-level names and imports inside a test are fine.
- Don't change the settings of lamindb-setup, `ln.setup.settings`, without undoing the change. They are saved to the
  isolated settings directory and the plugin doesn't restore them, so use `monkeypatch`.
- Don't call `ln.connect()` or `lamindb_setup.init()` in your tests. The fixtures do this for you.

### Type checking and autocompletion

To get autocompletion and type checking for the fixtures in your IDE, register the plugin explicitly in your
`conftest.py`:

```python
pytest_plugins = ["pytest_lamin.plugin"]
```

You can then annotate the fixtures with the types from `pytest_lamin.types`:

```python
from pytest_lamin.types import LamindbModuleType
from pytest_lamin.types import TestInstanceInfo


def test_typed(instance: TestInstanceInfo, ln: LamindbModuleType) -> None:
    ln.ULabel(name="My Label").save()
```

`BiontyModuleType` and `PertdbModuleType` are available for the `bt` and `pt` fixtures, and `InstanceFactory` for the
`instance_factory` fixture.

### Parallel tests

Run your tests in parallel with `pytest -n <N>`. If you use `instance_class_scope`, add `--dist loadscope`. Otherwise
tests of the same class can end up on different workers, and those workers don't share an instance:

```shell
uv run -m pytest -n 8 --dist loadscope
```

### Configuration

All test artifacts are stored in `.pytest_lamin/` in your project root, which you should add to your `.gitignore`:

- `.pytest_lamin/<worker>/settings`: the isolated lamin settings of each worker
- `.pytest_lamin/<worker>/databases`: the test databases of each worker
- `.pytest_lamin/cache`: the instance cache, shared by all workers

`<worker>` is the pytest-xdist worker id, for example `gw0`, or `master` if you don't run tests in parallel. To move
these directories:

- Set the `PYTEST_LAMIN_DIR` environment variable to replace `.pytest_lamin`.
- Pass `--lamindb-db-dir PATH` or set the `PYTEST_LAMIN_DATABASES_DIR_PATH` environment variable to store the
  databases in `PATH/<worker>` and the cache in `PATH/.cache` instead.

### Running tests in CI

Cache the instance cache between CI runs, so that the instances are only built once. Add this step to your workflow
before running the tests:

```yaml
    - name: Cache pytest-lamin instances
      uses: actions/cache@v4
      with:
        path: .pytest_lamin/cache
        key: ${{ runner.os }}-lamindb-${{ hashFiles('uv.lock') }}
        restore-keys: |
          ${{ runner.os }}-lamindb-
```

The cache contains one instance per combination of lamindb and module versions. `actions/cache` never updates an
existing key, so include your lock file in the key. That way, the cache is saved again whenever you upgrade lamindb.

## Development

To set up your development environment:

1. Install `uv`
   ```console
   # on Linux and macOS
   curl -LsSf https://astral.sh/uv/install.sh | sh
   # on Windows
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
2. Install `just` and `pre-commit`
   ```console
   uv tool install rust-just
   uv tool install pre-commit
   ```
3. Clone the repository
   ```console
   git clone https://github.com/pfizer-opensource/pytest-lamin.git
   cd pytest-lamin
   ```
4. Install the project and its dependencies
   ```console
   just install
   ```

The most important commands are:

| Command                  | Description                                                                |
|--------------------------|----------------------------------------------------------------------------|
| `just test`              | Run the tests                                                              |
| `just check-all`         | Run the linters, the tests with coverage and the type checker              |
| `just update`            | Update all dependencies in `uv.lock`                                       |
| `just update-lamindb`    | Update only lamindb and its modules to their newest releases               |
| `just downgrade-lamindb` | Downgrade lamindb, its modules and pytest to the oldest supported versions |
| `just docs-serve`        | Serve the documentation locally                                            |

Run `just` to list all commands.

### Testing against different lamindb versions

The plugin has to work with whatever lamindb version its users have installed. That's why CI runs the tests against
three sets of versions:

- **The versions pinned in `uv.lock`**, on all supported Python versions. Dependabot keeps these up to date: once a
  week, it checks for new releases of `lamindb-core`, `lamindb-setup`, `lamin-cli`, `bionty` and `pertdb`. If there
  are any, it opens a single `Bump the lamindb group …` PR that updates `uv.lock`, so the full test matrix runs against
  them. If the tests fail, fix the plugin before you merge the update.
- **The oldest supported versions** from the [requirements](#requirements), in the `tests (3.11, lamindb-core oldest)`
  job. They are set in `OLDEST_SUPPORTED` in the `Justfile`. To drop support for older versions, raise them there, in
  the dependencies in `pyproject.toml` and in the requirements in this README.
- **The newest releases**, in the `tests (3.15, lamindb-core latest)` job. This job ignores `uv.lock`, so it catches
  breaking lamindb releases on every PR, even before the Dependabot PR is merged.

To reproduce the oldest or latest job locally, run:

```console
just downgrade-lamindb  # or: just update-lamindb
just test
```

Both commands change `uv.lock`. Run `git checkout uv.lock` to go back to the pinned versions.

## Contributing

Contributions are very welcome.
To learn more, see the [Contributor Guide](https://github.com/pfizer-opensource/pytest-lamin/blob/main/CONTRIBUTING.md).

## License

Distributed under the terms of the [Apache 2.0 license](https://github.com/pfizer-opensource/pytest-lamin/blob/main/LICENSE),
*Lamin Pytest Plugin* is free and open source software.

## Issues

If you encounter any problems,
please [file an issue](https://github.com/pfizer-opensource/pytest-lamin/issues) along with a detailed description.
Please report security vulnerabilities privately instead, as described in the
[security policy](https://github.com/pfizer-opensource/pytest-lamin/blob/main/SECURITY.md).
