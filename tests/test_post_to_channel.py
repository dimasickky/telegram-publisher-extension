"""Tests for post_to_channel's two-step confirm flow (draft preview -> publish).

Same shape as github-connector/tests/test_handlers_p5.py: the preview call
(confirm=False, the default) must NOT call the Telegram API and must return
needs_confirmation=True with a rendered ui preview; the confirmed call
(confirm=True) must actually call sendMessage/sendPhoto.
"""
import pytest

from tests.conftest import make_ctx, seed_channel

import handlers_publish
from models import PostToChannelParams


@pytest.mark.asyncio
async def test_preview_does_not_call_telegram():
    ctx = await _seeded_ctx()
    # No sendMessage mock registered — if the tool called it anyway, MockHTTP's
    # _find would return 404 "No mock registered" and tg_ok() would be False,
    # flipping the result to error and catching an accidental live call.
    result = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(channel_id="-100123", text="hello world"))
    assert result.status == "success"
    assert result.data.needs_confirmation is True
    assert result.ui is not None


@pytest.mark.asyncio
async def test_preview_shows_channel_title_and_reminder():
    ctx = await _seeded_ctx()
    result = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(channel_id="-100123", text="<b>hello</b>"))
    assert "Test Channel" in result.summary
    assert "nothing sent yet" in result.summary.lower()
    assert result.ui.to_dict() is not None


@pytest.mark.asyncio
async def test_confirm_true_actually_posts():
    ctx = await _seeded_ctx()
    ctx.http.mock_post("api.telegram.org", {
        "ok": True,
        "result": {"message_id": 42, "chat": {"username": "test_channel"}},
    })
    result = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(channel_id="-100123", text="hello world", confirm=True))
    assert result.status == "success"
    assert result.data.message_id == 42
    assert result.data.needs_confirmation is False


@pytest.mark.asyncio
async def test_preview_still_blocks_on_cannot_post():
    ctx = await _seeded_ctx(can_post=False)
    result = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(channel_id="-100123", text="hello"))
    assert result.status == "error"


@pytest.mark.asyncio
async def test_preview_blocks_on_unknown_channel():
    ctx = make_ctx()
    result = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(channel_id="-999999", text="hello"))
    assert result.status == "error"


async def _seeded_ctx(can_post=True):
    ctx = make_ctx()
    await seed_channel(ctx, can_post=can_post)
    return ctx


@pytest.mark.asyncio
async def test_draft_dm_uses_canonical_html_wysiwyg():
    """Draft DM must use the exact same canonical Telegram HTML renderer and
    parse_mode='HTML' as confirm=true, converting unsupported HTML like <h2>/<ul>
    into valid Telegram HTML so the draft never fails or drifts from live output."""
    ctx = await _seeded_ctx()
    await ctx.store.create("tg_user_link", {
        "telegram_user_id": 428365104, "linked_at": "2026-07-24T00:00:00Z",
    })
    sent = []
    orig = ctx.http.post

    async def spy(url, **kwargs):
        sent.append((url, kwargs.get("json") or {}))
        return await orig(url, **kwargs)

    ctx.http.post = spy
    ctx.http.mock_post("/sendMessage", {"ok": True, "result": {"message_id": 1}})

    result = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(
            channel_id="-100123",
            text="<h2>Big</h2><ul><li>one</li></ul>"))

    assert result.status == "success"
    assert result.data.needs_confirmation is True
    dms = [b for u, b in sent if "/sendMessage" in u]
    assert dms, "draft DM should have been sent"
    dm = dms[0]
    assert dm.get("parse_mode") == "HTML"
    assert "<b>Big</b>" in dm["text"]
    assert "• one" in dm["text"]
    assert "<h2>" not in dm["text"]
    assert "<ul>" not in dm["text"]
    assert "<b>Draft</b>" in dm["text"]


@pytest.mark.asyncio
async def test_markdown_wysiwyg_parity_across_preview_dm_and_publish():
    """Markdown with bold, italic, blockquote, arrows (->), ampersands (&), and
    spoilers must render identically across panel ui.Html, draft DM, and live post."""
    ctx = await _seeded_ctx()
    await ctx.store.create("tg_user_link", {
        "telegram_user_id": 428365104, "linked_at": "2026-07-24T00:00:00Z",
    })
    sent = []
    orig = ctx.http.post

    async def spy(url, **kwargs):
        sent.append((url, kwargs.get("json") or {}))
        return await orig(url, **kwargs)

    ctx.http.post = spy
    ctx.http.mock_post("/sendMessage", {
        "ok": True,
        "result": {"message_id": 77, "chat": {"username": "test_channel"}},
    })

    md_text = (
        "**Shipped v1** for *iOS & Watch* -> scale & 15.5-day tokens & 10,136\n\n"
        "> I didn't stop there.\n\n"
        "Secret: ||hidden|| and <spoiler>legacy</spoiler>"
    )

    draft = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(channel_id="-100123", text=md_text, confirm=False))
    assert draft.status == "success"
    assert draft.data.needs_confirmation is True

    published = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(channel_id="-100123", text=md_text, confirm=True))
    assert published.status == "success"
    assert published.data.message_id == 77

    dms = [b for u, b in sent if b.get("chat_id") == 428365104]
    live = [b for u, b in sent if b.get("chat_id") == "-100123"]
    assert len(dms) == 1 and len(live) == 1

    live_html = live[0]["text"]
    assert live[0]["parse_mode"] == "HTML"
    assert dms[0]["parse_mode"] == "HTML"
    assert live_html in dms[0]["text"]
    assert "<b>Shipped v1</b>" in live_html
    assert "<i>iOS &amp; Watch</i>" in live_html
    assert "-&gt;" in live_html
    assert "scale &amp; 15.5-day tokens &amp; 10,136" in live_html
    assert "<blockquote>I didn't stop there.</blockquote>" in live_html
    assert "<tg-spoiler>hidden</tg-spoiler>" in live_html
    assert "<tg-spoiler>legacy</tg-spoiler>" in live_html
    assert "<spoiler>" not in live_html

    # Panel preview ui.Html must contain the same rendered entities/tags
    ui_dict = draft.ui.to_dict()
    html_nodes = [c for c in ui_dict.get("props", {}).get("children", []) if c.get("type") == "Html"]
    assert html_nodes, "preview UI must contain an Html node"
    panel_html = html_nodes[0]["props"]["content"]
    assert "<b>Shipped v1</b>" in panel_html
    assert "<i>iOS &amp; Watch</i>" in panel_html
    assert "<blockquote>I didn't stop there.</blockquote>" in panel_html


@pytest.mark.asyncio
async def test_publish_two_step_fallback_on_telegram_400_parse_error():
    """If Telegram rejects HTML with 400 'can't parse entities', tg_send_html
    must retry Step A (sanitized HTML) and then Step B (plain text without parse_mode)."""
    ctx = await _seeded_ctx()
    attempts = []

    class _FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self.body = body

    async def fake_post(url, **kwargs):
        payload = dict(kwargs.get("json") or {})
        attempts.append(payload)
        if len(attempts) <= 2:
            return _FakeResp(400, {
                "ok": False,
                "description": "Bad Request: can't parse entities: Unsupported start tag",
            })
        return _FakeResp(200, {
            "ok": True,
            "result": {"message_id": 99, "chat": {"username": "test_channel"}},
        })

    ctx.http.post = fake_post

    result = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(
            channel_id="-100123",
            text="**Bold** & > quote",
            confirm=True,
        ))
    assert result.status == "success"
    assert result.data.message_id == 99
    assert len(attempts) == 3
    assert attempts[0]["parse_mode"] == "HTML"
    assert attempts[1]["parse_mode"] == "HTML"
    assert "parse_mode" not in attempts[2]
    assert "<b>" not in attempts[2]["text"]
    assert "Bold & > quote" in attempts[2]["text"]


@pytest.mark.asyncio
async def test_visible_length_check_ignores_html_tag_overhead():
    """Telegram counts visible characters, not HTML markup bytes."""
    ctx = await _seeded_ctx()
    ctx.http.mock_post("api.telegram.org", {
        "ok": True,
        "result": {"message_id": 55, "chat": {"username": "test_channel"}},
    })
    # 1000 visible chars wrapped in repeated <b>x</b> tags -> raw HTML > 4096, visible == 1000
    chunk = "<b>" + ("a" * 5) + "</b>"
    raw = chunk * 200  # 200 * 12 = 2400 raw? Let's make raw > 4096 with 800 visible chars:
    raw = ("<b>a</b>" * 600)  # 4800 raw chars, 600 visible chars
    assert len(raw) > 4096

    result = await handlers_publish.post_to_channel(
        ctx, PostToChannelParams(channel_id="-100123", text=raw, format="html", confirm=True))
    assert result.status == "success"
    assert result.data.message_id == 55


@pytest.mark.asyncio
async def test_confirm_false_is_the_default():
    """Guards the two-step flow: a caller that forgets `confirm` must preview,
    never publish."""
    params = PostToChannelParams(channel_id="-100123", text="hi")
    assert params.confirm is False
