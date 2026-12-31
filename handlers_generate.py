"""telegram-publisher · AI draft generation for a channel post.

Ties together two things that already existed separately but were never
connected: `_fetch_recent_post_texts` (handlers_read.py's t.me/s/ scrape,
same public-preview limitation — no history for private channels) as a tone
sample, and `ctx.ai.complete()` (the SDK's LLM bridge, same call shape as
sql-db's nl_to_sql / tasks' ai_breakdown_task) to actually write the post.

The output is plain text meant to be handed straight to post_to_channel —
this handler does not post anything itself, it only writes the draft. The
prompt bakes in Telegram's own hard constraints (limited HTML subset, no
headings/tables/lists as HTML) so what comes back is postable as-is rather
than needing a second pass to strip Markdown or unsupported tags.
"""
import logging

from imperal_sdk import ActionResult

from app import chat
from models import GenerateDraftParams, DraftResult
from error_codes import TG_CHANNEL_NOT_FOUND, TG_DRAFT_GENERATION_FAILED
import storage
from handlers_read import _fetch_recent_post_texts
from telegram_client import _MAX_TEXT_LEN, _MAX_CAPTION_LEN
from telegram_format import render_telegram_html, truncate_telegram_html, visible_len

log = logging.getLogger("telegram-publisher")

_ALLOWED_TAGS = "b, i, u, s, a, code, pre, blockquote, tg-spoiler"


def _build_prompt(brief: str, char_limit: int, samples: list[str]) -> str:
    # Target a RANGE, not just the ceiling. With only "max N characters" stated, a
    # model reliably lands far under it — three tight paragraphs that read like a
    # placeholder rather than a channel post. The cap is a hard limit, not a goal,
    # so the goal has to be said out loud, together with the shape a post of that
    # length should actually have.
    target_low = 900 if char_limit > 1024 else 600
    target_high = 1500 if char_limit > 1024 else 950
    constraints = (
        "You are writing a Telegram channel post. Hard constraints:\n"
        f"- Output ONLY the post body — no explanation, no surrounding code fences, no quotes around it.\n"
        f"- Max length: {char_limit} visible characters (Telegram's own hard cap for this post type).\n"
        "- Formatting: standard Markdown (**bold**, *italic*, ~~strike~~, ||spoiler||, `code`, "
        "[label](url), > blockquote) is preferred and automatically converted to Telegram HTML. "
        f"Alternatively, you may use ONLY this Telegram HTML subset: {_ALLOWED_TAGS} "
        "(use <tg-spoiler>, never <spoiler>; do NOT use <h1>/<ul>/<table>).\n"
        "- Plain unformatted text is also fine if no emphasis is needed."
    )
    constraints += (
        f"\n\nLength and shape — aim for {target_low}\u2013{target_high} characters. That is the "
        "TARGET, not the limit: a two-or-three-sentence post reads like a stub in a real "
        "channel feed. Give it room to breathe:\n"
        "- open with a hook that earns the scroll-stop — a claim or tension, not a label;\n"
        "- one paragraph of context so the topic stands on its own;\n"
        "- one paragraph on why it matters / what's actually interesting about it;\n"
        "- if there's a link, lead into it with a line on what the reader gets, then the URL;\n"
        "- close with a short forward-looking line if it fits naturally.\n"
        "Write in flowing paragraphs separated by blank lines. Never pad to hit the count — "
        "if the topic is genuinely thin, stay shorter rather than repeating yourself."
    )
    if samples:
        joined = "\n\n---\n\n".join(samples)
        constraints += (
            "\n\nMatch the tone, voice, and typical emoji/formatting habits of these "
            f"recent posts from the SAME channel (for style reference only — don't repeat their "
            f"content, and don't copy their length if they're shorter than the target above):"
            f"\n\n{joined}"
        )
    return f"{constraints}\n\nWrite a new post about: {brief}"


@chat.function(
    "generate_draft",
    action_type="read",
    description=(
        "Generate a draft post for a linked Telegram channel from a brief/topic — written "
        "within Telegram's own posting limits (character cap, limited HTML subset), and "
        "optionally matched to the channel's own tone by sampling its recent public posts. "
        "Does not post anything — hand the returned text straight to post_to_channel "
        "(confirm=false first) to preview and then publish it."
    ),
    data_model=DraftResult,
)
async def generate_draft(ctx, params: GenerateDraftParams) -> ActionResult:
    """Sample recent posts (if requested and available) for tone, then ask
    ctx.ai.complete() to write a new post to the brief within Telegram's limits."""
    record, resolve_reason = await storage.resolve_channel_record(ctx, params.channel_id)
    if not record:
        if resolve_reason == "no_channels":
            return ActionResult.error(
                "No Telegram channels or groups are linked yet — click 'Add to Channel' or 'Add to Group' "
                "in the Telegram sidebar first.",
                code=TG_CHANNEL_NOT_FOUND,
            )
        if resolve_reason == "ambiguous":
            return ActionResult.error(
                "Multiple Telegram channels/groups are linked and none is selected as default. "
                "Click a channel in the Telegram sidebar to make it active, or pass channel_id explicitly.",
                code=TG_CHANNEL_NOT_FOUND,
            )
        return ActionResult.error(
            "That channel isn't linked — check list_telegram_channels for the right channel_id.",
            code=TG_CHANNEL_NOT_FOUND,
        )
    resolved_channel_id = str(record["chat_id"])

    samples: list[str] = []
    sample_note = ""
    if params.sample_size > 0:
        texts, reason = await _fetch_recent_post_texts(ctx, record, params.sample_size)
        if texts:
            samples = texts
        else:
            sample_note = f" (tone sample skipped: {reason})" if reason else ""

    char_limit = _MAX_CAPTION_LEN if params.has_photo else _MAX_TEXT_LEN
    prompt = _build_prompt(params.brief, char_limit, samples)

    try:
        completion = await ctx.ai.complete(prompt)
        text = (completion.text or "").strip().strip("`").strip()
    except Exception as e:
        log.error("generate_draft: ctx.ai.complete failed: %s", e)
        return ActionResult.error(
            "Couldn't generate a draft right now — try again shortly.",
            retryable=True, code=TG_DRAFT_GENERATION_FAILED,
        )

    if not text:
        return ActionResult.error(
            "The AI returned an empty draft — try rephrasing the brief.",
            retryable=True, code=TG_DRAFT_GENERATION_FAILED,
        )

    # Normalize legacy invalid <spoiler> tags and apply tag-safe truncation
    # against Telegram's visible character limit (never raw text[:char_limit]
    # which can slice mid-tag and break HTML parsing).
    text = text.replace("<spoiler>", "<tg-spoiler>").replace("</spoiler>", "</tg-spoiler>")
    rendered = render_telegram_html(text, fmt="auto")
    if visible_len(rendered) > char_limit:
        text = truncate_telegram_html(rendered, char_limit)

    chat_title = record.get("chat_title", resolved_channel_id)
    summary = f"Draft written for \"{chat_title}\""
    summary += f", matched to the tone of {len(samples)} recent post(s)" if samples else " (no tone sample used"
    summary += ")" if not samples else ""
    summary += sample_note
    summary += " — this is just the text, nothing posted. Pass it to post_to_channel to preview and publish."

    return ActionResult.success(
        DraftResult(
            id=resolved_channel_id, title="Draft", kind="telegram_draft",
            channel_id=resolved_channel_id, text=text,
            based_on_sample=bool(samples), sample_count=len(samples),
        ),
        summary=summary,
    )
