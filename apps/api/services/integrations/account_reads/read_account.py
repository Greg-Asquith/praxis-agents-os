# apps/api/services/integrations/account_reads/read_account.py

"""The one way to call a connected account's read tool with no agent run."""

import asyncio
import logging
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

from pydantic import ValidationError
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.messages import ToolReturn
from pydantic_ai.usage import RunUsage
from pydantic_core import to_jsonable_python

from core.exceptions.integration import (
    IntegrationError,
    IntegrationRateLimitError,
    IntegrationReportTooLargeError,
)
from services.agents.runtime.untrusted import (
    serialize_untrusted_content,
    unwrap_untrusted_content,
)
from services.integrations.account_reads.domain import (
    AccountReadDeps,
    AccountReadFailedError,
    AuthorizedAccountRead,
)
from services.integrations.account_reads.session import account_read_session
from services.integrations.context.domain import ResolvedActiveContext
from services.integrations.utils import integration_failure_code

logger = logging.getLogger(__name__)

ACCOUNT_READ_TIMEOUT_SECONDS = 30.0
_TOOL_FAULT = (
    "This tool has a fault, and changing the source won't fix it. Don't try it again. Tell the "
    "person, and offer to save the values to a slot."
)


async def read_account(read: AuthorizedAccountRead, *, args: Mapping[str, Any]) -> Any:
    """Returns the tool's data for the one account the read names, as plain JSON values.

    The caller counts the read, bounds its size, and saves the answer.

    Raises:
        AccountReadFailedError: When the arguments, the provider, or the tool fail.
    """
    definition = read.definition
    schema = definition.to_pydantic_tool().function_schema
    try:
        validated = schema.validator.validate_python(dict(args))
    except ValidationError as exc:
        error = exc.errors(include_url=False)[0]
        where = ".".join(str(part) for part in error["loc"])
        raise AccountReadFailedError("invalid_request", f"{where}: {error['msg']}") from exc
    limit = min(definition.timeout or ACCOUNT_READ_TIMEOUT_SECONDS, ACCOUNT_READ_TIMEOUT_SECONDS)
    reader = read.reader
    try:
        async with (
            asyncio.timeout(limit),
            account_read_session(workspace_id=reader.workspace.id, user_id=reader.user.id) as db,
        ):
            result = await schema.call(
                validated,
                RunContext(
                    deps=AccountReadDeps(
                        db=db,
                        reader=reader,
                        active_context=ResolvedActiveContext(entries=(read.entry,)),
                    ),
                    # No model takes part, and a tool that asks for one fails.
                    model=None,  # type: ignore[arg-type]
                    usage=RunUsage(),
                    tool_name=definition.name,
                    tool_call_id=str(uuid4()),
                ),
            )
        return _account_data(definition.name, result)
    except AccountReadFailedError:
        raise
    except TimeoutError as exc:
        raise AccountReadFailedError("timed_out", "The provider took too long to answer.") from exc
    except ModelRetry as exc:
        raise AccountReadFailedError("invalid_request", exc.message) from exc
    except IntegrationReportTooLargeError as exc:
        raise AccountReadFailedError("too_large", exc.user_message) from exc
    except IntegrationError as exc:
        raise _provider_failure(integration_failure_code(exc), exc.user_message) from exc
    except Exception as exc:
        # A fault in the tool, such as one that reaches for the run. It must not pass for the provider's.
        logger.exception("%s failed when read without a run", definition.name)
        raise AccountReadFailedError("provider_error", _TOOL_FAULT) from exc


def _account_data(tool_name: str, result: Any) -> Any:
    """Returns the one account's data, taken out of the list most integration tools return."""
    value = result.return_value if isinstance(result, ToolReturn) else result
    if len(value["results"]) != 1:
        raise AccountReadFailedError(
            "invalid_request", "A source reads one item from one account. Name one item."
        )
    [answer] = value["results"]
    if answer["status"] == "success":
        # No model reads this, and a widget writes every value as text.
        return unwrap_untrusted_content(
            to_jsonable_python(serialize_untrusted_content(answer["data"]))
        )
    code = answer["error_code"] or "provider_error"
    detail = answer["error_message"] or code
    if code == ModelRetry.__name__:
        raise AccountReadFailedError("invalid_request", detail)
    # A code is a provider's own, or the name of the exception the tool raised.
    if not code.islower() and not code.startswith("Integration"):
        logger.error("%s raised %s when read without a run", tool_name, code)
        detail = _TOOL_FAULT
    raise _provider_failure(code, detail)


def _provider_failure(code: str, detail: str) -> AccountReadFailedError:
    limited = "rate_limit" in code or code == IntegrationRateLimitError.__name__
    return AccountReadFailedError("rate_limited" if limited else "provider_error", detail)
