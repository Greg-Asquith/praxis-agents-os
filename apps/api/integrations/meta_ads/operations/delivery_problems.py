# apps/api/integrations/meta_ads/operations/delivery_problems.py

"""Closed table of known delivery problems, each with its explanation and fix."""

from collections.abc import Iterable

from ..tools.schemas.delivery_check import (
    MetaAdsDeliveryProblem,
    MetaAdsDeliveryProblemKind,
    MetaAdsDeliverySeverity,
)

_EDIT_AD = "Change the text, image, or link so the ad meets the policy. Meta then reviews it again."
_PAY = "Pay the balance or add a payment method in Ads Manager's billing settings."
# Severity, explanation, fix, and the Praxis tool that makes the fix when one exists.
_PROBLEMS: dict[
    MetaAdsDeliveryProblemKind, tuple[MetaAdsDeliverySeverity, str, str | None, str | None]
] = {
    "account_disabled": (
        "blocks",
        "Meta has disabled this ad account, so none of its ads deliver.",
        "Request a review from Account Quality in Meta Business Settings.",
        None,
    ),
    "account_unpaid": (
        "blocks",
        "The account has an unpaid balance, so its ads have stopped.",
        _PAY,
        None,
    ),
    "account_grace_period": (
        "limits",
        "A payment is overdue. Ads stop if it stays unpaid.",
        _PAY,
        None,
    ),
    "account_in_review": (
        "blocks",
        "Meta is reviewing the account, so ads may not deliver until the review ends.",
        "Check Account Quality in Meta Business Settings.",
        None,
    ),
    "account_closed": (
        "blocks",
        "The ad account is closed or closing, so none of its ads deliver.",
        None,
        None,
    ),
    "audience_terms": (
        "advice",
        "Meta's custom audience terms aren't accepted on this account, so customer list audiences can't be used.",
        "Someone with access to the account accepts the terms in Ads Manager.",
        None,
    ),
    "failed_check": (
        "blocks",
        "Meta's delivery checks failed.",
        None,
        None,
    ),
    "rejected": (
        "blocks",
        "Meta rejected this ad in review, so it doesn't deliver.",
        _EDIT_AD,
        "meta_ads_update_ads",
    ),
    "rejected_placements": (
        "limits",
        "Meta rejected this ad for some placements, so it delivers only on the others.",
        _EDIT_AD,
        "meta_ads_update_ads",
    ),
    "in_review": (
        "advice",
        "Meta is still reviewing this ad. It starts delivering once approved.",
        None,
        None,
    ),
    "pending_billing": (
        "blocks",
        "This ad is waiting for billing details on the account.",
        _PAY,
        None,
    ),
    "campaign_off": (
        "blocks",
        "This ad set is on, but its campaign is paused.",
        "Turn the campaign on.",
        "meta_ads_update_status",
    ),
    "ad_set_off": (
        "blocks",
        "This ad is on, but its ad set is paused.",
        "Turn the ad set on.",
        "meta_ads_update_status",
    ),
    "learning_limited": (
        "limits",
        "This ad set is learning limited: it isn't getting enough results to finish learning.",
        "Combine similar ad sets, widen the audience, or raise the budget.",
        "meta_ads_update_budgets",
    ),
    "learning": (
        "advice",
        "This ad set is still learning, so results can change. Avoid large edits until it finishes.",
        None,
        None,
    ),
    "meta_issue": (
        "limits",
        "Meta reports a delivery issue.",
        "Open it in Ads Manager for Meta's suggested fix.",
        None,
    ),
}
SEVERITY_ORDER: dict[MetaAdsDeliverySeverity, int] = {"blocks": 0, "limits": 1, "advice": 2}


def delivery_problem(
    kind: MetaAdsDeliveryProblemKind,
    meta_text: Iterable[str] = (),
    *,
    severity: MetaAdsDeliverySeverity | None = None,
) -> MetaAdsDeliveryProblem:
    default, explanation, fix, fix_tool = _PROBLEMS[kind]
    return MetaAdsDeliveryProblem(
        kind=kind,
        severity=severity or default,
        explanation=explanation,
        fix=fix,
        fix_tool=fix_tool,
        meta_text=[text for text in meta_text if text][:5],
    )
