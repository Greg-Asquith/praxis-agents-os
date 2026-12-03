# apps/api/tests/integrations/microsoft_teams/test_microsoft_teams_provider.py

"""Microsoft Teams package discovery coverage."""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).with_name("fixtures")


async def test_microsoft_teams_discovers_one_read_only_account_from_the_profile_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from integrations.microsoft_teams import discover_resources as exported_discovery

    module = __import__(exported_discovery.__module__, fromlist=["MicrosoftGraphClient"])
    profile = json.loads((FIXTURES / "me.json").read_text())
    requested: list[str] = []

    class Client:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def get(self, path: str, **_kwargs):
            requested.append(path)
            return profile

    monkeypatch.setattr(module, "MicrosoftGraphClient", Client)
    resources = await exported_discovery("token")

    # A tenant with transcript access off must still connect, so nothing but the profile is read.
    assert requested == ["/me"]
    assert len(resources) == 1
    resource = resources[0]
    assert resource.resource_type == "teams_account"
    assert resource.external_id == profile["id"]
    assert resource.display_name == "person@example.com"
    assert resource.writable is False
