"""telegram-publisher · publishing to a linked channel.

Straightforward Bot API sendMessage/sendPhoto — the only real design
decision here is the pre-flight check: `can_post` on the stored tg_channels
record (set from my_chat_member's `can_post_messages` flag, see
handlers_connect.py) is checked BEFORE calling Telegram, not just relying on
Telegram's own 403 if it's missing. Two reasons this matters, not just
belt-and-suspenders:
  1. A clearer error message — Telegram's own 403 for "bot lacks
     can_post_messages" reads identically to "bot isn't a member at all",
     which would confuse a user who thinks they already added the bot.
  2. The channel-admin-grants-partial-rights case flagged during the
     original research (extensions/telegram-publisher.md §7 step 4) — admin
     rights are granular, "is admin" != "can post" is a real, distinct
     state Telegram allows.
"""
import html
import logging

from imperal_sdk import ActionResult, ui

from app import chat
from models import (
    PostToChannelParams, PostToChannelsParams, ChannelIdParams,
    PostResult, BulkPostResult, DisconnectResult,
)
from error_codes import TG_CHANNEL_NOT_FOUND, TG_BOT_CANNOT_POST, TG_SEND_FAILED, TG_BOT_UNREACHABLE
import storage
import telegram_client as tg
from telegram_format import (
    render_telegram_html,
    telegram_html_for_panel_preview,
    truncate_telegram_html,
    visible_len,
)

log = logging.getLogger("telegram-publisher")


async def _resolve_photo(ctx, params: PostToChannelParams) -> tuple[str | None, bool]:
    """Decide which image this post carries: (photo, came_from_staging).

    `photo` is whatever sendPhoto accepts as its `photo` field — either the
    caller's public URL or a Telegram file_id from the staging slot; both are
    plain strings on the wire, so the caller needs no branch for them.

    An explicit photo_url wins over the staged photo. The staged one is the
    implicit "the photo I attached earlier" default, and something the user
    named right now must never be silently overridden by it.

    The flag matters because the slot may only be cleared for a post that
    actually used it — clearing it after a post that carried a URL instead
    would throw away a photo the user is still waiting to publish.
    """
    if params.photo_url:
        return params.photo_url, False
    staged = await storage.get_staged_photo(ctx)
    if staged and staged.get("file_id"):
        return staged["file_id"], True
    return None, False


def _channel_resolve_error(reason: str) -> ActionResult:
    if reason == "no_channels":
        return ActionResult.error(
            "No Telegram channels or groups are linked yet — click 'Add to Channel' or 'Add to Group' "
            "in the Telegram sidebar to connect one.",
            code=TG_CHANNEL_NOT_FOUND,
            needs_human={
                "kind": "means",
                "what": "Add the Telegram bot to a channel or group from the Telegram sidebar.",
            },
        )
    if reason == "ambiguous":
        return ActionResult.error(
            "Multiple Telegram channels/groups are linked and none is selected as default. "
            "Click a channel in the Telegram sidebar to make it active, or pass channel_id explicitly.",
            code=TG_CHANNEL_NOT_FOUND,
        )
    return ActionResult.error(
        "That channel isn't linked — check list_telegram_channels for the right channel_id.",
        code=TG_CHANNEL_NOT_FOUND,
    )


def _preview_ui(
    record: dict,
    params: PostToChannelParams,
    rendered_html: str,
    staged: dict | None = None,
):
    """Render exactly what post_to_channel would send, so the draft looks the
    same in chat as the real Telegram post would: same canonical Telegram HTML,
    same photo (if any), plus the confirmation reminder itself."""
    chat_title = record.get("chat_title", str(record.get("chat_id", params.channel_id)))
    children = [
        ui.Stack(direction="h", gap=2, children=[
            ui.Icon("Send"),
            ui.Text(f"Draft \u2192 \"{chat_title}\""),
        ]),
    ]
    if params.photo_url:
        children.append(ui.Image(src=params.photo_url, alt="Post photo"))
    elif staged:
        # A staged photo has no renderable URL — the only one Telegram offers
        # embeds the bot token (see handlers_media). Name it instead; the
        # author already got the image itself as a DM when they uploaded it.
        name = staged.get("name") or "attached photo"
        dims = f" · {staged['width']}×{staged['height']}" if staged.get("width") else ""
        children.append(ui.Stack(direction="h", gap=2, children=[
            ui.Icon("Image"),
            ui.Text(f"With photo: {name}{dims}", variant="caption"),
        ]))
    children.append(ui.Html(content=telegram_html_for_panel_preview(rendered_html), theme="dark"))
    children.append(ui.Alert(
        title="Not sent yet",
        message="This is a preview only — nothing has been posted to Telegram. "
                "Call post_to_channel again with confirm=true to actually publish it.",
        type="info",
    ))
    return ui.Stack(gap=3, children=children)


def _crosspost_preview_ui(
    resolved_channels: list[dict],
    params: PostToChannelsParams,
    rendered_html: str,
    staged: dict | None = None,
):
    """WYSIWYG preview card for post_to_channels (confirm=false)."""
    titles = [rec.get("chat_title", str(rec.get("chat_id", ""))) for rec in resolved_channels]
    target_label = ", ".join(f"\"{t}\"" for t in titles)
    children = [
        ui.Stack(direction="h", gap=2, children=[
            ui.Icon("Send"),
            ui.Text(f"Crosspost draft ({len(titles)}) \u2192 {target_label}"),
        ]),
    ]
    if params.photo_url:
        children.append(ui.Image(src=params.photo_url, alt="Post photo"))
    elif staged:
        name = staged.get("name") or "attached photo"
        dims = f" · {staged['width']}×{staged['height']}" if staged.get("width") else ""
        children.append(ui.Stack(direction="h", gap=2, children=[
            ui.Icon("Image"),
            ui.Text(f"With photo: {name}{dims}", variant="caption"),
        ]))
    children.append(ui.Html(content=telegram_html_for_panel_preview(rendered_html), theme="dark"))
    children.append(ui.Alert(
        title="Not sent yet",
        message=(
            f"This is a preview only — nothing has been posted to Telegram yet. "
            f"Call post_to_channels again with confirm=true to publish to all {len(titles)} channel(s)."
        ),
        type="info",
    ))
    return ui.Stack(gap=3, children=children)


def _build_draft_dm_html(target_label: str, rendered_html: str, max_visible: int) -> str:
    """Wrap the rendered Telegram HTML body in escaped draft framing while
    keeping total visible length within `max_visible` via tag-safe truncation."""
    header = f"\U0001F4DD <b>Draft</b> \u2014 will post to {html.escape(target_label, quote=False)}:\n\n"
    footer = "\n\n<i>Not sent yet. Confirm back in chat with Webbee to actually publish it.</i>"
    body = rendered_html if rendered_html else "<i>(empty)</i>"
    framing_len = visible_len(header) + visible_len(footer)
    body_budget = max(0, max_visible - framing_len)
    if visible_len(body) > body_budget:
        suffix = "\u2026" if body_budget >= 4 else ""
        body = truncate_telegram_html(body, body_budget, suffix=suffix)
    return f"{header}{body}{footer}"


async def _dm_draft_to_user(
    ctx,
    target_label: str,
    rendered_html: str,
    *,
    photo_url: str | None = None,
    photo: str | None = None,
) -> None:
    """Best-effort WYSIWYG draft DM: send the exact same canonical Telegram HTML
    that confirm=true will publish, using `parse_mode="HTML"` plus the two-step
    400 fallback (`force_telegram_html_safe` -> plain text) so a draft never
    vanishes silently.

    Fire-and-forget by design: the in-chat preview (`_preview_ui`) is the
    source of truth for the ActionResult — a failure to DM (user never linked
    telegram_user_id, blocked the bot, transport hiccup) is logged, never
    raised or turned into a preview error.
    """
    try:
        link = await storage.get_telegram_user_link(ctx)
        if not link or not link.get("telegram_user_id"):
            return  # user never linked their Telegram account to this bot — nothing to DM

        media_photo = photo_url or photo
        if media_photo:
            dm_html = _build_draft_dm_html(target_label, rendered_html, tg._MAX_CAPTION_LEN)
            resp = await tg.tg_send_html(
                ctx,
                "sendPhoto",
                {"chat_id": link["telegram_user_id"], "photo": media_photo, "caption": dm_html},
                text_field="caption",
                max_visible=tg._MAX_CAPTION_LEN,
            )
        else:
            dm_html = _build_draft_dm_html(target_label, rendered_html, tg._MAX_TEXT_LEN)
            resp = await tg.tg_send_html(
                ctx,
                "sendMessage",
                {
                    "chat_id": link["telegram_user_id"],
                    "text": dm_html,
                    "disable_web_page_preview": True,
                },
                text_field="text",
                max_visible=tg._MAX_TEXT_LEN,
            )
        if not tg.tg_ok(resp):
            log.warning(
                "post_to_channel: Telegram rejected draft DM (%s): %s",
                getattr(resp, "status_code", "?"),
                tg.tg_error_from(resp),
            )
    except Exception as e:
        log.warning("post_to_channel: could not DM draft to linked user: %s", e)


@chat.function(
    "post_to_channel",
    action_type="write",
    description=(
        "Publish a post to one of your linked Telegram channels. Optionally attach a photo "
        "by URL, or leave photo_url empty to use the photo the user uploaded in the panel — "
        "a pending photo is picked up automatically and cleared once the post goes out. "
        "IMPORTANT: when the user says they attached a photo, just write the post and call "
        "this tool — the photo is already on Telegram's side and is attached by reference. "
        "You do NOT need to see, read or receive the image file, and you cannot: no tool "
        "returns image content. Never refuse or stall a post because the file is not visible "
        "to you; check get_telegram_connection_status if you want to confirm one is pending. "
        "Requires the bot to have 'Post messages' permission on that channel. "
        "ALWAYS a two-step flow: call it first WITHOUT confirm to produce a draft (shown in "
        "chat and DM'd to the author by the publishing bot itself), and only call it again "
        "with confirm=true after the author has approved that specific draft. Never publish "
        "on the first call — 'post it' authorises the draft, not the publication."
    ),
    effects=["telegram.post"],
    event="telegram-publisher-extension.post_published",
    data_model=PostResult,
)
async def post_to_channel(ctx, params: PostToChannelParams) -> ActionResult:
    """Send a text or photo post to a linked channel, after pre-flight can_post check.

    Own explicit two-step confirm-flow (same pattern as github-connector's
    merge_pull_request/delete_branch): the first call (confirm=false, the
    default) renders a draft preview — exactly what will be posted and to
    which channel — and never touches the Telegram API. Only a second call
    with confirm=true actually calls sendMessage/sendPhoto.
    """
    record, resolve_reason = await storage.resolve_channel_record(ctx, params.channel_id)
    if not record:
        return _channel_resolve_error(resolve_reason)
    resolved_channel_id = str(record["chat_id"])
    if not record.get("can_post", False):
        chat_title = record.get("chat_title", resolved_channel_id)
        return ActionResult.error(
            f"The bot is admin on \"{chat_title}\" but doesn't have "
            "'Post messages' permission — grant it from Telegram's channel admin settings and try again.",
            code=TG_BOT_CANNOT_POST,
            needs_human={
                "kind": "means",
                "what": f"Grant 'Post messages' permission to the Telegram bot in \"{chat_title}\".",
            },
        )

    photo, from_staging = await _resolve_photo(ctx, params)
    staged_meta = await storage.get_staged_photo(ctx) if from_staging else None

    # Render once into canonical Telegram HTML so panel preview, DM draft, and
    # live channel publication are strictly WYSIWYG and never disagree.
    rendered_html = render_telegram_html(params.text, fmt=params.format)

    # A photo post is captioned, and Telegram caps captions at 1024 visible
    # characters against 4096 for a plain message — so measure visible_len on
    # the rendered HTML (tags stripped, entities unescaped), matching Telegram.
    max_len = tg._MAX_CAPTION_LEN if photo else tg._MAX_TEXT_LEN
    vis_len = visible_len(rendered_html)
    if vis_len > max_len:
        extra = " (a post with a photo is a captioned post, and captions are capped lower)" if photo else ""
        return ActionResult.error(
            f"Post text is too long — {vis_len} characters against Telegram's "
            f"{max_len}-character limit{extra}. Shorten it and try again.",
            code="TG_MESSAGE_TOO_LONG",
        )

    chat_title = record.get("chat_title", resolved_channel_id)
    if not params.confirm:
        await ctx.log(
            f"post_to_channel: preview only (awaiting confirm) \u2014 channel '{resolved_channel_id}'",
            level="info",
        )
        await _dm_draft_to_user(
            ctx,
            f"\"{chat_title}\"",
            rendered_html,
            photo_url=params.photo_url,
            photo=photo,
        )
        return ActionResult.success(
            PostResult(
                id=resolved_channel_id, title="Draft", kind="telegram_post_draft",
                channel_id=resolved_channel_id, needs_confirmation=True,
            ),
            summary=(
                f"Draft ready for \"{chat_title}\" \u2014 nothing sent yet. "
                "Call again with confirm=true to publish it."
            ),
            ui=_preview_ui(record, params, rendered_html, staged=staged_meta),
        )

    try:
        if photo:
            resp = await tg.tg_send_html(
                ctx,
                "sendPhoto",
                {"chat_id": record["chat_id"], "photo": photo, "caption": rendered_html},
                text_field="caption",
                max_visible=tg._MAX_CAPTION_LEN,
            )
        else:
            resp = await tg.tg_send_html(
                ctx,
                "sendMessage",
                {
                    "chat_id": record["chat_id"],
                    "text": rendered_html,
                    "disable_web_page_preview": params.disable_preview,
                },
                text_field="text",
                max_visible=tg._MAX_TEXT_LEN,
            )
    except Exception as e:
        log.error("post_to_channel: transport error: %s", e)
        return ActionResult.error("Could not reach Telegram — try again shortly.", retryable=True, code=TG_BOT_UNREACHABLE)

    if not tg.tg_ok(resp):
        return ActionResult.error(tg.tg_error_from(resp), code=TG_SEND_FAILED)

    # Defensive: the message IS already sent at this point, so a shape surprise
    # here must not surface as a failure — that would tell the user the post
    # didn't go out while it actually did. Degrade to "posted, no deep link".
    result = tg.tg_result(resp) or {}
    message_id = result.get("message_id", 0)
    chat_username = (result.get("chat") or {}).get("username")
    link = f"https://t.me/{chat_username}/{message_id}" if chat_username and message_id else None

    # The staged photo has served its purpose — free the slot so it can't ride
    # along on the next, unrelated post. Only when the post actually used it,
    # and only after a confirmed send: a failure above returns early, leaving
    # the photo staged for the retry.
    if from_staging:
        try:
            await storage.clear_staged_photo(ctx)
        except Exception as e:
            # The post IS published; a bookkeeping failure must not report it as failed.
            log.warning("post_to_channel: published but could not clear staged photo: %s", e)

    return ActionResult.success(
        summary=f"Posted to \"{record.get('chat_title', resolved_channel_id)}\".",
        data=PostResult(
            id=str(message_id), title="Post", kind="telegram_post",
            channel_id=resolved_channel_id, message_id=message_id, link=link,
        ),
        refresh_panels=["sidebar"] if from_staging else None,
    )


# ─── Batch crossposting (SDK 5.15+ bulk contract) ─────────────────────────── #

MAX_BULK_CHANNELS = 20
_TELEGRAM_BULK_CONCURRENCY = 4


@chat.function(
    "post_to_channels",
    action_type="write",
    description=(
        "Publish the SAME post to MULTIPLE linked Telegram channels at once (crossposting). "
        "Pass a list of channel_ids, post text, and optional photo_url. "
        "Always a two-step flow: first call (confirm=false) checks channel permissions and returns "
        "a preview draft of the crosspost across all target channels; second call (confirm=true) "
        "dispatches the message to each channel with bounded concurrency and returns a per-channel report."
    ),
    effects=["telegram.post"],
    event="telegram-publisher-extension.post_published",
    data_model=BulkPostResult,
)
async def post_to_channels(ctx, params: PostToChannelsParams) -> ActionResult:
    """Crosspost to multiple linked channels concurrently with bounded rate limits."""
    from models import PostToChannelsItemResult, BulkPostResult
    import asyncio

    channel_ids = list(dict.fromkeys(str(cid).strip() for cid in params.channel_ids if str(cid).strip()))
    if not channel_ids:
        return ActionResult.error("No channel_ids provided.", code="VALIDATION_MISSING_FIELD")
    if len(channel_ids) > MAX_BULK_CHANNELS:
        return ActionResult.error(
            f"Too many channels in one batch ({len(channel_ids)}). Maximum is {MAX_BULK_CHANNELS}.",
            code="BULK_LIMIT_EXCEEDED",
        )

    # 1. Resolve and validate all unique channels upfront.
    resolved_channels = []
    missing_channels = []
    no_perm_channels = []

    for cid in channel_ids:
        rec = await storage.get_channel_record(ctx, cid)
        if not rec:
            missing_channels.append(cid)
        elif not rec.get("can_post", False):
            no_perm_channels.append(rec.get("chat_title", cid))
        else:
            resolved_channels.append(rec)

    if missing_channels:
        return ActionResult.error(
            f"The following channel IDs are not linked: {', '.join(missing_channels)}. Check list_telegram_channels.",
            code=TG_CHANNEL_NOT_FOUND,
        )
    if no_perm_channels:
        return ActionResult.error(
            f"Bot lacks 'Post messages' permission on: {', '.join(no_perm_channels)}. Grant permission in channel settings.",
            code=TG_BOT_CANNOT_POST,
            needs_human={
                "kind": "means",
                "what": f"Grant 'Post messages' permission to the Telegram bot on: {', '.join(no_perm_channels)}.",
            },
        )

    photo, from_staging = await _resolve_photo(ctx, PostToChannelParams(
        channel_id=channel_ids[0], text=params.text, photo_url=params.photo_url,
    ))
    staged_meta = await storage.get_staged_photo(ctx) if from_staging else None

    rendered_html = render_telegram_html(params.text, fmt=params.format)
    max_len = tg._MAX_CAPTION_LEN if photo else tg._MAX_TEXT_LEN
    vis_len = visible_len(rendered_html)
    if vis_len > max_len:
        return ActionResult.error(
            f"Post text is too long ({vis_len} chars). Limit is {max_len} chars.",
            code="TG_MESSAGE_TOO_LONG",
        )

    # Preview mode — WYSIWYG panel card + formatted DM draft, matching post_to_channel
    if not params.confirm:
        results = [
            PostToChannelsItemResult(
                channel_id=str(rec.get("chat_id", "")),
                channel_title=rec.get("chat_title", str(rec.get("chat_id", ""))),
                status="preview",
            )
            for rec in resolved_channels
        ]
        target_titles = ", ".join(f"\"{r.channel_title}\"" for r in results)
        await _dm_draft_to_user(
            ctx,
            f"{len(resolved_channels)} channel(s) ({target_titles})",
            rendered_html,
            photo_url=params.photo_url,
            photo=photo,
        )
        return ActionResult.success(
            data=BulkPostResult(
                id="crosspost_preview",
                title="Crosspost Draft",
                kind="telegram_crosspost_draft",
                total=len(resolved_channels),
                succeeded_count=0,
                failed_count=0,
                needs_confirmation=True,
                results=results,
            ),
            summary=(
                f"Crosspost draft ready for {len(resolved_channels)} channel(s) \u2014 nothing sent yet. "
                "Call again with confirm=true to publish to all of them."
            ),
            ui=_crosspost_preview_ui(resolved_channels, params, rendered_html, staged=staged_meta),
        )

    # Execution with bounded semaphore to avoid Telegram API rate limits
    sem = asyncio.Semaphore(_TELEGRAM_BULK_CONCURRENCY)

    async def _send_one(rec: dict) -> PostToChannelsItemResult:
        cid_str = str(rec.get("chat_id", ""))
        async with sem:
            try:
                if photo:
                    resp = await tg.tg_send_html(
                        ctx,
                        "sendPhoto",
                        {"chat_id": rec["chat_id"], "photo": photo, "caption": rendered_html},
                        text_field="caption",
                        max_visible=tg._MAX_CAPTION_LEN,
                    )
                else:
                    resp = await tg.tg_send_html(
                        ctx,
                        "sendMessage",
                        {
                            "chat_id": rec["chat_id"],
                            "text": rendered_html,
                            "disable_web_page_preview": params.disable_preview,
                        },
                        text_field="text",
                        max_visible=tg._MAX_TEXT_LEN,
                    )
                if not tg.tg_ok(resp):
                    return PostToChannelsItemResult(
                        channel_id=cid_str,
                        channel_title=rec.get("chat_title", cid_str),
                        status="error",
                        error=tg.tg_error_from(resp),
                    )
                res = tg.tg_result(resp) or {}
                mid = res.get("message_id", 0)
                u = (res.get("chat") or {}).get("username")
                link = f"https://t.me/{u}/{mid}" if u and mid else None
                return PostToChannelsItemResult(
                    channel_id=cid_str,
                    channel_title=rec.get("chat_title", cid_str),
                    status="ok",
                    message_id=mid,
                    link=link,
                )
            except Exception as exc:
                return PostToChannelsItemResult(
                    channel_id=cid_str,
                    channel_title=rec.get("chat_title", cid_str),
                    status="error",
                    error=str(exc),
                )

    tasks = [_send_one(rec) for rec in resolved_channels]
    results = await asyncio.gather(*tasks)

    if from_staging:
        try:
            await storage.clear_staged_photo(ctx)
        except Exception as e:
            log.warning("post_to_channels: published but could not clear staged photo: %s", e)

    succeeded = [r for r in results if r.status == "ok"]
    failed = [r for r in results if r.status != "ok"]

    return ActionResult.success(
        summary=f"Crossposted to {len(succeeded)}/{len(results)} channel(s).",
        data=BulkPostResult(
            id="crosspost_result",
            title="Crosspost Result",
            kind="telegram_crosspost",
            total=len(results),
            succeeded_count=len(succeeded),
            failed_count=len(failed),
            results=list(results),
        ),
        refresh_panels=["sidebar"] if from_staging else None,
    )


@chat.function(
    "disconnect_telegram_channel",
    action_type="destructive",
    description=(
        "Unlink a Telegram channel from Imperal. Does NOT remove the bot from the channel on "
        "Telegram's side — do that manually if you also want the bot gone. Just makes Imperal "
        "forget about it."
    ),
    effects=["telegram.disconnect"],
    event="telegram-publisher-extension.channel_disconnected",
    data_model=DisconnectResult,
)
async def disconnect_telegram_channel(ctx, params: ChannelIdParams) -> ActionResult:
    """Delete the stored tg_channels record for this channel."""
    deleted = await storage.delete_channel_record(ctx, params.channel_id)
    if not deleted:
        return ActionResult.error("That channel isn't linked — nothing to disconnect.", code=TG_CHANNEL_NOT_FOUND)

    # Drop the cached post digest too, or the skeleton would keep advertising
    # the style and recent posts of a channel that is no longer linked.
    # Bookkeeping only: a failure here must not fail the disconnect itself.
    try:
        await storage.delete_post_digest(ctx, params.channel_id)
    except Exception as e:
        log.warning("disconnect_telegram_channel: unlinked but could not drop digest: %s", e)
    return ActionResult.success(
        summary="Channel unlinked from Imperal.",
        data=DisconnectResult(id=params.channel_id, title="Disconnected", kind="telegram_channel",
                               channel_id=params.channel_id, disconnected=True),
        refresh_panels=["sidebar"],
    )
