# apps/api/tests/support/process_state.py

"""Resets for module-level caches that would otherwise leak between tests."""

from importlib import import_module

from integrations.notion import pacing as notion_pacing
from services.integrations import utils as integration_utils
from services.integrations.microsoft_graph import pacing as graph_pacing

# The package re-exports the function under the module's name, hiding the module.
encryption_loader = import_module("services.security.ensure_application_encryption_keys_loaded")


def reset_notion_pacing() -> None:
    notion_pacing._buckets.clear()


def reset_graph_pacing() -> None:
    graph_pacing._buckets.clear()
    graph_pacing._overflow_bucket = None


def reset_credential_key_cache() -> None:
    integration_utils._root_key_strings = None


def reset_application_encryption_key_cache() -> None:
    encryption_loader._loaded_keys = None
