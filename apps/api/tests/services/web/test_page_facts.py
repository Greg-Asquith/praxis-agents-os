# apps/api/tests/services/web/test_page_facts.py

"""Facts from many pages share a few worker calls, and one bad page costs only itself."""

import asyncio

import pytest

from services.web import page_facts
from services.web.page_facts import PageFactsReader
from utils.document_markdown import DocumentConversionError


async def test_waiting_pages_share_calls_and_one_bad_page_loses_only_its_own_facts(
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[int] = []

    async def read_page_facts(pages):
        calls.append(len(pages))
        await asyncio.sleep(0)
        if b"page-7" in pages:
            raise DocumentConversionError("It used too much memory.", code="too_large")
        return [{"title": page.decode()} for page in pages]

    monkeypatch.setattr(page_facts, "read_page_facts", read_page_facts)
    monkeypatch.setattr(page_facts, "MAX_INLINE_BYTES", 60)
    reader = PageFactsReader()

    facts = await asyncio.gather(*(reader.read(b"page-%d" % index) for index in range(10)))

    assert facts == [None if index == 7 else {"title": f"page-{index}"} for index in range(10)]
    # The first page starts alone, and the others form batches while the calls run.
    assert calls[0] == 1 and max(calls) > 1


async def test_an_unexpected_failure_reaches_every_waiting_page(monkeypatch: pytest.MonkeyPatch):
    async def read_page_facts(_pages):
        await asyncio.sleep(0)
        raise RuntimeError("storage is down")

    monkeypatch.setattr(page_facts, "read_page_facts", read_page_facts)
    reader = PageFactsReader()

    results = await asyncio.wait_for(
        asyncio.gather(*(reader.read(b"page") for _ in range(4)), return_exceptions=True), 5
    )

    # A cancelled caller would look like the run being stopped.
    assert [type(result) for result in results] == [RuntimeError] * 4
