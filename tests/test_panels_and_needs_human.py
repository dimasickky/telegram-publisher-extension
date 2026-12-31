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


@pytest.mark.asyncio
async def test_sidebar_connected_shows_telegram_picker_links_and_manual_form():
    ctx = make_ctx(user_id="user-picker")
    ctx.http.mock_post("getMe", {"ok": True, "result": {"id": 42, "username": "imperal_pub_bot"}})
    await ctx.store.create(storage.USER_LINK_COLLECTION, {
        "telegram_user_id": 111222,
        "telegram_username": "valik",
        "linked_at": "2026-12-31T00:00:00Z",
    })

    # Empty state shows Add to Channel / Add to Group Telegram picker links + Link by @ toggle
    tree = await panels.sidebar(ctx)
    text = str(tree.to_dict())
    assert "Add to Channel" in text
    assert "Add to Group" in text
    assert "https://t.me/imperal_pub_bot?startchannel&admin=post_messages+edit_messages+delete_messages" in text
    assert "https://t.me/imperal_pub_bot?startgroup&admin=delete_messages+pin_messages" in text
    assert "Link by @" in text
    assert "Link Existing Chat" not in text

    # Opening the inline manual-link form renders ui.Form(action="link_channel")
    manual_tree = await panels.sidebar(ctx, view="link_manual")
    manual_text = str(manual_tree.to_dict())
    assert "Link Existing Chat" in manual_text
    assert "link_channel" in manual_text
    assert "Close form" in manual_text


@pytest.mark.asyncio
async def test_default_channel_selection_sidebar_skeleton_and_auto_resolution():
    import skeleton

    ctx = make_ctx(user_id="user-default")
    ctx.http.mock_post("getMe", {"ok": True, "result": {"id": 42, "username": "imperal_pub_bot"}})
    await ctx.store.create(storage.USER_LINK_COLLECTION, {
        "telegram_user_id": 555666,
        "telegram_username": "valik",
        "linked_at": "2026-12-31T00:00:00Z",
    })

    # First linked channel automatically becomes default
    await storage.save_channel_record_for_user(ctx, "user-default", {
        "chat_id": "-1001001",
        "chat_title": "Alpha Channel",
        "chat_type": "channel",
        "can_post": True,
        "linked_at": "2026-12-31T00:00:00Z",
        "chat_username": "alpha_chan",
    })
    await storage.save_channel_record_for_user(ctx, "user-default", {
        "chat_id": "-1002002",
        "chat_title": "Team Group",
        "chat_type": "supergroup",
        "can_post": True,
        "linked_at": "2026-12-31T00:01:00Z",
        "chat_username": "",
    })

    default_rec = await storage.get_default_channel_record(ctx)
    assert default_rec is not None
    assert str(default_rec["chat_id"]) == "-1001001"

    # Switch active default via set_default_telegram_channel (called by sidebar item click)
    sel_res = await handlers_connect.set_default_telegram_channel(
        ctx, handlers_connect.ChannelIdParams(channel_id="-1002002")
    )
    assert sel_res.status == "success"
    assert sel_res.refresh_panels == ["sidebar"]
    assert sel_res.data.is_default is True
    assert sel_res.data.id == "-1002002"

    # Unknown channel fails cleanly
    missing_res = await handlers_connect.set_default_telegram_channel(
        ctx, handlers_connect.ChannelIdParams(channel_id="-1009999")
    )
    assert missing_res.status == "error"
    assert missing_res.error_code == "TG_CHANNEL_NOT_FOUND"

    # Re-saving channel record preserves is_default flag
    await storage.save_channel_record_for_user(ctx, "user-default", {
        "chat_id": "-1002002",
        "chat_title": "Team Group Renamed",
        "chat_type": "supergroup",
        "can_post": True,
        "linked_at": "2026-12-31T00:02:00Z",
        "chat_username": "",
    })
    default_after = await storage.get_default_channel_record(ctx)
    assert str(default_after["chat_id"]) == "-1002002"

    # list_telegram_channels marks active default
    list_res = await handlers_connect.list_telegram_channels(ctx, handlers_connect._NoParams())
    assert list_res.status == "success"
    assert "Team Group Renamed" in list_res.summary
    by_id = {c.id: c for c in list_res.data.items}
    assert by_id["-1002002"].is_default is True
    assert by_id["-1001001"].is_default is False

    # Sidebar highlights active default and wires click -> set_default_telegram_channel
    sidebar_payload = (await panels.sidebar(ctx)).to_dict()
    sidebar_text = str(sidebar_payload)
    assert "Active: Team Group Renamed" in sidebar_text
    assert "set_default_telegram_channel" in sidebar_text

    # Skeleton publishes default_channel_id / default_channel_title
    snap = (await skeleton.channels_overview(ctx))["response"]
    assert snap["default_channel_id"] == "-1002002"
    assert snap["default_channel_title"] == "Team Group Renamed"

    # post_to_channel works WITHOUT passing channel_id (uses active default)
    ctx.http.mock_post("sendMessage", {"ok": True, "result": {"message_id": 77}})
    draft_res = await handlers_publish.post_to_channel(
        ctx,
        handlers_publish.PostToChannelParams(text="Hello team!", confirm=False),
    )
    assert draft_res.status == "success"
    assert draft_res.data.channel_id == "-1002002"
    assert "Team Group Renamed" in draft_res.summary


@pytest.mark.asyncio
async def test_post_to_channel_without_id_reports_ambiguous_or_no_channels():
    # No channels linked
    ctx_empty = make_ctx(user_id="user-empty")
    res_empty = await handlers_publish.post_to_channel(
        ctx_empty,
        handlers_publish.PostToChannelParams(text="Hi", confirm=False),
    )
    assert res_empty.status == "error"
    assert res_empty.error_code == "TG_CHANNEL_NOT_FOUND"
    assert "sidebar" in (res_empty.error or "").lower()

    # Two channels linked with neither marked default -> ambiguous error
    ctx_amb = make_ctx(user_id="user-amb")
    await seed_channel(ctx_amb, chat_id="-1001", chat_title="Chan A", can_post=True)
    await seed_channel(ctx_amb, chat_id="-1002", chat_title="Chan B", can_post=True)
    res_amb = await handlers_publish.post_to_channel(
        ctx_amb,
        handlers_publish.PostToChannelParams(text="Hi", confirm=False),
    )
    assert res_amb.status == "error"
    assert res_amb.error_code == "TG_CHANNEL_NOT_FOUND"
    assert "default" in (res_amb.error or "").lower()

    # Single channel linked (even without explicit is_default) resolves automatically
    ctx_one = make_ctx(user_id="user-one")
    await seed_channel(ctx_one, chat_id="-1003", chat_title="Solo Group", can_post=True)
    res_one = await handlers_publish.post_to_channel(
        ctx_one,
        handlers_publish.PostToChannelParams(text="Solo post", confirm=False),
    )
    assert res_one.status == "success"
    assert res_one.data.channel_id == "-1003"

