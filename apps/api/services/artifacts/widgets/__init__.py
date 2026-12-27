# apps/api/services/artifacts/widgets/__init__.py

"""Checks and serving for widgets and for Artifacts that use the kit.

Import every other module by its path: several need the Artifact services, which need these.
"""

from services.artifacts.widgets.render_widget_document import render_widget_document
from services.artifacts.widgets.validate_widget_content import validate_widget_content

__all__ = ["render_widget_document", "validate_widget_content"]
