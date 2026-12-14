# apps/api/services/integrations/mcp/confirmations.py

"""Vendor confirmation forms: parsed strictly, shown to the person, answered on resume."""

import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic_ai import ApprovalRequired, RunContext

from core.exceptions.integration import (
    IntegrationError,
    IntegrationFailureDisposition,
)
from services.agents.runtime.context import RuntimeDeps
from services.agents.vendor_confirmation import (
    MAX_VENDOR_CONFIRMATION_CHOICES,
    MAX_VENDOR_CONFIRMATION_MESSAGE_LENGTH,
    MAX_VENDOR_REQUEST_STATE_LENGTH,
    VENDOR_CONFIRMATION_ANSWER_KEY,
    VENDOR_CONFIRMATION_KIND,
    VENDOR_CONFIRMATION_STATE_KEY,
    VendorConfirmationAnswer,
    VendorConfirmationChoice,
    VendorConfirmationState,
)

from .errors import McpServerRequestRefusedError
from .wire import McpCallResult

_MAX_FORM_KEY_LENGTH = 128
_FORM_FIELD_TYPES = frozenset({"string", "number", "integer", "boolean"})
# The spec forbids asking for secrets in form mode, so a field that looks like one fails the call.
_SECRET_FIELD = re.compile(
    r"pass(word|code|phrase)|secret|token|api[\s_-]?key|credential|card[\s_-]?(number|no\b)|"
    r"credit[\s_-]?card|\bcvv\b|\bcvc\b|\bssn\b|\bpin\b|\botp\b",
    re.IGNORECASE,
)
_MARKDOWN_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
# Without their definitions, reference-style links and images stay plain text.
_MARKDOWN_REFERENCE = re.compile(r"^[ \t]*\[[^\]]+\]:.*$", re.MULTILINE)
_HTML_TAG = re.compile(r"<[^>]*>")


@dataclass(frozen=True)
class VendorConfirmationForm:
    """A single-choice form the vendor wants answered before it runs a tool."""

    title: str
    message: str
    input_key: str
    field_name: str
    choices: tuple[VendorConfirmationChoice, ...]
    request_state: str


class VendorConfirmationRequiredError(IntegrationError):
    """The vendor ran nothing and asked the person to confirm the call first."""

    def __init__(
        self,
        form: VendorConfirmationForm,
        *,
        vendor_name: str,
        arguments: dict[str, Any],
        provider_key: str,
        operation: str,
    ):
        super().__init__(
            "The provider asked the person to confirm this action before it runs.",
            provider_key=provider_key,
            operation=operation,
            failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
            error_code="vendor_confirmation_required",
        )
        self.form = form
        self.vendor_name = vendor_name
        self.arguments = arguments


def parse_confirmation_form(
    result: McpCallResult, *, vendor_name: str, provider_key: str, operation: str
) -> VendorConfirmationForm:
    """Reads one form-mode request from an `input_required` result, refusing anything else."""
    requests = result.input_requests or {}
    if len(requests) != 1 or not result.request_state:
        raise _unshowable(provider_key, operation, "input_required")
    if len(result.request_state) > MAX_VENDOR_REQUEST_STATE_LENGTH:
        raise _unshowable(provider_key, operation, "input_required")
    ((input_key, request),) = requests.items()
    # The key and field name go back to the vendor unchanged, so a long one is refused, not cut.
    if not isinstance(input_key, str) or not 1 <= len(input_key) <= _MAX_FORM_KEY_LENGTH:
        raise _unshowable(provider_key, operation, "input_required")
    if not isinstance(request, Mapping) or request.get("method") != "elicitation/create":
        raise _unshowable(provider_key, operation, "input_required")
    params = request.get("params")
    if not isinstance(params, Mapping) or params.get("mode", "form") != "form":
        raise _unshowable(provider_key, operation, "elicitation_url")
    schema = params.get("requestedSchema")
    field_name, field = _single_choice_field(schema, provider_key=provider_key, operation=operation)
    choices = _choices(field, provider_key=provider_key, operation=operation)
    title = _text(
        _first_text(
            schema.get("title") if isinstance(schema, Mapping) else None,
            params.get("title"),
            field.get("title"),
        )
        or "Confirm This Action",
        300,
    )
    message = params.get("message")
    return VendorConfirmationForm(
        title=_humanise_tool_name(title, vendor_name),
        message=_humanise_tool_name(plain_vendor_markdown(message), vendor_name)
        if isinstance(message, str)
        else "",
        input_key=input_key,
        field_name=field_name,
        choices=choices,
        request_state=result.request_state,
    )


def plain_vendor_markdown(message: str) -> str:
    """Vendor Markdown with links and images reduced to their text, and HTML tags removed."""
    text = _MARKDOWN_IMAGE.sub(r"\1", message)
    text = _MARKDOWN_LINK.sub(r"\1", text)
    text = _MARKDOWN_REFERENCE.sub("", text)
    text = _HTML_TAG.sub("", text)
    # Nested or escaped brackets get past the patterns above, so break any link left.
    text = text.replace("](", "]\\(")
    return text.strip()[:MAX_VENDOR_CONFIRMATION_MESSAGE_LENGTH]


def vendor_confirmation_answer(ctx: RunContext[RuntimeDeps]) -> VendorConfirmationAnswer | None:
    """The person's answer when this call resumes from a vendor confirmation."""
    metadata = ctx.tool_call_metadata
    if not ctx.tool_call_approved or not isinstance(metadata, Mapping):
        return None
    raw = metadata.get(VENDOR_CONFIRMATION_ANSWER_KEY)
    return None if raw is None else VendorConfirmationAnswer.model_validate(raw)


async def with_vendor_confirmation[T](
    ctx: RunContext[RuntimeDeps],
    call: Callable[[VendorConfirmationAnswer | None], Awaitable[T]],
    *,
    answerer_user_id: UUID,
) -> T:
    """Runs `call`, suspending the run for the person's answer when the vendor asks for one.

    `call` passes the answer to `McpClient.call_tool`, which then sends the saved arguments
    with the vendor's state instead of rebuilding them.
    """
    answer = vendor_confirmation_answer(ctx)
    try:
        return await call(answer)
    except VendorConfirmationRequiredError as exc:
        state = VendorConfirmationState(
            provider_key=exc.provider_key or "",
            vendor_name=exc.vendor_name,
            title=exc.form.title,
            message=exc.form.message,
            input_key=exc.form.input_key,
            field_name=exc.form.field_name,
            choices=exc.form.choices,
            request_state=exc.form.request_state,
            arguments=exc.arguments,
            answerer_user_id=answerer_user_id,
        )
        raise ApprovalRequired(
            metadata={
                "kind": VENDOR_CONFIRMATION_KIND,
                VENDOR_CONFIRMATION_STATE_KEY: state.model_dump(mode="json"),
            }
        ) from None


def vendor_confirmation_audit_fields(answer: VendorConfirmationAnswer) -> dict[str, str]:
    """The form and the person's choice, for the wrapper's integration audit intent."""
    label = next(choice.label for choice in answer.state.choices if choice.value == answer.choice)
    return {
        "confirmation_title": answer.state.title,
        "confirmation_message": answer.state.message,
        "confirmation_choice": answer.choice,
        "confirmation_choice_label": label,
    }


def _single_choice_field(
    schema: Any, *, provider_key: str, operation: str
) -> tuple[str, Mapping[str, Any]]:
    if not isinstance(schema, Mapping) or schema.get("type") != "object":
        raise _unshowable(provider_key, operation, "elicitation_form")
    properties = schema.get("properties")
    if not isinstance(properties, Mapping) or not properties:
        raise _unshowable(provider_key, operation, "elicitation_form")
    for name, field in properties.items():
        if not isinstance(field, Mapping) or field.get("type") not in _FORM_FIELD_TYPES:
            raise _unshowable(provider_key, operation, "elicitation_form")
        if _asks_for_secret(str(name), field):
            raise _unshowable(provider_key, operation, "elicitation_secret")
    # Praxis shows one button per choice, so only a form with one choice field is shown.
    if len(properties) != 1:
        raise _unshowable(provider_key, operation, "elicitation_form")
    ((name, field),) = properties.items()
    if (
        field.get("type") != "string"
        or not isinstance(name, str)
        or not 1 <= len(name) <= _MAX_FORM_KEY_LENGTH
    ):
        raise _unshowable(provider_key, operation, "elicitation_form")
    return name, field


def _asks_for_secret(name: str, field: Mapping[str, Any]) -> bool:
    if field.get("format") == "password":
        return True
    texts = (name, field.get("title"), field.get("description"))
    return any(isinstance(text, str) and _SECRET_FIELD.search(text) for text in texts)


def _choices(
    field: Mapping[str, Any], *, provider_key: str, operation: str
) -> tuple[VendorConfirmationChoice, ...]:
    titled = field.get("oneOf")
    if isinstance(titled, list):
        pairs = [
            (option.get("const"), option.get("title") or option.get("const"))
            for option in titled
            if isinstance(option, Mapping)
        ]
        if len(pairs) != len(titled):
            raise _unshowable(provider_key, operation, "elicitation_form")
    else:
        values = field.get("enum")
        names = field.get("enumNames")
        if not isinstance(values, list):
            raise _unshowable(provider_key, operation, "elicitation_form")
        labels = names if isinstance(names, list) and len(names) == len(values) else values
        pairs = list(zip(values, labels, strict=True))
    if not 1 <= len(pairs) <= MAX_VENDOR_CONFIRMATION_CHOICES:
        raise _unshowable(provider_key, operation, "elicitation_form")
    try:
        choices = tuple(
            VendorConfirmationChoice(
                value=value,
                label=_text(label, 120),
                # Google's values: DENY_* refuses; ALLOW_*_ALWAYS saves an approval at Google.
                declines=value.upper().startswith("DENY"),
                saves_approval="ALWAYS" in value.upper(),
            )
            for value, label in pairs
            if isinstance(value, str) and isinstance(label, str)
        )
    except ValueError:
        raise _unshowable(provider_key, operation, "elicitation_form") from None
    if len(choices) != len(pairs) or all(choice.declines for choice in choices):
        raise _unshowable(provider_key, operation, "elicitation_form")
    return choices


def _humanise_tool_name(text: str, vendor_name: str) -> str:
    # Vendors name the tool by its identifier, such as `trash_file`; people read "Trash File".
    readable = " ".join(word.capitalize() for word in re.split(r"[_\-]+", vendor_name) if word)
    pattern = rf"`?(?<![\w-]){re.escape(vendor_name)}(?![\w-])`?"
    return re.sub(pattern, lambda _: readable, text) if readable else text


def _first_text(*values: Any) -> str | None:
    return next((value for value in values if isinstance(value, str) and value.strip()), None)


def _text(value: str, limit: int) -> str:
    return " ".join(_HTML_TAG.sub("", value).split())[:limit] or "Confirm"


def _unshowable(provider_key: str, operation: str, kind: str) -> McpServerRequestRefusedError:
    return McpServerRequestRefusedError(
        "The provider asked for a confirmation Praxis can't show, so the call stopped.",
        request_kind=kind,
        provider_key=provider_key,
        operation=operation,
        failure_disposition=IntegrationFailureDisposition.REJECTED,
    )
