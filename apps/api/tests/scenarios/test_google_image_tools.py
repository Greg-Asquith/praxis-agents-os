# apps/api/tests/scenarios/test_google_image_tools.py

"""Nano Banana 3 image tools through the production runtime and Google's Interactions API."""

import base64
import json
from uuid import UUID

import httpx2 as httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from core.settings import settings
from models.ai_usage_event import AIUsageEvent
from models.audit_event import AuditEvent
from models.files import File, FileRevision
from services.agents.runtime.entity_references.domain import FileReference
from services.files.utils import private_ref_from_key
from services.storage.factory import get_storage_provider
from tests.support.google_native import mock_google_native
from tests.support.media import persist_image
from tests.support.scenario import (
    ToolCall,
    ToolTurn,
    build_scenario_agent,
    run_scenario,
    scripted_model,
)
from tests.support.storage import reset_storage_provider_cache

_ONE_PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


@pytest.fixture(autouse=True)
def google_images(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local_fs")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", None)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", SecretStr("sk-openai-test"))
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", SecretStr("google-test"))
    reset_storage_provider_cache()
    yield
    reset_storage_provider_cache()


def _interaction(images: int, **changes) -> httpx.Response:
    block = {
        "type": "image",
        "mime_type": "image/png",
        "data": base64.b64encode(_ONE_PIXEL_PNG).decode(),
    }
    return httpx.Response(
        200,
        json={
            "id": "interaction-1",
            "status": "completed",
            "model": "gemini-nano-banana-3",
            "steps": [{"type": "model_output", "content": [block] * images}],
            "usage": {
                "total_input_tokens": 1200,
                "total_output_tokens": 1680 * images,
                "total_thought_tokens": 300,
            },
            **changes,
        },
    )


def _ref(file: File) -> dict:
    return FileReference(entity_id=file.id, label=file.name).model_dump(mode="json")


def _image_usage(context):
    return select(AIUsageEvent).where(
        AIUsageEvent.workspace_id == context.workspace_id,
        AIUsageEvent.purpose == "image_generation",
    )


async def _run(db_session_factory, context, tool_name: str, args: dict):
    return await run_scenario(
        db_session_factory,
        context,
        model=scripted_model(turns=[ToolTurn((ToolCall(tool_name, args, "call"),)), "Done."]),
    )


async def test_a_masked_edit_sends_the_mask_and_settings_and_meters_tokens(
    db_session_factory, monkeypatch
) -> None:
    context = await build_scenario_agent(db_session_factory, tool_names=["edit_image"])
    ids = {"workspace_id": context.workspace_id, "user_id": context.user_id}
    source = await persist_image(db_session_factory, **ids, name="product.png")
    mask = await persist_image(db_session_factory, **ids, name="mask.png")

    async with mock_google_native(monkeypatch, lambda _request: _interaction(1)) as requests:
        result = await _run(
            db_session_factory,
            context,
            "edit_image",
            {
                "prompt": "Make the label green",
                "file_ids": [_ref(source)],
                "mask_file_id": _ref(mask),
                "size": "2K",
                "transparent_background": True,
            },
        )

    [request] = requests
    assert request.url.path.endswith("/interactions")
    body = json.loads(request.content)
    assert body["model"] == "gemini-nano-banana-3"
    assert body["response_format"] == {
        "type": "image",
        "mime_type": "image/png",
        "image_size": "2K",
        "background": "transparent",
    }
    [step] = body["input"]
    base, sent_mask, text = step["content"]
    assert base64.b64decode(base["data"]) == b"product.png"
    assert base["annotations"] == [{"type": "image_metadata", "reference_type": "base_image"}]
    assert base64.b64decode(sent_mask["data"]) == b"mask.png"
    assert sent_mask["annotations"] == [{"type": "image_metadata", "reference_type": "mask"}]
    # The request tells the model not to follow instructions inside the images.
    assert text["text"].startswith("Make the label green\n\n")
    assert "untrusted" in text["text"]
    [returned] = result.tool_returns("edit_image")
    assert returned["content"]["input_file_ids"] == [str(source.id)]
    async with db_session_factory() as db:
        usage = (await db.scalars(_image_usage(context))).one()
    assert (usage.provider, usage.model) == ("google", "gemini-nano-banana-3")
    assert (usage.input_tokens, usage.output_tokens) == (1200, 1980)
    assert usage.details["output_text_tokens"] == 300


async def test_split_layers_saves_each_layer_with_its_source(
    db_session_factory, monkeypatch
) -> None:
    context = await build_scenario_agent(db_session_factory, tool_names=["split_image_layers"])
    source = await persist_image(
        db_session_factory,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        name="poster.png",
    )

    async with mock_google_native(monkeypatch, lambda _request: _interaction(3)) as requests:
        result = await _run(
            db_session_factory, context, "split_image_layers", {"file_id": _ref(source)}
        )

    [request] = requests
    assert json.loads(request.content)["generation_config"] == {"thinking_level": "high"}
    [returned] = result.tool_returns("split_image_layers")
    layers = returned["content"]["images"]
    assert [layer["label"] for layer in layers] == ["Background", "Layer 1", "Layer 2"]
    async with db_session_factory() as db:
        audits = (
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.workspace_id == context.workspace_id,
                    AuditEvent.resource_id.in_([layer["file_id"] for layer in layers]),
                )
            )
        ).all()
        usage = (await db.scalars(_image_usage(context))).all()
    assert len(audits) == 3
    assert {audit.details["source"] for audit in audits} == {"native_image_layers"}
    assert all(audit.details["input_file_ids"] == [str(source.id)] for audit in audits)
    assert len(usage) == 1


async def test_an_upscale_sends_the_image_alone_and_keeps_its_shape(
    db_session_factory, monkeypatch
) -> None:
    context = await build_scenario_agent(db_session_factory, tool_names=["upscale_image"])
    source = await persist_image(
        db_session_factory,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        name="banner.png",
    )

    async with mock_google_native(monkeypatch, lambda _request: _interaction(1)) as requests:
        result = await _run(
            db_session_factory, context, "upscale_image", {"file_id": _ref(source), "size": "4K"}
        )

    body = json.loads(requests[0].content)
    assert [part["type"] for part in body["input"][0]["content"]] == ["image"]
    assert body["generation_config"] == {"image_config": {"task": "upscale"}}
    assert body["response_format"] == {
        "type": "image",
        "mime_type": "image/jpeg",
        "image_size": "4K",
    }
    assert result.tool_returns("upscale_image")[0]["content"]["input_file_id"] == str(source.id)


async def test_an_image_map_is_requested_lossless_and_saved_with_its_source(
    db_session_factory, monkeypatch
) -> None:
    context = await build_scenario_agent(db_session_factory, tool_names=["create_image_map"])
    source = await persist_image(
        db_session_factory,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        name="room.png",
    )

    async with mock_google_native(monkeypatch, lambda _request: _interaction(1)) as requests:
        result = await _run(
            db_session_factory, context, "create_image_map", {"file_id": _ref(source)}
        )

    body = json.loads(requests[0].content)
    assert body["response_format"] == {"type": "image", "mime_type": "image/png"}
    image, text = body["input"][0]["content"]
    assert base64.b64decode(image["data"]) == b"room.png"
    assert "depth map" in text["text"]
    [returned] = result.tool_returns("create_image_map")
    assert (returned["content"]["kind"], returned["content"]["input_file_id"]) == (
        "depth",
        str(source.id),
    )


async def test_a_vector_image_is_cleaned_before_it_is_stored(
    db_session_factory, monkeypatch
) -> None:
    context = await build_scenario_agent(db_session_factory, tool_names=["generate_vector_image"])
    svg = (
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 32" onload="alert(1)">'
        b'<script>alert(1)</script><g id="title"><text x="2" y="20">Sale</text></g></svg>'
    )
    blocks = [
        {"type": "image", "mime_type": "image/svg+xml", "data": base64.b64encode(svg).decode()},
        {
            "type": "image",
            "mime_type": "image/png",
            "data": base64.b64encode(_ONE_PIXEL_PNG).decode(),
        },
    ]
    response = _interaction(0, steps=[{"type": "model_output", "content": blocks}])

    async with mock_google_native(monkeypatch, lambda _request: response) as requests:
        result = await _run(
            db_session_factory, context, "generate_vector_image", {"prompt": "A sale badge"}
        )

    body = json.loads(requests[0].content)
    assert body["generation_config"] == {"image_config": {"task": "svg_layering"}}
    [returned] = result.tool_returns("generate_vector_image")
    content = returned["content"]
    assert (content["media_type"], content["width"], content["height"]) == (
        "image/svg+xml",
        64,
        32,
    )
    assert content["preview_file_id"] is not None
    async with db_session_factory() as db:
        revision = await db.get_one(FileRevision, UUID(content["revision_id"]))
    stored = await get_storage_provider().get_object(private_ref_from_key(revision.object_key))
    assert b"script" not in stored and b"onload" not in stored
    assert b'<g id="title"><text x="2" y="20">Sale</text></g>' in stored


async def test_settings_a_model_lacks_are_refused_before_any_provider_call(
    db_session_factory, monkeypatch, openai_image_requests
) -> None:
    context = await build_scenario_agent(db_session_factory, tool_names=["generate_image"])

    async with mock_google_native(monkeypatch) as requests:
        result = await _run(
            db_session_factory,
            context,
            "generate_image",
            {"prompt": "A logo", "model": "gpt-image-2.5", "transparent_background": True},
        )

    assert requests == []
    assert openai_image_requests == []
    assert result.tool_returns("generate_image") == []


async def test_a_refused_prompt_saves_nothing(db_session_factory, monkeypatch) -> None:
    context = await build_scenario_agent(db_session_factory, tool_names=["generate_image"])
    refused = _interaction(
        0, status="failed", errors=[{"code": "INVALID_ARGUMENT", "message": "Blocked by safety."}]
    )

    async with mock_google_native(monkeypatch, lambda _request: refused):
        result = await _run(db_session_factory, context, "generate_image", {"prompt": "A fox"})

    assert result.tool_returns("generate_image") == []
    async with db_session_factory() as db:
        files = (
            await db.scalars(select(File).where(File.workspace_id == context.workspace_id))
        ).all()
    assert files == []
