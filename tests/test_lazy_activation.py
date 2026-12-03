"""Tests that the plugin only activates in sessions that use its fixtures.

pytest loads the plugin for every session in an environment where it is
installed. Sessions that don't use its fixtures must not import lamindb-setup,
log out, print messages or create the ``.pytest_lamin`` directory.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ACTIVE_MESSAGE = "lamindb pytest plugin is active"


@pytest.fixture
def isolated_pytester(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> pytest.Pytester:
    for name in (
        "PYTEST_XDIST_WORKER",
        "PYTEST_LAMIN_DIR",
        "PYTEST_LAMIN_DATABASES_DIR_PATH",
    ):
        monkeypatch.delenv(name, raising=False)
    pytester.makeini("[pytest]\n")
    return pytester


def test_session_without_plugin_fixtures(isolated_pytester: pytest.Pytester) -> None:
    isolated_pytester.makepyfile(
        """
        import sys


        def test_unrelated():
            assert "lamindb_setup" not in sys.modules
        """
    )

    result = isolated_pytester.runpytest_subprocess()

    result.assert_outcomes(passed=1)
    assert ACTIVE_MESSAGE not in result.stdout.str()
    assert not (isolated_pytester.path / ".pytest_lamin").exists()


def test_session_with_plugin_fixtures(
    isolated_pytester: pytest.Pytester, instances_db_cache_path: Path
) -> None:
    # reuse the instance cache of this session instead of building the instance
    lamin_root = isolated_pytester.path / ".pytest_lamin"
    lamin_root.mkdir()
    (lamin_root / "cache").symlink_to(instances_db_cache_path, target_is_directory=True)
    isolated_pytester.makepyfile(
        """
        def test_unrelated():
            pass


        def test_instance(instance, ln):
            assert ln.setup.settings.user.handle == "anonymous"
        """
    )

    result = isolated_pytester.runpytest_subprocess()

    result.assert_outcomes(passed=2)
    assert result.stdout.str().count(ACTIVE_MESSAGE) == 1


def test_dynamically_requested_fixture(
    isolated_pytester: pytest.Pytester, instances_db_cache_path: Path
) -> None:
    lamin_root = isolated_pytester.path / ".pytest_lamin"
    lamin_root.mkdir()
    (lamin_root / "cache").symlink_to(instances_db_cache_path, target_is_directory=True)
    isolated_pytester.makepyfile(
        """
        def test_instance(request):
            instance = request.getfixturevalue("instance")
            assert instance.path.is_dir()
        """
    )

    result = isolated_pytester.runpytest_subprocess("-s")

    result.assert_outcomes(passed=1)
    assert ACTIVE_MESSAGE in result.stdout.str()
