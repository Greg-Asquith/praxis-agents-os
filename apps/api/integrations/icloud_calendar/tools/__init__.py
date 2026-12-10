# apps/api/integrations/icloud_calendar/tools/__init__.py

"""iCloud Calendar runtime-tool contributions."""

from .cancel_event import DEFINITION as CANCEL_EVENT_DEFINITION
from .create_event import DEFINITION as CREATE_EVENT_DEFINITION
from .list_events import DEFINITION as LIST_EVENTS_DEFINITION
from .read_event import DEFINITION as READ_EVENT_DEFINITION
from .update_event import DEFINITION as UPDATE_EVENT_DEFINITION

TOOL_DEFINITIONS = (
    LIST_EVENTS_DEFINITION,
    READ_EVENT_DEFINITION,
    CREATE_EVENT_DEFINITION,
    UPDATE_EVENT_DEFINITION,
    CANCEL_EVENT_DEFINITION,
)

__all__ = ["TOOL_DEFINITIONS"]
