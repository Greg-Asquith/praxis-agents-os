# apps/api/integrations/google_drive/sheets/tools/__init__.py

"""Google Sheets tool definitions."""

from .get_spreadsheet import DEFINITION as GET_SPREADSHEET
from .read_range import DEFINITION as READ_RANGE

TOOL_DEFINITIONS = (GET_SPREADSHEET, READ_RANGE)
