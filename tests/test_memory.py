"""Regression test for the model-class leak.

lamindb is imported once per session, but switching to an instance with other
modules rebuilds django, which builds a fresh set of ~90 django model classes.
Process-global registries used to keep every previous generation alive, which
grew the resident set by roughly 18 MB per rebuild until CI runners were killed
by the kernel. The tests alternate between instances with different modules,
so each of them rebuilds django.
"""

from __future__ import annotations

import gc

import pytest

from pytest_lamin.types import LamindbModuleType
from pytest_lamin.types import TestInstanceInfo


def _live_model_generations() -> int:
    """How many copies of the ``lamindb.Branch`` model class are alive."""
    gc.collect()
    return sum(
        1
        for obj in gc.get_objects()
        if type(obj).__module__ == "django.db.models.options"
        and type(obj).__qualname__ == "Options"
        and getattr(obj, "label", None) == "lamindb.Branch"
    )


_generation_counts: list[int] = []


@pytest.mark.parametrize("instance", ["", "bionty"] * 3, indirect=True)
def test_instance_does_not_accumulate_model_classes(
    instance: TestInstanceInfo, ln: LamindbModuleType
) -> None:
    _generation_counts.append(_live_model_generations())
    # The first two observations establish the floor: one generation is the one
    # the current test is using, and a second one is pinned for the whole session
    # by third-party django integrations (e.g. `pgtrigger`) that captured django
    # classes on their own first import. From there the number must stay flat --
    # any growth is a generation the rebuild failed to release.
    assert _generation_counts[-1] <= max(_generation_counts[:2])
