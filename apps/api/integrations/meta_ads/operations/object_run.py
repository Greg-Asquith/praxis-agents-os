# apps/api/integrations/meta_ads/operations/object_run.py

"""What creating one campaign or ad set proved: one send, a read-back, and its ledger."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any, ClassVar, Literal

from core.exceptions.integration import IntegrationError

from ..client import MetaAdsClient
from ..money import minor_to_amount
from ..tools.schemas.objects import MetaAdsObject
from .ad_rows import ad_effect
from .create_objects import MetaAdsCreateEdge, MetaCreateLookup, MetaCreateResult, create_object
from .list_objects import read_objects_by_id
from .mutations import (
    MetaAdsMutationEffect,
    MetaAdsMutationLedger,
    MetaAdsMutationParent,
    freeze_fields,
)

# Body keys whose value Meta reads back as the same text.
_TEXT_FIELDS = (
    ("objective", "objective", "objective"),
    ("optimization_goal", "optimization_goal", "goal"),
    ("bid_strategy", "bid_strategy", "bid strategy"),
)
# Body keys in minor units, the object field Meta reads them back as, and a label.
_MONEY_FIELDS = (
    ("spend_cap", "spend_limit", "spending limit"),
    ("bid_amount", "bid_amount", "bid"),
    ("daily_min_spend_target", "min_daily_spend", "daily minimum spend"),
    ("daily_spend_cap", "max_daily_spend", "daily spend cap"),
)


@dataclass
class ObjectRun:
    """What the one create proved."""

    fields: dict[str, str]
    outcome: MetaCreateResult | None = None
    # Set once the create has been handed to Meta, so an interruption is unverified.
    sending: bool = False
    skip_code: str | None = None
    skip_message: str | None = None
    read: dict[str, Any] | None = None
    created: MetaAdsObject | None = None
    # Approved settings the read-back shows differently, so the object needs a fresh review.
    differences: tuple[str, ...] = ()

    action: ClassVar[str]
    edge: ClassVar[MetaAdsCreateEdge]
    object_type: ClassVar[Literal["campaign", "adset"]]
    noun: ClassVar[str]
    key: ClassVar[str]

    @property
    def enabled(self) -> frozenset[str]:
        return frozenset()

    def ledger(self) -> MetaAdsMutationLedger:
        return MetaAdsMutationLedger(
            action=self.action,
            parents=(
                MetaAdsMutationParent(
                    identity=(("key", self.key),), decision="submit", effects=(object_effect(self),)
                ),
            ),
        )


def object_effect(run: ObjectRun) -> MetaAdsMutationEffect:
    """The ledger effect, naming any approved setting Meta shows differently."""
    effect = ad_effect(run)
    if not run.differences or effect.outcome != "applied":
        return effect
    return replace(effect, fields=freeze_fields({**dict(effect.fields), "settings_differ": "true"}))


def settings_differences(
    body: Mapping[str, str], created: MetaAdsObject, currency: str
) -> tuple[str, ...]:
    """Names each setting the create sent that Meta reads back differently, in plain words."""
    # Meta may leave the bid strategy off a campaign whose ad sets hold the budgets.
    own_budget = "daily_budget" in body or "lifetime_budget" in body
    differences = [
        f"{label} {shown or 'none'}, not {body[key]}"
        for key, attribute, label in _TEXT_FIELDS
        if key in body
        and (shown := getattr(created, attribute)) != body[key]
        and (shown is not None or key != "bid_strategy" or own_budget)
    ]
    if budget := _budget_difference(body, created, currency):
        differences.append(budget)
    for key, attribute, label in _MONEY_FIELDS:
        if key not in body:
            continue
        approved = minor_to_amount(body[key], currency)
        shown = getattr(created, attribute)
        if shown is None or Decimal(shown) != approved:
            differences.append(
                f"{label} {_money(shown, currency)}, not {_money(approved, currency)}"
            )
    return tuple(differences)


def _budget_difference(
    body: Mapping[str, str], created: MetaAdsObject, currency: str
) -> str | None:
    """Compares the object's own budget; an ad set under a campaign budget has none."""
    own = created.budget if created.budget and created.budget.kind != "campaign" else None
    shown = (own.kind, Decimal(own.amount)) if own and own.amount is not None else None
    approved = next(
        (
            (kind, minor_to_amount(body[f"{kind}_budget"], currency))
            for kind in ("daily", "lifetime")
            if f"{kind}_budget" in body
        ),
        None,
    )
    if shown == approved:
        return None
    labels = [
        f"{_money(budget[1], currency)} {budget[0]}" if budget else "none"
        for budget in (shown, approved)
    ]
    return f"budget {labels[0]}, not {labels[1]}"


def _money(amount: str | Decimal | None, currency: str) -> str:
    return f"{format(Decimal(amount), 'f')} {currency}" if amount is not None else "none"


async def create_and_read_back[Run: ObjectRun](
    client: MetaAdsClient,
    run: Run,
    *,
    account_id: str,
    currency: str,
    body: Mapping[str, str],
    operation: str,
    lookup: MetaCreateLookup,
) -> Run:
    """Sends the create once, then reads the object back; a lost reply is unverified.

    The read-back is compared with `body`, so a setting Meta changed is named.
    """
    try:
        run.sending = True
        run.outcome = await create_object(
            client,
            account_id=account_id,
            edge=run.edge,
            data=body,
            operation=operation,
            lookup=lookup,
        )
        if (created_id := run.outcome.object_id) and run.outcome.status == "applied":
            await _read_back(client, account_id, currency, created_id, run)
            if run.created is not None:
                run.differences = settings_differences(body, run.created, currency)
    except (asyncio.CancelledError, Exception) as exc:
        # Unverified once the create was sent.
        exc.ledger = run.ledger()
        raise
    return run


async def _read_back(
    client: MetaAdsClient, account_id: str, currency: str, object_id: str, run: ObjectRun
) -> None:
    try:
        found = await read_objects_by_id(
            client,
            account_id=account_id,
            object_type=run.object_type,
            object_ids=[object_id],
            currency=currency,
        )
    except IntegrationError:
        return
    if item := found.get(object_id):
        run.created = item
        run.read = {"effective_status": item.effective_status}


def readback_message(run: ObjectRun) -> str | None:
    effect = ad_effect(run)
    if effect.outcome == "applied" and run.read is None:
        return f"Meta Ads created this {run.noun}, but it couldn't be read back."
    if effect.outcome == "applied" and run.differences:
        return (
            f"Meta shows this {run.noun} differently from the approval: "
            f"{'; '.join(run.differences)}. Review it in Ads Manager before turning it on."
        )[:1000]
    return effect.message


def verified(run: ObjectRun) -> bool:
    """Whether Meta shows the object created with the settings that were approved."""
    return ad_effect(run).outcome == "applied" and run.created is not None and not run.differences
