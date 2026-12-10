# apps/api/integrations/icloud_mail/tools/__init__.py

"""iCloud Mail runtime-tool contributions."""

from .list_folders import DEFINITION as LIST_FOLDERS_DEFINITION
from .read_message import DEFINITION as READ_MESSAGE_DEFINITION
from .search_messages import DEFINITION as SEARCH_MESSAGES_DEFINITION

TOOL_DEFINITIONS = (
    SEARCH_MESSAGES_DEFINITION,
    READ_MESSAGE_DEFINITION,
    LIST_FOLDERS_DEFINITION,
)

__all__ = ["TOOL_DEFINITIONS"]
