# apps/api/integrations/google_drive/tools/__init__.py

"""Google Drive tool definitions."""

from ..sheets.tools import TOOL_DEFINITIONS as SHEETS_TOOL_DEFINITIONS
from .copy_file import DEFINITION as COPY_FILE
from .create_file import DEFINITION as CREATE_FILE
from .get_file import DEFINITION as GET_FILE
from .list_folder import DEFINITION as LIST_FOLDER
from .list_recent_files import DEFINITION as LIST_RECENT_FILES
from .read_file import DEFINITION as READ_FILE
from .save_to_files import DEFINITION as SAVE_TO_FILES
from .search_files import DEFINITION as SEARCH_FILES

TOOL_DEFINITIONS = (
    SEARCH_FILES,
    LIST_FOLDER,
    LIST_RECENT_FILES,
    GET_FILE,
    READ_FILE,
    SAVE_TO_FILES,
    CREATE_FILE,
    COPY_FILE,
    *SHEETS_TOOL_DEFINITIONS,
)
