# apps/api/integrations/google_ads/tools/utils/planning.py

"""Which account a Keyword Planner tool runs in, and the places it asks Google about."""

from collections.abc import Collection, Mapping, Sequence

from pydantic_ai import ModelRetry, RunContext

from services.agents.runtime.context import RuntimeDeps
from services.integrations.context.domain import ResolvedContextEntry

from ...client import GoogleAdsClient
from ...operations.search_targeting import read_languages, read_locations
from .bindings import active_google_ads_entries


def planning_entry(
    ctx: RunContext[RuntimeDeps], customer_ids: Collection[str], *, what: str
) -> ResolvedContextEntry:
    """Picks the account the references name, or else the first selected client account, whose
    currency prices the bids.

    Args:
        what: The referenced objects in words, such as "ad groups", for the refusals.
    """
    entries = active_google_ads_entries(ctx)
    if len(customer_ids) > 1:
        raise ModelRetry(f"Pass {what} from one Google Ads account.")
    match = [entry for entry in entries if not customer_ids or entry.external_id in customer_ids]
    if not match:
        raise ModelRetry(f"The Google Ads account of those {what} isn't in the selected context.")
    # Keyword Planner runs in an account that serves ads, so a manager account comes last.
    return next(
        (entry for entry in match if not entry.permissions_metadata.get("manager")), match[0]
    )


async def read_place_names(
    client: GoogleAdsClient,
    routing: Mapping[str, str],
    locations: Sequence[str],
    languages: Sequence[str],
) -> tuple[dict[str, str], dict[str, str]]:
    """Returns the name of each location and each language by key, refusing a key Google lacks."""
    found = await read_locations(client, **routing, keys=locations) if locations else {}
    _refuse_unknown("location", [key for key in locations if key not in found])
    known = (
        {option.key: option.name for option in await read_languages(client, **routing)}
        if languages
        else {}
    )
    _refuse_unknown("language", [key for key in languages if key not in known])
    return {key: found[key].name for key in locations}, {key: known[key] for key in languages}


def _refuse_unknown(kind: str, missing: Sequence[str]) -> None:
    if missing:
        raise ModelRetry(
            f"Unknown {kind} keys: {', '.join(missing)}. Find keys with "
            "google_ads_search_targeting."
        )
