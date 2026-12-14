# apps/api/services/agents/vendor_confirmation.py

"""Saved state for a vendor's confirmation form, which suspends a run like an approval."""

from collections.abc import Mapping
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

VENDOR_CONFIRMATION_KIND = "vendor_confirmation"
VENDOR_CONFIRMATION_STATE_KEY = "vendor_confirmation"
VENDOR_CONFIRMATION_ANSWER_KEY = "vendor_confirmation_answer"
MAX_VENDOR_CONFIRMATION_CHOICES = 8
MAX_VENDOR_CONFIRMATION_MESSAGE_LENGTH = 4_000
MAX_VENDOR_REQUEST_STATE_LENGTH = 8_192


class VendorConfirmationChoice(BaseModel):
    """One answer the vendor's form offers, such as Google's `ALLOW_ONCE`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
    label: str = Field(min_length=1, max_length=120)
    declines: bool = False
    saves_approval: bool = False


class VendorConfirmationState(BaseModel):
    """The form, the vendor's opaque state, and the exact arguments the form is bound to."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1] = 1
    provider_key: str = Field(min_length=1, max_length=100)
    vendor_name: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=300)
    message: str = Field(max_length=MAX_VENDOR_CONFIRMATION_MESSAGE_LENGTH)
    input_key: str = Field(min_length=1, max_length=128)
    field_name: str = Field(min_length=1, max_length=128)
    choices: tuple[VendorConfirmationChoice, ...] = Field(
        min_length=1, max_length=MAX_VENDOR_CONFIRMATION_CHOICES
    )
    request_state: str = Field(min_length=1, max_length=MAX_VENDOR_REQUEST_STATE_LENGTH)
    arguments: dict[str, Any]
    answerer_user_id: UUID

    @model_validator(mode="after")
    def validate_choices(self) -> Self:
        values = [choice.value for choice in self.choices]
        if len(set(values)) != len(values):
            raise ValueError("Vendor confirmation choices must be unique")
        if all(choice.declines for choice in self.choices):
            raise ValueError("A vendor confirmation needs at least one choice that allows")
        return self


class VendorConfirmationAnswer(BaseModel):
    """The person's allowing choice, carried to the resumed tool with the saved state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: VendorConfirmationState
    choice: str = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_choice(self) -> Self:
        offered = {choice.value: choice for choice in self.state.choices}
        selected = offered.get(self.choice)
        if selected is None or selected.declines:
            raise ValueError("The answer isn't an allowing choice the form offered")
        return self


def saved_vendor_confirmation(metadata: Mapping[str, Any]) -> VendorConfirmationState | None:
    """The saved form on an approval's metadata; `ValueError` when the saved form is malformed."""
    if metadata.get("kind") != VENDOR_CONFIRMATION_KIND:
        return None
    return VendorConfirmationState.model_validate(metadata.get(VENDOR_CONFIRMATION_STATE_KEY))
