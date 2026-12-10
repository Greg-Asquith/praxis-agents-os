# apps/api/integrations/icloud_mail/tools/__init__.py

"""iCloud Mail runtime-tool contributions."""

from .create_draft import DEFINITION as CREATE_DRAFT_DEFINITION
from .edit_draft import DEFINITION as EDIT_DRAFT_DEFINITION
from .list_folders import DEFINITION as LIST_FOLDERS_DEFINITION
from .read_message import DEFINITION as READ_MESSAGE_DEFINITION
from .reply_to_message import DEFINITION as REPLY_TO_MESSAGE_DEFINITION
from .search_messages import DEFINITION as SEARCH_MESSAGES_DEFINITION
from .send_message import DEFINITION as SEND_MESSAGE_DEFINITION

TOOL_DEFINITIONS = (
    SEARCH_MESSAGES_DEFINITION,
    READ_MESSAGE_DEFINITION,
    LIST_FOLDERS_DEFINITION,
    SEND_MESSAGE_DEFINITION,
    REPLY_TO_MESSAGE_DEFINITION,
    CREATE_DRAFT_DEFINITION,
    EDIT_DRAFT_DEFINITION,
)

__all__ = ["TOOL_DEFINITIONS"]
