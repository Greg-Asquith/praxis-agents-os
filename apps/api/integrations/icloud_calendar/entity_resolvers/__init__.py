# apps/api/integrations/icloud_calendar/entity_resolvers/__init__.py

"""iCloud Calendar entity resolvers."""

from .calendar import ICLOUD_CALENDAR_RESOLVER
from .event import ICLOUD_EVENT_RESOLVER

__all__ = ["ICLOUD_CALENDAR_RESOLVER", "ICLOUD_EVENT_RESOLVER"]
