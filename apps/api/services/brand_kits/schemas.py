# apps/api/services/brand_kits/schemas.py

"""Pydantic contracts for Brand Kits, which also own the kit's JSONB shapes."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from models.brand_kit import BRAND_KIT_NAME_MAX_CHARS
from utils.content import ContentScope

BrandKitStatus = Literal["draft", "confirmed"]
ExtractionStatus = Literal["reading", "failed"]
ColourRole = Literal["primary", "secondary", "accent", "background", "text"]
FontRole = Literal["heading", "body"]
LogoVariant = Literal["primary", "mark", "on_dark", "on_light"]
LogoShape = Literal["square", "landscape"]

MAX_COLOURS = 16
MAX_FONTS = 6
MAX_LOGOS = 12
MAX_LIST_ITEMS = 30
MAX_DESCRIPTION_CHARS = 1_000


HexColour = Annotated[
    str,
    StringConstraints(strip_whitespace=True, pattern=r"^#[0-9A-Fa-f]{6}$"),
    AfterValidator(str.upper),
]
KitName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=BRAND_KIT_NAME_MAX_CHARS),
]
ColourName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
FontFamily = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ListItem = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=MAX_DESCRIPTION_CHARS)
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BrandColour(_Strict):
    name: ColourName
    hex: HexColour
    role: ColourRole
    # True when read from a brand guide's swatch rather than a printed value.
    estimated: bool = False


class BrandFont(_Strict):
    family: FontFamily
    role: FontRole
    # What to use where the brand font isn't installed.
    fallback: FontFamily | None = None


class BrandVoice(_Strict):
    tone: Description = ""
    use: list[ListItem] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    avoid: list[ListItem] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)


class BrandRules(_Strict):
    do: list[ListItem] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    dont: list[ListItem] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)


class BrandGuideLogo(_Strict):
    """A logo variant the brand guide describes, as a slot for a person to fill."""

    variant: LogoVariant
    shape: LogoShape
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    # The guide's page number, when it has pages.
    page: int | None = Field(default=None, ge=1, le=10_000)


class BrandKitLogoInput(_Strict):
    file_id: UUID
    # Omit to pin the File's latest revision.
    revision_id: UUID | None = None
    variant: LogoVariant
    shape: LogoShape


class BrandKitContent(_Strict):
    """Everything a kit holds apart from its name and status."""

    colours: list[BrandColour] = Field(default_factory=list, max_length=MAX_COLOURS)
    fonts: list[BrandFont] = Field(default_factory=list, max_length=MAX_FONTS)
    voice: BrandVoice = Field(default_factory=BrandVoice)
    rules: BrandRules = Field(default_factory=BrandRules)
    imagery: Description = ""
    logos: list[BrandKitLogoInput] = Field(default_factory=list, max_length=MAX_LOGOS)
    source_file_id: UUID | None = None


class BrandKitCreateRequest(BrandKitContent):
    name: KitName
    status: BrandKitStatus = "draft"


class MasterBrandKitRequest(BrandKitCreateRequest):
    # Required, so a save that leaves it out can't quietly hide a confirmed master kit.
    status: BrandKitStatus


class BrandKitUpdateRequest(_Strict):
    name: KitName | None = None
    status: BrandKitStatus | None = None
    colours: list[BrandColour] | None = Field(default=None, max_length=MAX_COLOURS)
    fonts: list[BrandFont] | None = Field(default=None, max_length=MAX_FONTS)
    voice: BrandVoice | None = None
    rules: BrandRules | None = None
    imagery: Description | None = None
    logos: list[BrandKitLogoInput] | None = Field(default=None, max_length=MAX_LOGOS)
    source_file_id: UUID | None = None


class BrandKitFromGuideRequest(_Strict):
    name: KitName
    file_id: UUID


class BrandGuideDraft(_Strict):
    """What a model reads from a brand guide. A person checks it before agents use it."""

    colours: list[BrandColour] = Field(default_factory=list, max_length=MAX_COLOURS)
    fonts: list[BrandFont] = Field(default_factory=list, max_length=MAX_FONTS)
    voice: BrandVoice = Field(default_factory=BrandVoice)
    rules: BrandRules = Field(default_factory=BrandRules)
    imagery: Description = ""
    logos: list[BrandGuideLogo] = Field(default_factory=list, max_length=MAX_LOGOS)


class BrandKitMoveRequest(_Strict):
    workspace_id: UUID


class BrandKitFileRead(BaseModel):
    id: UUID
    name: str


class BrandKitLogoRead(BaseModel):
    id: UUID
    file_id: UUID
    revision_id: UUID
    file_name: str
    variant: LogoVariant
    shape: LogoShape
    # False when the File has a newer revision than the one the kit pins.
    is_latest: bool


class BrandKitRead(BaseModel):
    id: UUID
    scope: ContentScope
    name: str
    status: BrandKitStatus
    colours: list[BrandColour]
    fonts: list[BrandFont]
    voice: BrandVoice
    rules: BrandRules
    imagery: str
    logos: list[BrandKitLogoRead]
    guide_logos: list[BrandGuideLogo]
    source_file: BrandKitFileRead | None
    extraction_status: ExtractionStatus | None
    extraction_error: str | None
    can_edit: bool
    created_at: datetime
    updated_at: datetime


class BrandKitListResponse(BaseModel):
    # The deployment's master kit, once a super admin confirms it.
    master: BrandKitRead | None
    kits: list[BrandKitRead]
