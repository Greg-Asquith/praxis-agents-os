# apps/api/tests/services/secrets/test_cloud_providers.py

"""Cloud secret providers honor the common versioned-reference contract."""

from types import SimpleNamespace

import pytest

from core.exceptions.integration import IntegrationCredentialUnavailableError
from services.secrets.domain import SecretReference
from services.secrets.providers.aws_secrets_manager import AwsSecretsManagerProvider
from services.secrets.providers.azure_key_vault import AzureKeyVaultProvider
from services.secrets.providers.gcp_secret_manager import GcpSecretManagerProvider
from services.secrets.utils import cloud_secret_id

pytestmark = pytest.mark.asyncio


class _GcpClient:
    def access_secret_version(self, *, request):
        assert request["name"].endswith("/versions/latest")
        return SimpleNamespace(payload=SimpleNamespace(data=b"gcp-value"))

    def get_secret(self, *, request):
        return SimpleNamespace(name=request["name"])

    def add_secret_version(self, *, request):
        assert request["payload"]["data"] == b"new-value"
        return SimpleNamespace(name=f"{request['parent']}/versions/7")


class _AzureClient:
    def get_secret(self, name, version):
        assert (name, version) == (cloud_secret_id("path/name"), None)
        return SimpleNamespace(value="azure-value")

    def set_secret(self, name, value):
        assert (name, value) == (cloud_secret_id("path/name"), "new-value")
        return SimpleNamespace(properties=SimpleNamespace(version="8"))


class _AwsClient:
    def get_secret_value(self, **request):
        assert request == {"SecretId": "path/name", "VersionStage": "AWSCURRENT"}
        return {"SecretString": "aws-value"}

    def put_secret_value(self, **request):
        assert request == {"SecretId": "path/name", "SecretString": "new-value"}
        return {"VersionId": "9"}


@pytest.mark.parametrize(
    ("provider", "reference", "expected", "version"),
    [
        (
            GcpSecretManagerProvider(project_id="project", client=_GcpClient()),
            SecretReference(provider="gcp_secret_manager", name="path/name", version="latest"),
            "gcp-value",
            "7",
        ),
        (
            AzureKeyVaultProvider(vault_url="https://vault.example", client=_AzureClient()),
            SecretReference(provider="azure_key_vault", name="path/name", version="latest"),
            "azure-value",
            "8",
        ),
        (
            AwsSecretsManagerProvider(region="eu-west-2", client=_AwsClient()),
            SecretReference(provider="aws_secrets_manager", name="path/name", version="latest"),
            "aws-value",
            "9",
        ),
    ],
)
async def test_cloud_provider_resolve_and_write(provider, reference, expected, version) -> None:
    assert await provider.resolve_secret(reference) == expected
    written = await provider.write_secret(reference.name, "new-value")
    assert written.provider == provider.provider_key
    assert written.name == reference.name
    assert written.version == version


class _UnavailableClient:
    def __getattr__(self, name):
        def unavailable(*args, **kwargs):
            raise RuntimeError("provider unavailable")

        return unavailable


@pytest.mark.parametrize(
    "provider",
    [
        GcpSecretManagerProvider(project_id="project", client=_UnavailableClient()),
        AzureKeyVaultProvider(vault_url="https://vault.example", client=_UnavailableClient()),
        AwsSecretsManagerProvider(region="eu-west-2", client=_UnavailableClient()),
    ],
)
async def test_cloud_resolution_failures_are_operational(provider) -> None:
    with pytest.raises(IntegrationCredentialUnavailableError):
        await provider.resolve_secret(
            SecretReference(provider=provider.provider_key, name="path/name", version="latest")
        )


class _RecordingClient:
    def __init__(self, **responses):
        self.calls: list[tuple[str, tuple, dict]] = []
        self._responses = responses

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return self._responses.get(name)

        return record


async def test_cloud_providers_put_one_replaced_version_beyond_use() -> None:
    gcp_client = _RecordingClient()
    gcp = GcpSecretManagerProvider(project_id="project", client=gcp_client)
    assert await gcp.destroy_secret_version(
        SecretReference(provider="gcp_secret_manager", name="path/name", version="3")
    )
    assert gcp_client.calls == [
        (
            "destroy_secret_version",
            (),
            {
                "request": {
                    "name": f"projects/project/secrets/{cloud_secret_id('path/name')}/versions/3"
                }
            },
        )
    ]

    azure_client = _RecordingClient()
    azure = AzureKeyVaultProvider(vault_url="https://vault.example", client=azure_client)
    assert await azure.destroy_secret_version(
        SecretReference(provider="azure_key_vault", name="path/name", version="v3")
    )
    assert azure_client.calls == [
        ("update_secret_properties", (cloud_secret_id("path/name"), "v3"), {"enabled": False})
    ]

    aws_client = _RecordingClient(
        describe_secret={"VersionIdsToStages": {"old": ["AWSPREVIOUS"], "new": ["AWSCURRENT"]}}
    )
    aws = AwsSecretsManagerProvider(region="eu-west-2", client=aws_client)
    assert await aws.destroy_secret_version(
        SecretReference(provider="aws_secrets_manager", name="path/name", version="old")
    )
    assert not await aws.destroy_secret_version(
        SecretReference(provider="aws_secrets_manager", name="path/name", version="new")
    )
    assert [call for call in aws_client.calls if call[0] == "update_secret_version_stage"] == [
        (
            "update_secret_version_stage",
            (),
            {"SecretId": "path/name", "VersionStage": "AWSPREVIOUS", "RemoveFromVersionId": "old"},
        )
    ]
