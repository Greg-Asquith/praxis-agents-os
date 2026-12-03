# apps/api/integrations/microsoft_teams/tools/__init__.py

from .find_in_transcript import DEFINITION as FIND_IN_TRANSCRIPT
from .list_meetings import DEFINITION as LIST_MEETINGS
from .read_transcript import DEFINITION as READ_TRANSCRIPT

TOOL_DEFINITIONS = (LIST_MEETINGS, READ_TRANSCRIPT, FIND_IN_TRANSCRIPT)
