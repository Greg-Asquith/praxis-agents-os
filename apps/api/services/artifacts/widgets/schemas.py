# apps/api/services/artifacts/widgets/schemas.py

"""Settings stored with each widget revision."""

import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from models.artifacts import ArtifactRevision

logger = logging.getLogger(__name__)

WidgetSize = Literal["small", "wide", "large"]


class WidgetSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    size: WidgetSize


def read_widget_settings(revision: ArtifactRevision) -> WidgetSettings | None:
    """Returns the stored settings, or None when there are none or they can't be read."""
    if revision.live_settings is None:
        return None
    try:
        return WidgetSettings.model_validate(revision.live_settings)
    except ValidationError:
        # One bad row must not fail a whole list or page.
        logger.warning("Unreadable widget settings on artifact revision %s", revision.id)
        return None
