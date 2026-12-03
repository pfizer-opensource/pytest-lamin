---
name: pytest-lamin
description: >-
  Guides writing pytest tests for lamindb-based code using the pytest-lamin plugin.
  Use when writing, debugging, or generating test functions that need isolated LaminDB
  instances. Covers the instance, ln, bt, pt fixtures, indirect parameterization for
  loading modules like bionty or pertdb, class-scoped instances, multiple instances per
  test via instance_factory, CI caching, and IDE type-checking setup.
license: Apache-2.0
metadata:
  version: 0.1.0
  tags:
    - pytest
    - lamindb
    - testing
    - dev
  authors:
    - Andreas Poehlmann
  source: https://github.com/pfizer-opensource/pytest-lamin/tree/main/.github/skills/pytest-lamin
---

# Writing Tests with pytest-lamin

`pytest-lamin` is a pytest plugin that provides fixtures for testing code that depends on LaminDB. It automatically creates isolated, temporary local SQLite LaminDB instances, connects them, and tears them down — so each test starts with a clean database.

## Installation

```shell
uv pip install pytest-lamin
```

The plugin is auto-discovered by pytest. No `conftest.py` registration is required for the fixtures to work.

### IDE Autocompletion

To enable type checking and autocompletion for the fixtures in an IDE, add this to the consuming project's `conftest.py`:

```python
pytest_plugins = ["pytest_lamin.plugin"]
```

## Fixtures Reference

| Fixture | Scope | Returns | Description |
|---------|-------|---------|-------------|
| `instance` | function | `TestInstanceInfo` | Temporary local SQLite LaminDB instance; created before and deleted after each test |
| `instance_class_scope` | class | `TestInstanceInfo` | Same, but shared across all tests in a class |
| `instance_factory` | function | `InstanceFactory` | Call `instance_factory(name, modules=())` to create additional, separately named instances; the test process is not connected to them; deleted after the test |
| `ln` | function | `LamindbModuleType` | Connected `lamindb` module (like `import lamindb as ln`) |
| `bt` | function | `BiontyModuleType` | Connected `bionty` module (like `import bionty as bt`) |
| `pt` | function | `PertdbModuleType` | Connected `pertdb` module (like `import pertdb as pt`) |
| `instances_db_path` | session | `Path` | Per-worker directory for test databases (isolates parallel xdist workers) |
| `instances_db_cache_path` | session | `Path` | Shared cache directory for instance tarballs (built once across workers) |

`TestInstanceInfo` is a `NamedTuple` with fields `path` (`Path`), `name` (`str`), and `slug` (`str`).

## Rules

- **Always request `instance` (or `instance_class_scope`) alongside any module fixture.** The `ln` fixture raises `RuntimeError` if neither instance fixture is in the test's fixture list.
- **Use indirect parameterization** to load LaminDB modules (bionty, pertdb). Without it, only core lamindb tables are available.
- **Prefer the `ln`, `bt` and `pt` fixtures, but a module-level `import lamindb as ln` also works** as long as every test using it requests `instance` (or `instance_class_scope`). lamindb is imported once per session, so the `ln` fixture and a module-level import are the same module. Never store lamindb modules or models in class attributes, default arguments or session-scoped fixtures: when an instance with other modules is set up, only module-level names are rebound to the rebuilt django models.
- **Change `ln.settings` or `bt.settings` directly, without cleanup.** The plugin restores the settings of lamindb and its modules after every test, class and module, so a change lasts exactly as long as the test or fixture that made it. Only changes made in package- or session-scoped fixtures last for the session. Undo changes to `ln.setup.settings` with `monkeypatch`; the plugin doesn't restore them.
- **Do not call `ln.connect()` or `lamindb_setup.init()` manually** in tests. The fixtures handle this.
- **Use `instance_factory` for every instance beyond the first.** Never request `instance` twice or build instances by hand. Query extra instances in the test with `ln.DB(slug)`, not `ln.connect(slug)`, which would switch `ln` away from `instance`.

## Usage Patterns

### Basic Test (plain lamindb)

```python
def test_create_ulabel(instance, ln):
    """Each test gets a fresh, empty database."""
    assert ln.ULabel.objects.count() == 0

    label = ln.ULabel(name="My Label")
    label.save()

    assert ln.ULabel.objects.count() == 1
```

### Querying Records

```python
def test_query_transform(instance, ln):
    ln.Transform(key="my-transform").save()

    result = ln.Transform.filter(key="my-transform").one()
    assert result.key == "my-transform"
```

### Loading bionty via Indirect Parameterization

```python
import pytest


@pytest.mark.parametrize("instance", ["bionty"], indirect=True)
def test_with_bionty(instance, bt):
    nyan_cat = bt.Organism(name="Nyan Cat").save()
    gene = bt.Gene(symbol="BRCA1", organism=nyan_cat)
    gene.save()
    assert bt.Gene.filter().count() == 1
```

### Loading Multiple Modules

Pass a comma-separated string to load several modules at once:

```python
@pytest.mark.parametrize("instance", ["bionty,pertdb"], indirect=True)
def test_with_pertdb(instance, pt):
    compound = pt.Compound(name="My new compound")
    compound.save()
    assert pt.Compound.filter().count() == 1
```

### Class-Scoped Instance (shared across tests in a class)

Use `instance_class_scope` when multiple tests should share the same database (e.g. to avoid expensive setup per test):

```python
class TestMySuite:
    def test_create(self, instance_class_scope, ln):
        ln.ULabel(name="Shared Label").save()
        assert ln.ULabel.filter(name="Shared Label").count() == 1

    def test_persists(self, instance_class_scope, ln):
        # Data from previous test is still present
        assert ln.ULabel.filter(name="Shared Label").count() == 1
```

Class-scoped instances also support indirect parameterization:

```python
@pytest.mark.parametrize("instance_class_scope", ["bionty"], indirect=True)
class TestBiontySuite:
    def test_gene(self, instance_class_scope, bt):
        bt.Gene(symbol="TP53").save()
        assert bt.Gene.filter().count() == 1
```

### Combining `ln` with `bt` or `pt`

The module fixtures depend on `ln`, which depends on an instance fixture. Request all needed fixtures explicitly:

```python
@pytest.mark.parametrize("instance", ["bionty"], indirect=True)
def test_combined(instance, ln, bt):
    bt.Gene(symbol="EGFR").save()
    assert ln.Artifact.filter().count() == 0  # use ln too
    assert bt.Gene.filter().count() == 1
```

### Multiple Instances per Test (`instance_factory`)

For code that works across instances (syncing, transferring, aligning records between a source and a target), create extra instances with `instance_factory(name, modules=())`. `name` must be lowercase letters/digits separated by single hyphens and unique within the test; `modules` is a list or a comma-separated string. Each call returns a `TestInstanceInfo` for a fresh instance named `test-db-local-<name>--lamindb@…`, built from the instance cache.

The test process is **not** connected to extra instances, and `ln` stays connected to `instance`. Reach them by `slug`: `ln.DB(slug)` in the test, `ln.connect(slug)` in a subprocess (subprocesses inherit the plugin's `LAMIN_SETTINGS_DIR`). The factory also works without `instance`.

```python
import subprocess


def test_sync(instance, ln, instance_factory):
    source = instance_factory("source")
    target = instance_factory("target", modules="bionty")

    # e.g. a CLI under test that connects to both instances by slug
    subprocess.run(["my-cli", "sync", source.slug, target.slug], check=True)

    assert ln.DB(target.slug).ULabel.count() == ln.DB(source.slug).ULabel.count()
```

## CI Caching

The plugin stores everything under a repo-local `.pytest_lamin/` directory: per-worker settings + databases in `.pytest_lamin/<worker>/`, and a shared instance-tarball cache in `.pytest_lamin/cache/`. In CI, cache the `.pytest_lamin/cache` directory to avoid recreating instances on every run:

```yaml
- name: Cache LaminDB databases for tests
  uses: actions/cache@v4
  with:
    path: .pytest_lamin/cache
    key: ${{ runner.os }}-lamindb
```

The database directory can be configured via:
- CLI flag: `--lamindb-db-dir PATH`
- Environment variable: `PYTEST_LAMIN_DATABASES_DIR_PATH`

The test-artifact root (default `.pytest_lamin`) can be overridden via the `PYTEST_LAMIN_DIR` environment variable.

## Parallel Testing (pytest-xdist)

The plugin isolates each worker automatically: `LAMIN_SETTINGS_DIR` points at a per-worker `.pytest_lamin/<worker>/settings` directory (set before `lamindb` is imported), and each worker gets its own `databases/` subdir. The instance-tarball cache is shared, so a given instance is built once in total and reused by all workers.

- Run with `pytest -n <N>` (8 is a good sweet spot on a 12-core machine).
- **Class-scoped instances require `--dist loadscope`** (e.g. `pytest -n 8 --dist loadscope`). With the default `--dist load` scheduling, tests in the same class can land on different workers and will not share the class-scoped instance's state.

## What the Plugin Does Automatically

These behaviors require no user action — they are handled by the plugin's session hooks and auto-used fixtures:

- Activates only in test sessions that use its fixtures; other sessions don't import lamindb or create any files. Disable it completely with `pytest -p no:pytest_lamin.plugin`, e.g. for integration tests against a real instance
- Points `LAMIN_SETTINGS_DIR` at a repo-local, per-worker directory and removes `LAMIN_API_KEY`, so tests never touch the user's `~/.lamin`
- Switches to the `anonymous` user in the isolated settings directory, so the user's own login is never touched
- Imports lamindb once per session and switches between test instances without rebuilding the django models; when an instance needs other modules (e.g. `bionty`), rebuilds them and rebinds module-level names like `ln` or `ULabel`
- Resets `ln.context` after each test, so a run started with `ln.track()` and never finished does not leak into the next test
- Restores the settings of lamindb and its modules (`ln.settings` incl. `creation`/`annotation` and verbosity, `bt.settings`) after every test, class and module, and keeps them when django is rebuilt for other modules
- Resets internal `_branch` and `_space` state between tests to prevent cross-test leakage
