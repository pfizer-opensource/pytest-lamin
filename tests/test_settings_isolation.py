"""Tests that the settings of lamindb and its modules don't leak between tests.

lamindb is imported once per session, so ``ln.settings`` and ``bt.settings``
live for the whole session. The plugin restores them after every test, and after
every class and module for the changes of class- and module-scoped fixtures.
"""

from __future__ import annotations

from pathlib import Path

import pytest

FIRST_MODULE = """
import lamindb as ln
import pytest

VERBOSITY = ln.settings.verbosity


@pytest.fixture(scope="module", autouse=True)
def no_name_search():
    ln.settings.creation.search_names = False


def test_change_settings(instance):
    assert ln.settings.creation.search_names is False
    ln.settings.creation.artifact_skip_size_hash = True
    ln.settings.track_run_inputs = False
    ln.settings.verbosity = "debug" if VERBOSITY != "debug" else "error"
    ln.settings.sync_git_repo = "https://github.com/laminlabs/lamindb"


def test_changes_of_a_test_are_undone(instance):
    assert ln.settings.creation.search_names is False
    assert ln.settings.creation.artifact_skip_size_hash is False
    assert ln.settings.track_run_inputs is True
    assert ln.settings.verbosity == VERBOSITY
    assert ln.settings._sync_git_repo is None


@pytest.mark.parametrize("instance", ["bionty"], indirect=True)
def test_change_bionty_settings(instance, bt):
    # the django rebuild for bionty keeps the change of the module fixture
    assert ln.settings.creation.search_names is False
    bt.settings.organism = bt.Organism(name="Nyan Cat").save()


@pytest.mark.parametrize("instance", ["bionty"], indirect=True)
def test_bionty_settings_are_undone(instance, bt):
    assert bt.settings.organism is None


class TestClassScope:
    @pytest.fixture(scope="class", autouse=True)
    def few_records(self):
        ln.settings.annotation.n_max_records = 7

    def test_change_class_setting(self, instance):
        assert ln.settings.annotation.n_max_records == 7
        ln.settings.annotation.n_max_records = 8

    def test_class_fixture_change_is_kept(self, instance):
        assert ln.settings.annotation.n_max_records == 7


def test_class_fixture_change_is_undone(instance):
    assert ln.settings.annotation.n_max_records == 1000
"""

SECOND_MODULE = """
import lamindb as ln


def test_module_fixture_change_is_undone(instance):
    assert ln.settings.creation.search_names is True
"""


def test_settings_are_restored(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    instances_db_cache_path: Path,
) -> None:
    for name in (
        "PYTEST_XDIST_WORKER",
        "PYTEST_LAMIN_DIR",
        "PYTEST_LAMIN_DATABASES_DIR_PATH",
    ):
        monkeypatch.delenv(name, raising=False)
    # reuse the instance cache of this session instead of building the instances
    lamin_root = pytester.path / ".pytest_lamin"
    lamin_root.mkdir()
    (lamin_root / "cache").symlink_to(instances_db_cache_path, target_is_directory=True)
    pytester.makeini("[pytest]\n")
    pytester.makepyfile(test_first=FIRST_MODULE, test_second=SECOND_MODULE)

    pytester.runpytest_subprocess().assert_outcomes(passed=8)
