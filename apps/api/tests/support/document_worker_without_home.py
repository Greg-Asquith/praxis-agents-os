# apps/api/tests/support/document_worker_without_home.py

"""Probe handlers loaded where the home directory can't be found, as for a container user with no account. Loaded only by tests."""

import pwd


def _no_account(uid: int) -> pwd.struct_passwd:
    raise KeyError(f"getpwuid(): uid not found: {uid}")


pwd.getpwuid = _no_account

from tests.support.document_worker_probes import HANDLERS  # noqa: E402

__all__ = ["HANDLERS"]
