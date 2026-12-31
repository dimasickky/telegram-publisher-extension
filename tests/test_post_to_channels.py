"""Tests for post_to_channels batch crossposting."""
import pytest
from tests.conftest import make_ctx, seed_channel
import handlers_publish
from models import PostToChannelsParams


@pytest.mark.asyncio
async def test_crosspost_preview_flow():
    ctx = make_ctx()
    await seed_channel(ctx, chat_id="-1001", can_post=True, chat_title="Channel A")
    await seed_channel(ctx, chat_id="-1002", can_post=True, chat_title="Channel B")

    params = PostToChannelsParams(
        channel_ids=["-1001", "-1002"],
        text="<b>Crosspost Test</b>",
        confirm=False,
    )
    result = await handlers_publish.post_to_channels(ctx, params)
    assert result.status == "success"
    assert result.data.needs_confirmation is True
    assert result.data.total == 2
    assert len(result.data.results) == 2
    assert all(r.status == "preview" for r in result.data.results)
    assert result.ui is not None


@pytest.mark.asyncio
async def test_crosspost_preview_sends_wysiwyg_html_dm_and_ui():
    """post_to_channels(confirm=false) must send a WYSIWYG HTML DM draft and
    render a panel ui preview, matching post_to_channel."""
    ctx = make_ctx()
    await seed_channel(ctx, chat_id="-1001", can_post=True, chat_title="Channel A")
    await seed_channel(ctx, chat_id="-1002", can_post=True, chat_title="Channel B")
    await ctx.store.create("tg_user_link", {
        "telegram_user_id": 428365104, "linked_at": "2026-07-24T00:00:00Z",
    })
    sent = []
    orig = ctx.http.post

    async def spy(url, **kwargs):
        sent.append((url, kwargs.get("json") or {}))
        return await orig(url, **kwargs)

    ctx.http.post = spy
    ctx.http.mock_post("/sendMessage", {"ok": True, "result": {"message_id": 11}})

    result = await handlers_publish.post_to_channels(
        ctx,
        PostToChannelsParams(
            channel_ids=["-1001", "-1002"],
            text="**Release** for iOS & Watch -> ready",
            confirm=False,
        ),
    )
    assert result.status == "success"
    assert result.data.needs_confirmation is True
    assert result.ui is not None

    dms = [b for u, b in sent if "/sendMessage" in u]
    assert len(dms) == 1
    assert dms[0]["chat_id"] == 428365104
    assert dms[0]["parse_mode"] == "HTML"
    assert "<b>Release</b> for iOS &amp; Watch -&gt; ready" in dms[0]["text"]
    assert "Channel A" in dms[0]["text"] and "Channel B" in dms[0]["text"]


@pytest.mark.asyncio
async def test_crosspost_confirm_true_renders_markdown_and_escapes_entities():
    ctx = make_ctx()
    await seed_channel(ctx, chat_id="-1001", can_post=True, chat_title="Channel A")
    await seed_channel(ctx, chat_id="-1002", can_post=True, chat_title="Channel B")

    sent = []
    orig = ctx.http.post

    async def spy(url, **kwargs):
        sent.append((url, kwargs.get("json") or {}))
        return await orig(url, **kwargs)

    ctx.http.post = spy
    ctx.http.mock_post("api.telegram.org", {
        "ok": True,
        "result": {"message_id": 101, "chat": {"username": "channel_a"}},
    })

    result = await handlers_publish.post_to_channels(
        ctx,
        PostToChannelsParams(
            channel_ids=["-1001", "-1002"],
            text="**Update** & ||spoiler||",
            confirm=True,
        ),
    )
    assert result.status == "success"
    assert result.data.succeeded_count == 2
    assert len(sent) == 2
    for _, body in sent:
        assert body["parse_mode"] == "HTML"
        assert body["text"] == "<b>Update</b> &amp; <tg-spoiler>spoiler</tg-spoiler>"


@pytest.mark.asyncio
async def test_crosspost_confirm_true_publishes_all():
    ctx = make_ctx()
    await seed_channel(ctx, chat_id="-1001", can_post=True, chat_title="Channel A")
    await seed_channel(ctx, chat_id="-1002", can_post=True, chat_title="Channel B")

    ctx.http.mock_post("api.telegram.org", {
        "ok": True,
        "result": {"message_id": 101, "chat": {"username": "channel_a"}},
    })

    params = PostToChannelsParams(
        channel_ids=["-1001", "-1002"],
        text="Real broadcast message",
        confirm=True,
    )
    result = await handlers_publish.post_to_channels(ctx, params)
    assert result.status == "success"
    assert result.data.needs_confirmation is False
    assert result.data.total == 2
    assert result.data.succeeded_count == 2
    assert result.data.failed_count == 0


@pytest.mark.asyncio
async def test_crosspost_blocks_on_unlinked_channel():
    ctx = make_ctx()
    await seed_channel(ctx, chat_id="-1001", can_post=True)
    params = PostToChannelsParams(
        channel_ids=["-1001", "-9999"],
        text="Will fail upfront",
        confirm=False,
    )
    result = await handlers_publish.post_to_channels(ctx, params)
    assert result.status == "error"
    assert "not linked" in result.error.lower()
