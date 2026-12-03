"""Typing shims for various module types in lamindb.

This helps with autocompletion in IDEs when using the fixtures in pytest tests.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple
from typing import NoReturn
from typing import Protocol
from typing import final

__all__ = [
    "TestInstanceInfo",
    "InstanceFactory",
    "LamindbModuleType",
    "BiontyModuleType",
    "PertdbModuleType",
]


class TestInstanceInfo(NamedTuple):
    """Name and location of a test LaminDB instance."""

    path: Path
    name: str
    slug: str


TestInstanceInfo.__test__ = False  # type: ignore  # prevent pytest collection


class InstanceFactory(Protocol):
    """Type of the ``instance_factory`` fixture."""

    def __call__(
        self, name: str, modules: str | Sequence[str] = ()
    ) -> TestInstanceInfo: ...


@final
class LamindbModuleType:
    """Typing Shim for lamindb."""

    def __new__(cls, *args: object, **kwargs: object) -> NoReturn:
        raise TypeError(f"{cls.__name__} is not meant to be instantiated.")


@final
class BiontyModuleType:
    """Typing Shim for bionty."""

    def __new__(cls, *args: object, **kwargs: object) -> NoReturn:
        raise TypeError(f"{cls.__name__} is not meant to be instantiated.")


@final
class PertdbModuleType:
    """Typing Shim for pertdb."""

    def __new__(cls, *args: object, **kwargs: object) -> NoReturn:
        raise TypeError(f"{cls.__name__} is not meant to be instantiated.")
