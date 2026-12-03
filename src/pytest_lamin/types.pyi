# provide overrides for the module importing fixtures

from collections.abc import Callable
from collections.abc import Iterable
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING
from typing import NamedTuple
from typing import ParamSpec
from typing import Protocol
from typing import TypeVar

if TYPE_CHECKING:
    # the settings and context classes of lamindb and bionty are only importable
    # from their private modules; this only affects type checking, not runtime
    import bionty.models as _bt_models
    import pertdb.models as _pt_models
    from bionty.core._settings import Settings as _BtSettings
    from lamindb import DB as _DB
    from lamindb.core._context import Context as _Context
    from lamindb.core._settings import Settings as _LnSettings
    from lamindb.models.artifact import Artifact as _Artifact
    from lamindb.models.collection import Collection as _Collection
    from lamindb.models.feature import Feature as _Feature
    from lamindb.models.project import Project as _Project
    from lamindb.models.project import Reference as _Reference
    from lamindb.models.record import Record as _Record
    from lamindb.models.run import Run as _Run
    from lamindb.models.run import User as _User
    from lamindb.models.schema import Schema as _Schema
    from lamindb.models.sqlrecord import Branch as _Branch
    from lamindb.models.sqlrecord import Space as _Space
    from lamindb.models.sqlrecord import SQLRecord
    from lamindb.models.storage import Storage as _Storage
    from lamindb.models.transform import Transform as _Transform
    from lamindb.models.ulabel import ULabel as _ULabel

P = ParamSpec("P")
R = TypeVar("R")

class TestInstanceInfo(NamedTuple):
    path: Path
    name: str
    slug: str

class InstanceFactory(Protocol):
    def __call__(
        self, name: str, modules: str | Sequence[str] = ()
    ) -> TestInstanceInfo: ...

class LamindbModuleType(Protocol):
    """workaround for better fixture type checking."""

    # modules can't be spelled as a type annotation, keep the re-export
    if TYPE_CHECKING:
        from lamindb import models as models  # ty: ignore[ambiguous-protocol-member]

    context: _Context
    settings: _LnSettings
    Artifact: type[_Artifact]
    Collection: type[_Collection]
    DB: type[_DB]
    Feature: type[_Feature]
    Project: type[_Project]
    Reference: type[_Reference]
    Record: type[_Record]
    Run: type[_Run]
    User: type[_User]
    Schema: type[_Schema]
    Branch: type[_Branch]
    Space: type[_Space]
    Storage: type[_Storage]
    Transform: type[_Transform]
    ULabel: type[_ULabel]

    @staticmethod
    def tracked(
        uid: str | None = None,
    ) -> Callable[[Callable[P, R]], Callable[P, R]]: ...
    @staticmethod
    def save(
        records: Iterable[SQLRecord],
        ignore_conflicts: bool | None = ...,
        batch_size: int = ...,
    ) -> None: ...
    @staticmethod
    def track(
        transform: str | _Transform | None = None,
        *,
        project: str | _Project | None = None,
        space: str | _Space | None = None,
        branch: str | _Branch | None = None,
        params: dict | None = None,
        new_run: bool | None = None,
        path: str | None = None,
    ) -> None: ...
    @staticmethod
    def finish(ignore_non_consecutive: None | bool = None) -> None: ...
    @staticmethod
    def connect(
        instance: str | None = None, **kwargs: object
    ) -> str | tuple | None: ...

class BiontyModuleType(Protocol):
    if TYPE_CHECKING:
        from bionty import models as models  # ty: ignore[ambiguous-protocol-member]

    __version__: str
    settings: _BtSettings
    CellLine: type[_bt_models.CellLine]
    CellMarker: type[_bt_models.CellMarker]
    CellType: type[_bt_models.CellType]
    DevelopmentalStage: type[_bt_models.DevelopmentalStage]
    Disease: type[_bt_models.Disease]
    Ethnicity: type[_bt_models.Ethnicity]
    ExperimentalFactor: type[_bt_models.ExperimentalFactor]
    Gene: type[_bt_models.Gene]
    Organism: type[_bt_models.Organism]
    Pathway: type[_bt_models.Pathway]
    Phenotype: type[_bt_models.Phenotype]
    Protein: type[_bt_models.Protein]
    Source: type[_bt_models.Source]
    Tissue: type[_bt_models.Tissue]

class PertdbModuleType(Protocol):
    if TYPE_CHECKING:
        from pertdb import models as models  # ty: ignore[ambiguous-protocol-member]

    __version__: str
    Biologic: type[_pt_models.Biologic]
    CombinationPerturbation: type[_pt_models.CombinationPerturbation]
    Compound: type[_pt_models.Compound]
    CompoundPerturbation: type[_pt_models.CompoundPerturbation]
    EnvironmentalPerturbation: type[_pt_models.EnvironmentalPerturbation]
    GeneticPerturbation: type[_pt_models.GeneticPerturbation]
    PerturbationTarget: type[_pt_models.PerturbationTarget]
    # Literal aliases are type forms, not classes; `object` keeps runtime access
    BiologicType: object
    GeneticPerturbationSystem: object
