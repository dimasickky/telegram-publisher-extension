"""Tests for SDK 6.18.1 needs_human contract and redesigned Telegram Publisher sidebar."""
import base64
import pytest

import handlers_connect
import handlers_media
import handlers_publish
import panels
import storage
from tests.conftest import make_ctx, seed_channel


@pytest.mark.asyncio
async def test_link_channel_unlinked_emits_needs_human():
    ctx = make_ctx(user_id="user-unlinked")
    res = await handlers_connect.link_channel(ctx, handlers_connect.LinkChannelParams(channel="@demo"))
    assert res.status == "error"
    assert res.error_code == "TG_NOT_LINKED"
    d = res.to_dict()
    assert d.get("needs_human") is not None
    assert d["needs_human"]["kind"] == "means"
    assert "what" in d["needs_human"]


@pytest.mark.asyncio
async def test_post_to_channel_read_only_emits_needs_human():
    ctx = make_ctx(user_id="user-ro")
    await seed_channel(ctx, chat_id="-100123456", chat_title="ReadOnly News", can_post=False)
    res = await handlers_publish.post_to_channel(
        ctx,
        handlers_publish.PostToChannelParams(channel_id="-100123456", text="Hello", confirm=False),
    )
    assert res.status == "error"
    assert res.error_code == "TG_BOT_CANNOT_POST"
    d = res.to_dict()
    assert d.get("needs_human") is not None
    assert d["needs_human"]["kind"] == "means"


@pytest.mark.asyncio
async def test_upload_post_photo_unlinked_emits_needs_human():
    ctx = make_ctx(user_id="user-unlinked-photo")
    png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32).decode()
    res = await handlers_media.upload_post_photo(
        ctx,
        handlers_media.UploadPostPhotoParams(
            files=[{"name": "cover.png", "content_type": "image/png", "data_base64": png_b64}]
        ),
    )
    assert res.status == "error"
    assert res.error_code == "TG_NOT_LINKED"
    d = res.to_dict()
    assert d.get("needs_human") is not None
    assert d["needs_human"]["kind"] == "means"


@pytest.mark.asyncio
async def test_sidebar_disconnected_shows_connect_and_onboarding():
    ctx = make_ctx(user_id="user-new")
    ctx.http.mock_post("getMe", {"ok": True, "result": {"id": 1, "username": "imperal_bot"}})
    tree = await panels.sidebar(ctx)
    payload = tree.to_dict()
    assert payload["type"] == "Stack"
    text = str(payload)
    assert "Connect Telegram" in text
    assert "Quick Setup" in text


@pytest.mark.asyncio
async def test_sidebar_connected_renders_stats_readonly_alert_and_staged_photo():
    ctx = make_ctx(user_id="user-linked")
    await ctx.store.create(storage.USER_LINK_COLLECTION, {
        "telegram_user_id": 987654321,
        "telegram_username": "dimasickky",
        "linked_at": "2026-12-07T00:00:00Z",
    })
    await seed_channel(ctx, chat_id="-100111", chat_title="Main Channel", can_post=True, chat_username="mainchan")
    await seed_channel(ctx, chat_id="-100222", chat_title="Draft Group", can_post=False)
    await storage.save_staged_photo(ctx, {
        "file_id": "AgACAgIAAxkB_test",
        "name": "banner.png",
        "width": 1280,
        "height": 720,
    })
    tree = await panels.sidebar(ctx)
    payload = tree.to_dict()
    text = str(payload)
    assert "Linked Channels (2)" in text
    assert "Read-only channel" in text
    assert "Next Post Media" in text
    assert "banner.png" in text
    assert "https://t.me/mainchan" in text
