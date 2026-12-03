# apps/api/integrations/microsoft_teams/tools/__init__.py

from .find_in_transcript import DEFINITION as FIND_IN_TRANSCRIPT
from .get_attendance import DEFINITION as GET_ATTENDANCE
from .list_meetings import DEFINITION as LIST_MEETINGS
from .read_transcript import DEFINITION as READ_TRANSCRIPT

TOOL_DEFINITIONS = (LIST_MEETINGS, READ_TRANSCRIPT, FIND_IN_TRANSCRIPT, GET_ATTENDANCE)
