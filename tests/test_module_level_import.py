"""Tests for test modules that import lamindb at module level.

The plugin imports lamindb once per session: instances with the same modules
share the django model classes, so a module-level ``import lamindb`` keeps
working with the function-scoped ``instance`` fixture. Switching to an instance
with other modules rebuilds django and rebinds the module-level references.

The tests of a class depend on running in order, like the tests of a class that
uses ``instance_class_scope``.
"""

from __future__ import annotations

import sys

import lamindb
import pytest
from lamindb import ULabel

from pytest_lamin.types import BiontyModuleType
from pytest_lamin.types import LamindbModuleType
from pytest_lamin.types import TestInstanceInfo


def test_module_level_import_uses_the_test_instance(
    instance: TestInstanceInfo,
) -> None:
    assert lamindb.setup.settings.instance.slug == instance.slug
    # looks the storage up by its root, as saving an artifact does
    storage = lamindb.setup.settings.storage
    assert storage.record.uid == storage.uid
    ULabel(name="module-level").save()
    assert lamindb.ULabel.filter().count() == 1


def test_each_test_gets_a_fresh_instance(instance: TestInstanceInfo) -> None:
    assert lamindb.ULabel.filter().count() == 0


def test_ln_fixture_is_the_imported_module(
    instance: TestInstanceInfo, ln: LamindbModuleType
) -> None:
    assert ln is lamindb
    assert ln.ULabel is ULabel


class TestModuleSwitch:
    """An instance with other modules rebuilds django and rebinds references."""

    def test_plain(self, instance: TestInstanceInfo) -> None:
        ULabel(name="plain").save()
        assert lamindb.ULabel.filter().count() == 1

    @pytest.mark.parametrize("instance", ["bionty"], indirect=True)
    def test_bionty(self, instance: TestInstanceInfo, bt: BiontyModuleType) -> None:
        assert lamindb is sys.modules["lamindb"]
        bt.Organism(name="Nyan Cat").save()  # pyright: ignore[reportCallIssue]
        ULabel(name="bionty").save()
        assert lamindb.ULabel.filter().count() == 1

    def test_plain_again(self, instance: TestInstanceInfo) -> None:
        assert lamindb is sys.modules["lamindb"]
        assert ULabel is lamindb.ULabel
        ULabel(name="plain").save()
        assert lamindb.ULabel.filter().count() == 1


class TestRunContext:
    """A run that a test does not finish does not leak into the next test."""

    def test_track_without_finish(self, instance: TestInstanceInfo) -> None:
        lamindb.track(lamindb.Transform(key="unfinished", kind="pipeline").save())
        assert lamindb.context.run is not None

    def test_next_test_is_not_tracked(self, instance: TestInstanceInfo) -> None:
        assert lamindb.context.run is None
        ULabel(name="untracked").save()
        assert ULabel.get(name="untracked").run is None
