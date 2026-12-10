# apps/api/integrations/icloud_calendar/tools/__init__.py

"""iCloud Calendar runtime-tool contributions."""

from .list_events import DEFINITION as LIST_EVENTS_DEFINITION
from .read_event import DEFINITION as READ_EVENT_DEFINITION

TOOL_DEFINITIONS = (LIST_EVENTS_DEFINITION, READ_EVENT_DEFINITION)

__all__ = ["TOOL_DEFINITIONS"]
