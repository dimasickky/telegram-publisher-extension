"""Unit tests for canonical Markdown -> Telegram HTML rendering, tag-safe
truncation, tag balancing, and two-step 400 parse-error fallback."""
import pytest

from tests.conftest import make_ctx
import telegram_client as tg
from telegram_format import (
    balance_telegram_html,
    force_telegram_html_safe,
    is_telegram_parse_error,
    render_telegram_html,
    telegram_html_for_panel_preview,
    telegram_html_to_plain,
    truncate_telegram_html,
    visible_len,
)


def test_markdown_inline_and_entity_escaping():
    src = "**Bold** and *italic* and _also_ and ~~strike~~ and ||secret|| with iOS & Watch -> 100%"
    out = render_telegram_html(src)
    assert out == (
        "<b>Bold</b> and <i>italic</i> and <i>also</i> and "
        "<s>strike</s> and <tg-spoiler>secret</tg-spoiler> "
        "with iOS &amp; Watch -&gt; 100%"
    )


def test_markdown_a1_post_blockquotes_and_ampersands():
    src = (
        "# Shipping at Scale\n\n"
        "> I didn't stop at v1 -> kept pushing for iOS & Watch.\n"
        "> Measured scale & 15.5-day tokens & 10,136 runs.\n\n"
        "Check [Imperal](https://imperal.io/docs?a=1&b=2) and `x < y & z > 0`."
    )
    out = render_telegram_html(src)
    assert "<b>Shipping at Scale</b>" in out
    assert (
        "<blockquote>I didn't stop at v1 -&gt; kept pushing for iOS &amp; Watch.\n"
        "Measured scale &amp; 15.5-day tokens &amp; 10,136 runs.</blockquote>"
    ) in out
    assert '<a href="https://imperal.io/docs?a=1&amp;b=2">Imperal</a>' in out
    assert "<code>x &lt; y &amp; z &gt; 0</code>" in out


def test_markdown_code_fence_and_underscores_preserved():
    src = "Use `my_var_name` inside:\n```python\nif a < b and c > d:\n    return a_b_c\n```"
    out = render_telegram_html(src)
    assert "<code>my_var_name</code>" in out
    assert '<pre><code class="language-python">if a &lt; b and c &gt; d:\n    return a_b_c</code></pre>' in out


def test_markdown_lists_and_gfm_table():
    src = (
        "- first item\n"
        "- second item\n\n"
        "| Name | Score |\n"
        "| --- | --- |\n"
        "| Alpha | 10 |\n"
        "| Beta | 20 |"
    )
    out = render_telegram_html(src)
    assert "• first item\n• second item" in out
    assert "<pre>" in out and "Alpha" in out and "Beta" in out


def test_auto_mode_preserves_valid_telegram_html_and_normalizes_spoiler():
    src = '<b>Hello</b> <spoiler>boom</spoiler> <a href="https://example.com">link</a> & more'
    out = render_telegram_html(src, fmt="auto")
    assert out == '<b>Hello</b> <tg-spoiler>boom</tg-spoiler> <a href="https://example.com">link</a> &amp; more'


def test_html_mode_strips_unsafe_links_and_balances_tags():
    src = '<b>open <i>nested</b> <a href="javascript:alert(1)">bad</a> <script>x</script>'
    out = render_telegram_html(src, fmt="html")
    assert "javascript:" not in out
    assert "<script>" not in out
    assert out.startswith("<b>open <i>nested</i></b>")


def test_truncate_telegram_html_never_splits_tags_or_entities():
    src = "<b>Hello &amp; welcome</b> <i>to the channel</i>"
    # Visible: "Hello & welcome to the channel" (30 chars)
    assert visible_len(src) == 30
    cut = truncate_telegram_html(src, 10, suffix="…")
    assert visible_len(cut) <= 10
    assert cut.startswith("<b>") and cut.endswith("</b>")
    assert "&am" not in cut or "&amp;" in cut


def test_balance_and_force_safe_html():
    broken = "<b><i>text</b> <unknown>raw</unknown> & 1 < 2"
    safe = force_telegram_html_safe(broken)
    assert "<unknown>" not in safe
    assert "&amp;" in safe
    assert "&lt; 2" in safe
    assert balance_telegram_html("<b>unclosed") == "<b>unclosed</b>"
    assert telegram_html_to_plain("<b>Hi &amp; bye</b>") == "Hi & bye"


def test_panel_preview_converts_newlines_outside_pre():
    src = "<b>Line 1</b>\nLine 2\n<pre>a\nb</pre>\nLine 3"
    preview = telegram_html_for_panel_preview(src)
    assert "<b>Line 1</b><br>Line 2<br><pre>a\nb</pre><br>Line 3" == preview


def test_is_telegram_parse_error():
    assert is_telegram_parse_error(400, "Bad Request: can't parse entities: Unsupported start tag \"spoiler\"")
    assert is_telegram_parse_error(400, "Bad Request: Unclosed start tag")
    assert not is_telegram_parse_error(403, "Forbidden: bot was kicked from the channel")


@pytest.mark.asyncio
async def test_tg_send_html_step_a_recovery_and_non_parse_passthrough():
    ctx = make_ctx()
    calls = []

    class _Resp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self.body = body

    async def fake_post(url, **kwargs):
        calls.append(dict(kwargs.get("json") or {}))
        if len(calls) == 1:
            return _Resp(400, {"ok": False, "description": "Bad Request: can't parse entities"})
        return _Resp(200, {"ok": True, "result": {"message_id": 5}})

    ctx.http.post = fake_post
    resp = await tg.tg_send_html(ctx, "sendMessage", {"chat_id": 1, "text": "<b>hi"})
    assert tg.tg_ok(resp)
    assert len(calls) == 2
    assert calls[1]["parse_mode"] == "HTML"
    assert calls[1]["text"] == "<b>hi</b>"

    # Non-parse 403 must NOT trigger fallback retries
    calls2 = []

    async def fake_403(url, **kwargs):
        calls2.append(dict(kwargs.get("json") or {}))
        return _Resp(403, {"ok": False, "description": "Forbidden: bot was kicked"})

    ctx.http.post = fake_403
    resp403 = await tg.tg_send_html(ctx, "sendMessage", {"chat_id": 1, "text": "<b>hi</b>"})
    assert not tg.tg_ok(resp403)
    assert len(calls2) == 1
