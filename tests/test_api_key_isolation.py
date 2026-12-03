"""Tests for isolation of ``LAMIN_API_KEY`` during a test session.

``lamindb_setup.logout()`` only deletes ``current_user.env``; it does not clear
``LAMIN_API_KEY``. The next access to ``lamindb_setup.settings.user`` therefore
logs straight back in via the API key (see
``lamindb_setup.core._settings.Settings.user``), which defeats the plugin's
anonymous-user setup. The plugin drops the variable instead -- it is never
stashed for later restore, so the credential is not kept alive for the session.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from pytest_lamin.plugin import pytest_configure


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> pytest.Config:
    """
    Stand-in for ``pytest.Config``; the hooks only read ``rootpath`` and ``stash``.
    """
    # `pytest_configure` points LAMIN_SETTINGS_DIR at `tmp_path`, restore it after
    # the test so that subprocesses of later tests use this session's settings
    monkeypatch.setenv("LAMIN_SETTINGS_DIR", os.environ["LAMIN_SETTINGS_DIR"])
    return SimpleNamespace(rootpath=tmp_path, stash=pytest.Stash())  # type: ignore[return-value]


def test_configure_removes_api_key(
    config: pytest.Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LAMIN_API_KEY", "secret")

    pytest_configure(config)

    assert "LAMIN_API_KEY" not in os.environ


def test_configure_without_api_key_set(
    config: pytest.Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dropping an unset key is a no-op, not a ``KeyError``."""
    monkeypatch.delenv("LAMIN_API_KEY", raising=False)

    pytest_configure(config)

    assert "LAMIN_API_KEY" not in os.environ


def test_api_key_is_not_retained(
    config: pytest.Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    The credential must not survive in the config stash, nor be restored making
    sure we do not store it somewhere globally or make it accidentally retrievable.
    """
    monkeypatch.setenv("LAMIN_API_KEY", "secret")

    pytest_configure(config)
    assert "secret" not in {str(v) for v in config.stash._storage.values()}  # type: ignore[attr-defined]
    assert "LAMIN_API_KEY" not in os.environ
