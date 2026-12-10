# apps/api/services/integrations/write_inputs.py

"""Text and time checks that strict integration write inputs share."""

from collections.abc import Callable

from pydantic import AfterValidator
from pydantic_ai import ModelRetry

from services.integrations.local_time import parse_local_datetime


def model_input[T](parse: Callable[[], T]) -> T:
    """Returns the parsed input, turning a validation message into a model retry."""
    try:
        return parse()
    except ValueError as exc:
        raise ModelRetry(str(exc)) from None


def validate_text(value: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Enter valid Unicode text.") from None
    if any(ord(char) < 32 and char not in "\n\r\t" for char in value):
        raise ValueError("Text cannot contain control characters.")
    return value


def validate_single_line(value: str) -> str:
    validate_text(value)
    if any(char in value for char in "\n\r\t"):
        raise ValueError("Enter a single line of text.")
    return value


def local_datetime(field: str) -> AfterValidator:
    """Returns a validator that normalises one zone-less date and time to whole seconds."""

    def validate(value: str) -> str:
        return parse_local_datetime(value, field=field).isoformat(timespec="seconds")

    return AfterValidator(validate)


def check_event_times(start: str, end: str, *, max_days: int, is_all_day: bool = False) -> None:
    """Checks an event's order, length, and all-day form.

    Raises:
        ValueError: If the event is reversed, too long, or all day without midnight times.
    """
    start_at = parse_local_datetime(start, field="start")
    end_at = parse_local_datetime(end, field="end")
    if end_at <= start_at:
        raise ValueError("end must be after start.")
    if (end_at - start_at).days > max_days:
        raise ValueError(f"An event can last at most {max_days} days.")
    if is_all_day and (
        start_at.time() != end_at.time() or start_at.time().isoformat() != "00:00:00"
    ):
        raise ValueError(
            "An all-day event starts and ends at midnight, such as 2026-11-16T00:00:00."
        )
