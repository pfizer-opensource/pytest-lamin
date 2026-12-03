"""Tests for `pytest_lamin` package."""

import pytest

from pytest_lamin.types import BiontyModuleType
from pytest_lamin.types import LamindbModuleType
from pytest_lamin.types import PertdbModuleType
from pytest_lamin.types import TestInstanceInfo


def test_create_transform(instance: TestInstanceInfo, ln: LamindbModuleType) -> None:
    """Check that we can create a transform."""
    transform = ln.Transform(key="My test transform")
    transform.save()

    # query the transform
    queried_transform = ln.Transform.filter(key="My test transform").one()
    assert queried_transform.key == "My test transform"


@pytest.mark.parametrize("instance", ["bionty"], indirect=True)
def test_bionty_fixture(instance: TestInstanceInfo, bt: BiontyModuleType) -> None:
    # you can use the bt fixture to interact with bionty registries
    nyan_cat = bt.Organism(name="Nyan Cat").save()  # pyright: ignore[reportCallIssue]
    gene = bt.Gene(symbol="BRCA1", organism=nyan_cat)  # pyright: ignore[reportCallIssue]
    gene.save()
    assert bt.Gene.filter().count() == 1


@pytest.mark.parametrize("instance", ["bionty,pertdb"], indirect=True)
def test_pertdb_fixture(instance: TestInstanceInfo, pt: PertdbModuleType) -> None:
    # you can use the pt fixture to interact with pertdb registries
    compound = pt.Compound(name="My new compound")  # pyright: ignore[reportCallIssue]
    compound.save()
    assert pt.Compound.filter().count() == 1


class TestClassScopedInstance:
    """Tests exercising the class-scoped instance fixture."""

    def test_create_ulabel(
        self, instance_class_scope: TestInstanceInfo, ln: LamindbModuleType
    ) -> None:
        """Check that we can create a ULabel with a class-scoped instance."""
        label = ln.ULabel(name="Class Scoped Label")
        label.save()
        assert ln.ULabel.filter(name="Class Scoped Label").count() == 1

    def test_ulabel_persists_in_class(
        self, instance_class_scope: TestInstanceInfo, ln: LamindbModuleType
    ) -> None:
        """Verify the class-scoped instance is shared across tests in the class."""
        # The label created in the previous test should still exist
        assert ln.ULabel.filter(name="Class Scoped Label").count() == 1


@pytest.mark.parametrize(
    "module_type", [LamindbModuleType, BiontyModuleType, PertdbModuleType]
)
def test_module_types_cannot_be_instantiated(module_type: type) -> None:
    with pytest.raises(TypeError, match=rf"^{module_type.__name__} is not meant"):
        module_type()
