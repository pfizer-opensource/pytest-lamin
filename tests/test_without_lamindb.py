"""Tests for environments where the plugin is installed without lamindb.

The plugin only depends on lamindb-setup and is loaded by pytest automatically,
so it must not break test sessions of projects that install it before lamindb,
or that don't use lamindb at all.
"""

from __future__ import annotations

import pytest

# hide lamindb-core and lamindb from importlib.metadata before the plugin runs
CONFTEST = """
import importlib.metadata

_from_name = importlib.metadata.Distribution.from_name.__func__


def _from_name_without_lamindb(cls, name):
    if name in {"lamindb", "lamindb-core"}:
        raise importlib.metadata.PackageNotFoundError(name)
    return _from_name(cls, name)


importlib.metadata.Distribution.from_name = classmethod(_from_name_without_lamindb)
"""


@pytest.fixture
def pytester_without_lamindb(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> pytest.Pytester:
    for name in (
        "PYTEST_XDIST_WORKER",
        "PYTEST_LAMIN_DIR",
        "PYTEST_LAMIN_DATABASES_DIR_PATH",
    ):
        monkeypatch.delenv(name, raising=False)
    pytester.makeini("[pytest]\n")
    pytester.makeconftest(CONFTEST)
    return pytester


def test_session_without_lamindb(pytester_without_lamindb: pytest.Pytester) -> None:
    pytester_without_lamindb.makepyfile(
        """
        def test_unrelated():
            assert 1 + 1 == 2
        """
    )

    result = pytester_without_lamindb.runpytest_subprocess()

    result.assert_outcomes(passed=1)
    assert "INTERNALERROR" not in result.stdout.str()


def test_instance_without_lamindb(pytester_without_lamindb: pytest.Pytester) -> None:
    pytester_without_lamindb.makepyfile(
        """
        def test_instance(instance):
            pass
        """
    )

    result = pytester_without_lamindb.runpytest_subprocess()

    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*requires lamindb-core or lamindb*"])
