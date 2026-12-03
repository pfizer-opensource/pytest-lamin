"""Regression test for cached instances extracted to a new location.

The instance tarball is built in one worker's directory and extracted into
another's, e.g. by a different ``pytest-xdist`` worker. The cached database used
to keep the storage root of the building worker, so lamindb's lookup of the
default storage by root raised ``Storage.DoesNotExist`` on every other worker as
soon as a test saved an artifact.
"""

from __future__ import annotations

import pytest

INNER_TESTS = """
def test_storage_record_resolves(instance, ln):
    # looks the storage up by its root, as saving an artifact or `ln.track()` do
    storage = ln.setup.settings.storage
    assert storage.record.uid == storage.uid


def test_no_stale_storage_root(instance, ln):
    roots = list(ln.Storage.objects.values_list("root", flat=True))
    assert roots == [ln.setup.settings.storage.root_as_str]
"""


def test_cache_built_by_another_worker(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("xdist")
    # the worker ids and directories must come from the inner runs only
    for name in (
        "PYTEST_XDIST_WORKER",
        "PYTEST_LAMIN_DIR",
        "PYTEST_LAMIN_DATABASES_DIR_PATH",
    ):
        monkeypatch.delenv(name, raising=False)
    pytester.makeini("[pytest]\n")
    pytester.makepyfile(INNER_TESTS)

    # cold cache: built in the "master" directory
    pytester.runpytest_subprocess().assert_outcomes(passed=2)
    assert list(pytester.path.glob(".pytest_lamin/cache/*.tar"))

    # warm cache: extracted into the "gw0" directory
    pytester.runpytest_subprocess("-n", "1").assert_outcomes(passed=2)
