"""telegram-publisher · sidebar panel — connection status, linked channels & media staging (SDK 6.18.1).

Polished, 100% deployer-safe DUI layout:
- Disconnected state: Empty prompt + primary Telegram deep-link Connect button + 3-step onboarding card.
- Connected state: sticky status header with Avatar, Connected Badge & Refresh button,
  channel readiness Stats, searchable Linked Channels card with @username links & permission alerts,
  and Next Post Media card for staging/clearing a photo attachment.
"""
from imperal_sdk import ui

from app import ext
import handlers_connect
import storage


def _channel_badge(record: dict) -> ui.Badge:
    if record.get("can_post"):
        return ui.Badge(label="can post", color="green")
    return ui.Badge(label="read only", color="yellow")


def _channel_icon(record: dict) -> str:
    chat_type = (record.get("chat_type") or "").lower()
    if chat_type == "channel":
        return "Megaphone"
    return "Users"


def _channel_subtitle(record: dict) -> str:
    parts: list[str] = []
    username = (record.get("chat_username") or "").lstrip("@")
    if username:
        parts.append(f"@{username}")
    chat_type = record.get("chat_type", "")
    if chat_type:
        parts.append(chat_type.capitalize())
    return " · ".join(parts)


def _add_bot_bar(channel_url: str, group_url: str, manual_open: bool) -> list:
    """Quick-connect buttons: native Telegram pickers + manual fallback toggle."""
    buttons = []
    if channel_url:
        buttons.append(ui.Button(
            "Add to Channel",
            icon="Megaphone",
            variant="primary",
            size="sm",
            on_click=ui.Open(channel_url),
        ))
    if group_url:
        buttons.append(ui.Button(
            "Add to Group",
            icon="Users",
            variant="secondary",
            size="sm",
            on_click=ui.Open(group_url),
        ))
    buttons.append(ui.Button(
        "Close form" if manual_open else "Link by @",
        icon="X" if manual_open else "Link",
        variant="ghost",
        size="sm",
        on_click=ui.Call("__panel__sidebar", view="" if manual_open else "link_manual"),
    ))
    return buttons


def _manual_link_card() -> ui.Card:
    """Fallback GUI form to link an existing channel/group without typing in chat."""
    return ui.Card(
        title="Link Existing Chat",
        subtitle="Only needed if the bot was added before",
        content=ui.Stack(gap=2, children=[
            ui.Text(
                "Enter the channel @username, t.me link, or numeric chat ID (bot must already be admin).",
                variant="caption",
            ),
            ui.Form(
                action="link_channel",
                submit_label="Link Channel / Group",
                children=[
                    # Deployer DUI validator accepts only: on_submit, param_name, placeholder, value.
                    ui.Input(
                        placeholder="@mychannel or -1001234567890",
                        param_name="channel",
                    ),
                ],
            ),
            ui.Button(
                "Cancel",
                icon="X",
                variant="ghost",
                size="sm",
                on_click=ui.Call("__panel__sidebar", view=""),
            ),
        ]),
    )


def _photo_section(staged: dict | None):
    """The attach-a-photo card: either the upload dropzone, or what's pending.

    This widget is the ONLY route a file has into this extension — a photo
    attached to a chat message never reaches an extension at all (nothing in
    the SDK's Context carries message attachments), so the panel has to own
    the upload.

    Nothing here renders the image itself: the only URL Telegram exposes for a
    stored file embeds the bot token, which is an app-scope secret shared by
    every user of this extension — putting it in an <img src> would hand it to
    the browser. The author's preview is the copy the bot DM's them on upload
    (see handlers_media.upload_post_photo).
    """
    if staged and staged.get("file_id"):
        name = staged.get("name") or "photo"
        dims = ""
        if staged.get("width") and staged.get("height"):
            dims = f"{staged['width']}×{staged['height']}"
        meta_line = f"{name} · {dims}" if dims else name
        return ui.Card(
            title="Next Post Media",
            subtitle="1 photo staged for next post",
            content=ui.Stack(gap=2, children=[
                ui.Stack(direction="h", gap=2, align="center", children=[
                    ui.Text(meta_line, variant="subheading"),
                    ui.Badge(label="pending", color="blue"),
                ]),
                ui.Text(
                    "Your next post goes out with this photo — the text becomes its "
                    "caption, capped at 1024 characters instead of 4096.",
                    variant="caption",
                ),
                ui.Button(
                    "Remove photo", icon="X", variant="secondary", size="sm",
                    on_click=ui.Call("clear_staged_photo"),
                ),
            ]),
        )

    return ui.Card(
        title="Next Post Media",
        subtitle="Optional image attachment",
        content=ui.Stack(gap=2, children=[
            ui.Text(
                "Drop an image here (up to 10 MB) to attach it to your next Telegram post.",
                variant="caption",
            ),
            # Only the 5 parameters below are accepted by the deploy validator.
            ui.FileUpload(
                param_name="files",
                accept="image/*",
                max_size_mb=10,          # Telegram's own cap for sendPhoto
                multiple=False,          # single-slot staging, see storage.py
                on_upload=ui.Call("upload_post_photo"),
            ),
        ]),
    )


@ext.panel(
    "sidebar",
    slot="left",
    title="Telegram",
    default_width=280,
    min_width=200,
    max_width=400,
    stale_while_revalidate=True,
    cache_ttl=60,
    refresh=(
        "on_event:telegram-publisher-extension.connect_telegram,"
        "telegram-publisher-extension.channel_connected,"
        "telegram-publisher-extension.channel_disconnected,"
        "telegram-publisher-extension.channel_selected,"
        "telegram-publisher-extension.photo_staged,"
        "telegram-publisher-extension.photo_cleared,"
        "telegram-publisher-extension.post_published"
    ),
)
async def sidebar(ctx, view: str = "", **kwargs):
    link = await storage.get_telegram_user_link(ctx)

    if not link:
        deep_link = await handlers_connect.create_connect_deep_link(ctx)
        children = [
            ui.Empty(
                message="Connect Telegram to link channels, stage photos, and publish posts.",
                icon="Send",
            )
        ]
        if deep_link:
            children.append(ui.Button(
                "Connect Telegram", icon="Send", variant="primary",
                on_click=ui.Open(deep_link),
            ))
            children.append(ui.Card(
                title="Quick Setup",
                subtitle="3 steps to publish",
                content=ui.Stack(gap=1, children=[
                    ui.Text("1. Click Connect Telegram and press Start in the bot", variant="caption"),
                    ui.Text("2. Click Add to Channel or Add to Group right here in the sidebar", variant="caption"),
                    ui.Text("3. Pick your active chat, attach media, and publish without typing IDs", variant="caption"),
                ]),
            ))
        else:
            children.append(ui.Alert(
                title="Bot not configured",
                message="Telegram bot credentials are not configured yet. Contact the extension developer.",
                type="warning",
            ))
        return ui.Stack(gap=3, children=children)

    channels = await storage.list_channel_records(ctx)
    staged = await storage.get_staged_photo(ctx)
    default_record = await storage.get_default_channel_record(ctx)
    default_cid = str(default_record["chat_id"]) if default_record else ""
    channel_url, group_url = await handlers_connect.create_add_bot_links(ctx)
    manual_open = (view == "link_manual")

    tg_username = (link.get("telegram_username") or "").lstrip("@")
    header_title = f"@{tg_username}" if tg_username else "Telegram"
    avatar_char = tg_username[:1].upper() if tg_username else "T"

    header = ui.Stack(
        direction="h",
        justify="between",
        align="center",
        sticky=True,
        gap=2,
        children=[
            ui.Stack(direction="h", gap=2, align="center", children=[
                ui.Avatar(fallback=avatar_char),
                ui.Stack(direction="v", gap=1, children=[
                    ui.Text(header_title, variant="subheading"),
                    ui.Badge(label="Connected", color="green"),
                ]),
            ]),
            ui.Button(
                "Refresh", icon="RefreshCw", variant="ghost", size="sm",
                on_click=ui.Call("__panel__sidebar", view=view),
            ),
        ],
    )

    body_children: list = []

    if not channels:
        # Distinguish the ordinary case from the genuinely stuck one. Adding the bot
        # before connecting Telegram is now handled automatically (the promotion event
        # is parked in tg_pending_channels and claimed on bind). The native Telegram
        # picker buttons let the user pick any channel or group directly in Telegram
        # with admin rights pre-filled, and the manual form covers pre-webhook chats.
        body_children.append(ui.Card(
            title="Connect a Channel or Group",
            subtitle="Pick a chat directly in Telegram",
            content=ui.Stack(gap=2, children=[
                ui.Empty(
                    message="Pick a channel or group in Telegram — required admin rights "
                            "are pre-selected and it will appear here automatically.",
                    icon="Radio",
                ),
                ui.Stack(
                    direction="h",
                    gap=2,
                    wrap=True,
                    children=_add_bot_bar(channel_url, group_url, manual_open),
                ),
            ]),
        ))
        if manual_open:
            body_children.append(_manual_link_card())
    else:
        active = sum(1 for r in channels if r.get("can_post"))
        readonly_count = len(channels) - active
        body_children.append(ui.Stats([
            ui.Stat(label="Channels", value=len(channels), icon="Radio", color="blue"),
            ui.Stat(
                label="Postable",
                value=active,
                icon="Send",
                color="green" if active == len(channels) else "amber",
            ),
        ], columns=2))

        body_children.append(ui.Stack(
            direction="h",
            gap=2,
            wrap=True,
            children=_add_bot_bar(channel_url, group_url, manual_open),
        ))

        if manual_open:
            body_children.append(_manual_link_card())

        if readonly_count > 0:
            body_children.append(ui.Alert(
                title="Read-only channel",
                message=(
                    f"{readonly_count} channel(s) lack 'Post messages' permission. "
                    "Grant it in Telegram channel admin settings to publish."
                ),
                type="warning",
            ))

        if len(channels) > 1 and not default_cid:
            body_children.append(ui.Alert(
                title="Pick an active chat",
                message="Click any channel or group below so chat commands target it automatically.",
                type="info",
            ))

        items = []
        for r in channels:
            cid = str(r.get("chat_id"))
            title = r.get("chat_title", cid)
            username = (r.get("chat_username") or "").lstrip("@")
            is_default = (cid == default_cid)
            actions = []
            if not is_default:
                actions.append({
                    "icon": "Check",
                    "label": "Set active",
                    "on_click": ui.Call("set_default_telegram_channel", channel_id=cid),
                })
            if username:
                actions.append({
                    "icon": "ExternalLink",
                    "on_click": ui.Open(f"https://t.me/{username}"),
                })
            actions.append({
                "icon": "Trash2",
                "on_click": ui.Call("disconnect_telegram_channel", channel_id=cid),
                "confirm": f"Unlink \"{title}\"? The bot stays admin on Telegram's side.",
            })
            items.append(ui.ListItem(
                id=cid,
                title=title,
                subtitle=_channel_subtitle(r),
                meta="Active" if is_default else "",
                icon=_channel_icon(r),
                badge=_channel_badge(r),
                selected=is_default,
                on_click=ui.Call("set_default_telegram_channel", channel_id=cid),
                actions=actions,
            ))

        if default_record:
            default_title = default_record.get("chat_title", default_cid)
            list_subtitle = f"Active: {default_title} · {active}/{len(channels)} postable"
        else:
            list_subtitle = f"{active} of {len(channels)} ready to publish · Click to set active"

        body_children.append(ui.Card(
            title=f"Linked Channels ({len(channels)})",
            subtitle=list_subtitle,
            content=ui.List(
                items=items,
                searchable=len(items) > 5,
                page_size=20 if len(items) > 20 else 0,
            ),
        ))

    return ui.Stack(gap=3, children=[
        header,
        ui.Divider(),
        *body_children,
        _photo_section(staged),
    ])
