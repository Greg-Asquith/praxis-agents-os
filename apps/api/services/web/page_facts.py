# apps/api/services/web/page_facts.py

"""Reads facts from many HTML pages, with several pages in each document worker call."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from services.compute.domain import MAX_INLINE_BYTES
from utils.document_markdown import DocumentConversionError, read_page_facts

# Each call can hold one compute instance, so this also bounds the instances one reader uses.
_PARALLEL_CALLS = 2


@dataclass(eq=False)
class _WaitingPage:
    body: bytes
    facts: asyncio.Future[dict[str, Any] | None] = field(
        default_factory=lambda: asyncio.get_running_loop().create_future()
    )


class PageFactsReader:
    """Groups the pages that wait at the same time into one worker call.

    Create one per tool call. Pages that arrive while its calls run form the next batch, so
    nothing waits for a batch to fill.
    """

    def __init__(self) -> None:
        self._calls = asyncio.Semaphore(_PARALLEL_CALLS)
        self._waiting: list[_WaitingPage] = []

    async def read(self, body: bytes) -> dict[str, Any] | None:
        """Returns the facts of one HTML page, or None when it can't be read."""
        page = _WaitingPage(body)
        self._waiting.append(page)
        async with self._calls:
            # Another caller's batch may have taken this page already.
            while page in self._waiting:
                await self._read_batch(self._take_batch())
        return await page.facts

    def _take_batch(self) -> list[_WaitingPage]:
        """Takes the oldest pages that fit in one request, and always at least one."""
        count, size = 1, len(self._waiting[0].body)
        for page in self._waiting[1:]:
            size += len(page.body)
            if size > MAX_INLINE_BYTES:
                break
            count += 1
        batch, self._waiting = self._waiting[:count], self._waiting[count:]
        return batch

    async def _read_batch(self, batch: list[_WaitingPage]) -> None:
        try:
            facts = await _read_facts(batch)
            for page, page_facts in zip(batch, facts, strict=True):
                if not page.facts.done():
                    page.facts.set_result(page_facts)
        except Exception as exc:
            for page in batch:
                if not page.facts.done():
                    page.facts.set_exception(exc)
        finally:
            for page in batch:
                # Frees the other callers when this one is cancelled; a page with facts keeps them.
                page.facts.cancel()


async def _read_facts(batch: list[_WaitingPage]) -> list[dict[str, Any] | None]:
    try:
        return await read_page_facts([page.body for page in batch])
    except DocumentConversionError as exc:
        if len(batch) == 1 or exc.code not in {"timeout", "too_large"}:
            return [None] * len(batch)
    # One page can use up a call's limits, so each page gets a call of its own.
    return [(await _read_facts([page]))[0] for page in batch]
