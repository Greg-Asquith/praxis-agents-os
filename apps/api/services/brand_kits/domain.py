# apps/api/services/brand_kits/domain.py

"""What a run knows about its Brand Kit."""

from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from services.brand_kits.schemas import BrandColour, BrandFont, BrandRules, BrandVoice

# kit: use it. ask: several kits and nobody chose. none: the person chose no brand.
# unattended: several kits, nobody chose, and nobody is there to ask.
RunBrandMode = Literal["kit", "ask", "none", "unattended"]


@dataclass(frozen=True)
class BrandKitChoice:
    """A confirmed kit the run may use."""

    id: UUID
    name: str
    is_master: bool


@dataclass(frozen=True)
class AgentBrandLogo:
    # Always a File of the run's own workspace, so every creative tool takes it.
    file_id: UUID
    name: str
    variant: str
    shape: str


@dataclass(frozen=True)
class AgentBrandKit:
    """A confirmed kit as agents see it."""

    id: UUID
    name: str
    is_master: bool
    colours: list[BrandColour]
    fonts: list[BrandFont]
    voice: BrandVoice
    rules: BrandRules
    imagery: str
    logos: list[AgentBrandLogo]


@dataclass(frozen=True)
class RunBrand:
    mode: RunBrandMode | None = None
    kit: AgentBrandKit | None = None
    # Every confirmed kit the workspace can use, the master first.
    choices: tuple[BrandKitChoice, ...] = field(default_factory=tuple)


NO_RUN_BRAND = RunBrand()
