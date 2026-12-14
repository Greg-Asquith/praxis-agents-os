# apps/api/integrations/meta_ads/operations/update_status.py

"""Turn campaigns, ad sets, and ads on or off, then read each one back."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from ..client import MetaAdsClient
from ..tools.schemas.objects import MetaAdsObject, MetaAdsObjectType
from .list_objects import read_objects_by_id
from .mutations import (
    MetaAdsMutationEffect,
    MetaAdsMutationLedger,
    MetaAdsMutationParent,
    freeze_fields,
    not_dispatched_parent,
    read_back,
    send_change,
    skipped_parent,
    submitted_parent,
)

type MetaAdsRequestedStatus = Literal["ACTIVE", "PAUSED"]

_OPERATION = "update_status"
_OBJECT_TYPES: tuple[MetaAdsObjectType, ...] = ("campaign", "adset", "ad")
_NOT_CONFIRMED = "Meta Ads accepted the change, but the object still shows a different status."
_READBACK_FAILED = "Meta Ads accepted the change, but the object couldn't be read back."
CHILD_NOT_CONFIRMED = "CHILD_NOT_CONFIRMED"
_CHILD_NOT_CONFIRMED = (
    "Not turned on, because something under it in this change wasn't confirmed on. "
    "Check it in Ads Manager first."
)


@dataclass(frozen=True, slots=True)
class MetaAdsStatusTarget:
    """One object to change, with its live state and its parents' status before the change."""

    object_type: MetaAdsObjectType
    before: MetaAdsObject
    campaign_status: str | None = None
    adset_status: str | None = None

    @property
    def object_id(self) -> str:
        return self.before.id


async def read_status_targets(
    client: MetaAdsClient,
    *,
    account_id: str,
    currency: str,
    object_ids: dict[MetaAdsObjectType, Sequence[str]],
) -> tuple[list[MetaAdsStatusTarget], list[str]]:
    """Reads each requested object and its parents through the account's own edges.

    Returns:
        The targets in campaign, ad set, then ad order, and the requested IDs the
        account doesn't list.
    """
    ads = await _read(client, account_id, currency, "ad", object_ids.get("ad", ()))
    adset_ids = {*object_ids.get("adset", ()), *(ad.adset_id for ad in ads.values())}
    adsets = await _read(client, account_id, currency, "adset", adset_ids)
    campaign_ids = {
        *object_ids.get("campaign", ()),
        *(item.campaign_id for item in (*adsets.values(), *ads.values())),
    }
    campaigns = await _read(client, account_id, currency, "campaign", campaign_ids)
    found = {"campaign": campaigns, "adset": adsets, "ad": ads}

    targets: list[MetaAdsStatusTarget] = []
    missing: list[str] = []
    for object_type in _OBJECT_TYPES:
        for object_id in sorted(set(object_ids.get(object_type, ()))):
            item = found[object_type].get(object_id)
            if item is None:
                missing.append(object_id)
                continue
            campaign = campaigns.get(item.campaign_id or "")
            adset = adsets.get(item.adset_id or "")
            targets.append(
                MetaAdsStatusTarget(
                    object_type=object_type,
                    before=item,
                    campaign_status=campaign.status if campaign else None,
                    adset_status=adset.status if adset else None,
                )
            )
    return targets, missing


async def update_status(
    client: MetaAdsClient,
    *,
    account_id: str,
    currency: str,
    targets: Sequence[MetaAdsStatusTarget],
    status: MetaAdsRequestedStatus,
) -> tuple[MetaAdsMutationLedger, dict[str, MetaAdsObject | None]]:
    """Sends one status change per object and verifies each accepted change by reading it back.

    Turning off sends every change, campaigns first, so spending stops sooner, and one
    failed pause never holds back another. Turning on goes ads, then ad sets, then
    campaigns, reading each level back before the next, and holds a parent when a child
    in the same change wasn't confirmed on. Objects already at the requested status are
    skipped. A change Meta accepted is applied only when the read-back shows the status.

    Returns:
        The ledger, and the state read after the change for skipped objects whose
        campaign or ad set was sent a change, or None where that read failed.

    Raises:
        asyncio.CancelledError: With a `ledger` attribute that marks the change in
            flight and any unread accepted change unverified, and later changes as not sent.
    """
    fields = {"requested_status": status}
    parents: dict[str, MetaAdsMutationParent] = {}
    after: dict[str, MetaAdsObject] = {}
    batches = _batches(targets, status)
    for position, batch in enumerate(batches):
        accepted: list[MetaAdsStatusTarget] = []
        later = [item for rest in batches[position + 1 :] for item in rest]
        for index, target in enumerate(batch):
            if target.before.status == status:
                parents[target.object_id] = skipped_parent(target.object_id)
                continue
            if status == "ACTIVE" and _has_unconfirmed_child(target, targets, parents):
                parents[target.object_id] = _held_parent(target.object_id, fields)
                continue
            try:
                effect = await send_change(
                    client,
                    account_id=account_id,
                    object_id=target.object_id,
                    data={"status": status},
                    fields=fields,
                    operation=_OPERATION,
                )
            except asyncio.CancelledError as exc:
                parents[target.object_id] = submitted_parent(
                    target.object_id, MetaAdsMutationEffect.from_error(fields, exc)
                )
                for pending in (*batch[index + 1 :], *later):
                    parents[pending.object_id] = not_dispatched_parent(pending.object_id, fields)
                _settle(parents, accepted, after, exc, status)
                exc.ledger = _ledger(targets, parents)
                raise
            if effect is None:
                accepted.append(target)
            else:
                parents[target.object_id] = submitted_parent(target.object_id, effect)
        try:
            readback_error = await read_back(
                client,
                account_id=account_id,
                currency=currency,
                object_ids=_ids_by_type(accepted),
                after=after,
            )
        except asyncio.CancelledError as exc:
            for pending in later:
                parents[pending.object_id] = not_dispatched_parent(pending.object_id, fields)
            _settle(parents, accepted, after, exc, status)
            exc.ledger = _ledger(targets, parents)
            raise
        _settle(parents, accepted, after, readback_error, status)

    stale = _skipped_below_changes(targets, parents)
    try:
        await read_back(
            client,
            account_id=account_id,
            currency=currency,
            object_ids=_ids_by_type(stale),
            after=after,
        )
    except asyncio.CancelledError as exc:
        exc.ledger = _ledger(targets, parents)
        raise
    return _ledger(targets, parents), {
        target.object_id: after.get(target.object_id) for target in stale
    }


def _batches(
    targets: Sequence[MetaAdsStatusTarget], status: MetaAdsRequestedStatus
) -> list[list[MetaAdsStatusTarget]]:
    """Turning off is one batch, campaigns first; turning on is one batch per level, ads first."""
    if status == "PAUSED":
        return [sorted(targets, key=lambda target: _OBJECT_TYPES.index(target.object_type))]
    levels = [
        [target for target in targets if target.object_type == object_type]
        for object_type in reversed(_OBJECT_TYPES)
    ]
    return [level for level in levels if level]


def _has_unconfirmed_child(
    target: MetaAdsStatusTarget,
    targets: Sequence[MetaAdsStatusTarget],
    parents: Mapping[str, MetaAdsMutationParent],
) -> bool:
    """Whether a child in this change isn't confirmed on, so turning this on could start it unseen."""
    children = (
        item
        for item in targets
        if item.object_type != target.object_type
        and target.object_id in (item.before.campaign_id, item.before.adset_id)
    )
    return any(
        (parent := parents.get(child.object_id)) is None
        or parent.outcome not in ("applied", "skipped")
        for child in children
    )


def _held_parent(object_id: str, fields: Mapping[str, str]) -> MetaAdsMutationParent:
    return submitted_parent(
        object_id,
        MetaAdsMutationEffect(
            fields=freeze_fields(fields),
            outcome="failed",
            error_code=CHILD_NOT_CONFIRMED,
            message=_CHILD_NOT_CONFIRMED,
        ),
    )


def _ids_by_type(
    targets: Sequence[MetaAdsStatusTarget],
) -> dict[MetaAdsObjectType, list[str]]:
    return {
        object_type: [target.object_id for target in targets if target.object_type == object_type]
        for object_type in _OBJECT_TYPES
    }


def _skipped_below_changes(
    targets: Sequence[MetaAdsStatusTarget], parents: Mapping[str, MetaAdsMutationParent]
) -> list[MetaAdsStatusTarget]:
    """Skipped objects whose delivery status may have moved with a parent's change."""
    sent = {
        object_id
        for object_id, parent in parents.items()
        if parent.decision == "submit" and parent.outcome in ("applied", "unverified")
    }
    return [
        target
        for target in targets
        if parents[target.object_id].decision == "skipped"
        and {target.before.campaign_id, target.before.adset_id} & sent
    ]


def _settle(
    parents: dict[str, MetaAdsMutationParent],
    accepted: Sequence[MetaAdsStatusTarget],
    after: Mapping[str, MetaAdsObject],
    readback_error: BaseException | None,
    status: MetaAdsRequestedStatus,
) -> None:
    for target in accepted:
        parents[target.object_id] = submitted_parent(
            target.object_id, _verified_effect(after.get(target.object_id), status, readback_error)
        )


def _ledger(
    targets: Sequence[MetaAdsStatusTarget], parents: Mapping[str, MetaAdsMutationParent]
) -> MetaAdsMutationLedger:
    return MetaAdsMutationLedger(
        action=_OPERATION, parents=tuple(parents[target.object_id] for target in targets)
    )


def _verified_effect(
    after: MetaAdsObject | None,
    status: MetaAdsRequestedStatus,
    readback_error: BaseException | None,
) -> MetaAdsMutationEffect:
    fields = {"requested_status": status}
    if after is not None:
        # Keep what Meta returned even when it disagrees, so the row shows the real state.
        fields["status"] = after.status
        if after.effective_status:
            fields["effective_status"] = after.effective_status
    if after is not None and after.status == status:
        return MetaAdsMutationEffect(
            fields=freeze_fields(fields), outcome="applied", external_ref=after.id
        )
    readback_failed = after is None and readback_error is not None
    return MetaAdsMutationEffect(
        fields=freeze_fields(fields),
        outcome="unverified",
        error_code="READBACK_FAILED" if readback_failed else "STATUS_NOT_CONFIRMED",
        message=_READBACK_FAILED if readback_failed else _NOT_CONFIRMED,
    )


async def _read(
    client: MetaAdsClient,
    account_id: str,
    currency: str,
    object_type: MetaAdsObjectType,
    ids: Sequence[str | None] | set[str | None],
) -> dict[str, MetaAdsObject]:
    wanted = [item for item in ids if item]
    if not wanted:
        return {}
    return await read_objects_by_id(
        client, account_id=account_id, object_type=object_type, object_ids=wanted, currency=currency
    )
