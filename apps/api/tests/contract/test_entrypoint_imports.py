# apps/api/tests/contract/test_entrypoint_imports.py

"""Clean-process import smoke test for deployed API and worker entrypoints."""

import os
import subprocess
import sys


def test_entrypoints_import_without_assembling_catalogs_then_assemble_idempotently() -> None:
    statement = """
import sys
from main import app
import workers.main
from services.runtime_catalogs import assemble_runtime_catalogs
from services.agents.runtime.entity_references.registry import ENTITY_RESOLVERS
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG
from services.integrations.manifest import PROVIDER_MANIFESTS
from services.jobs.registry import JOB_HANDLERS
from core.settings import settings
assert not ENTITY_RESOLVERS
assert not RUNTIME_TOOL_CATALOG
assert not JOB_HANDLERS
assemble_runtime_catalogs()
first_counts = (len(ENTITY_RESOLVERS), len(RUNTIME_TOOL_CATALOG), len(JOB_HANDLERS))
assemble_runtime_catalogs()
assert first_counts == (len(ENTITY_RESOLVERS), len(RUNTIME_TOOL_CATALOG), len(JOB_HANDLERS))
assert all(first_counts)
# Model provider SDKs load on first use, never during a cold start.
provider_sdks = [name for name in ("anthropic", "google.genai", "ollama", "openai") if name in sys.modules]
assert not provider_sdks, f"Startup loaded provider SDKs: {provider_sdks}"
assert set(settings.INTEGRATIONS_ENABLED_PROVIDERS) == set(PROVIDER_MANIFESTS)
"""
    result = subprocess.run(  # noqa: S603 - fixed interpreter and audited statement
        [sys.executable, "-c", statement],
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr


def test_catalogs_assemble_without_a_media_or_search_provider() -> None:
    statement = """
from services.runtime_catalogs import assemble_runtime_catalogs
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG
assemble_runtime_catalogs()
for name in ("generate_image", "edit_image", "generate_video", "edit_video", "ask_url", "web_search"):
    assert RUNTIME_TOOL_CATALOG[name].availability_check() is False, name
"""
    result = subprocess.run(  # noqa: S603 - fixed interpreter and audited statement
        [sys.executable, "-c", statement],
        capture_output=True,
        check=False,
        env={
            **os.environ,
            "ANTHROPIC_API_KEY": "",
            "ANTHROPIC_VERTEX_AI": "false",
            "GOOGLE_API_KEY": "",
            "GOOGLE_VERTEX_AI": "false",
            "META_AI_API_KEY": "",
            "OPENAI_API_KEY": "",
            "RUNWAY_API_KEY": "",
        },
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
