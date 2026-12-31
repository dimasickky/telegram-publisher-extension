"""telegram-publisher · canonical Markdown -> Telegram HTML renderer, tag-safe
truncation, and two-step 400 parse-error fallback.

Pure stdlib (no extra runtime dependencies). Mirrors the canonical formatting
pipeline used by Imperal's primary Telegram connector:
  1. Convert Markdown (**bold**, __bold__, *italic*, _italic_, ~~strike~~,
     ||spoiler|| -> <tg-spoiler>, `code`, ```pre```, [label](url),
     <https://...>, > blockquote, # headings, lists, GFM tables, --- rules)
     into strictly valid, entity-escaped Telegram Bot API HTML.
  2. In `format="auto"` (default), also preserve existing valid Telegram HTML
     tags (normalizing legacy `<spoiler>` -> `<tg-spoiler>`) so callers that
     already pass Telegram HTML continue to work seamlessly.
  3. Measure visible length (`visible_len`) and truncate without ever splitting
     an open HTML tag or character entity (`truncate_telegram_html`), closing
     open tags in LIFO order.
  4. Provide `force_telegram_html_safe` + `telegram_html_to_plain` for the
     two-step fallback on Telegram HTTP 400 `can't parse entities` errors.
"""
from __future__ import annotations

import html
import re
from typing import Literal

FormatMode = Literal["auto", "markdown", "html"]

# Official Telegram Bot API HTML allowlist (Bot API 7.x–10.x).
_SIMPLE_TAGS = frozenset({
    "b", "strong", "i", "em", "u", "ins", "s", "strike", "del",
    "code", "pre", "tg-spoiler",
})
_ALL_ALLOWED_TAGS = _SIMPLE_TAGS | frozenset({"a", "blockquote", "span", "tg-emoji"})
_SAFE_URL_SCHEMES = ("http://", "https://", "tg://", "mailto:")
_ENTITY_RE = re.compile(r"&(?:amp|lt|gt|quot|#\d+|#x[0-9a-fA-F]+);")
_BARE_AMP_RE = re.compile(r"&(?!(?:amp|lt|gt|quot|#\d+|#x[0-9a-fA-F]+);)")

_FENCE_RE = re.compile(r"```([A-Za-z0-9_+#.-]*)\n(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"(``+)([^`\n]+?)\1|`([^`\n]+)`")
_AUTOLINK_RE = re.compile(r"<((?:https?|tg)://[^\s<>]+)>")
_MD_LINK_RE = re.compile(r"\[([^\[\]\n]+)\]\(((?:https?|tg|mailto):[^\s)]+(?:\([^\s)]*\)[^\s)]*)*)\)")

_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")
_HR_RE = re.compile(r"^\s*(?:---+|\*\*\*+|___+)\s*$")
_UL_RE = re.compile(r"^(\s*)[-*+]\s+(.+)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")

# Valid Telegram HTML tag pattern for `auto` / `html` sanitization.
_TAG_TOKEN_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9-]*)(\s[^<>]*)?(/?)>")
_HREF_ATTR_RE = re.compile(r"""href\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
_CLASS_ATTR_RE = re.compile(r"""class\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
_EMOJI_ID_ATTR_RE = re.compile(r"""emoji-id\s*=\s*(?:"(\d+)"|'([0-9]+)')""", re.IGNORECASE)

_PARSE_ERROR_HINTS = (
    "can't parse entities",
    "unsupported start tag",
    "unclosed start tag",
    "unmatched end tag",
    "unexpected end tag",
    "expected end tag",
    "can't find end of the entity",
    "can't find end tag",
)


class _Stash:
    """Placeholder stash using NUL-delimited tokens that never collide with text."""

    def __init__(self) -> None:
        self._items: list[str] = []

    def put(self, html_fragment: str) -> str:
        idx = len(self._items)
        self._items.append(html_fragment)
        return f"\x00TGPH{idx}\x00"

    def restore(self, text: str) -> str:
        if not self._items:
            return text
        pattern = re.compile(r"\x00TGPH(\d+)\x00")
        for _ in range(10):
            if "\x00TGPH" not in text:
                break
            text = pattern.sub(lambda m: self._items[int(m.group(1))], text)
        return text


def _is_safe_url(url: str) -> bool:
    u = url.strip()
    return bool(u) and any(u.lower().startswith(scheme) for scheme in _SAFE_URL_SCHEMES)


def _escape_attr_url(url: str) -> str:
    """Escape a URL for safe inclusion inside href="..."."""
    raw = html.unescape(url.strip())
    return (
        raw.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _normalize_telegram_tag(closing: str, name: str, attrs: str) -> tuple[str, str] | None:
    """Validate and normalize a single HTML tag against Telegram's subset.

    Returns (normalized_tag_name, serialized_tag) or None if unsupported/unsafe.
    """
    tag = name.lower()
    if tag == "spoiler":
        tag = "tg-spoiler"

    if tag not in _ALL_ALLOWED_TAGS:
        return None

    if closing:
        return tag, f"</{tag}>"

    attrs = attrs or ""
    if tag in _SIMPLE_TAGS:
        if tag == "code":
            cm = _CLASS_ATTR_RE.search(attrs)
            if cm:
                cls = (cm.group(1) or cm.group(2) or "").strip()
                if re.fullmatch(r"language-[A-Za-z0-9_+#.-]+", cls):
                    return tag, f'<code class="{cls}">'
        return tag, f"<{tag}>"

    if tag == "blockquote":
        if re.search(r"\bexpandable\b", attrs, re.IGNORECASE):
            return tag, "<blockquote expandable>"
        return tag, "<blockquote>"

    if tag == "a":
        hm = _HREF_ATTR_RE.search(attrs)
        if not hm:
            return None
        href = (hm.group(1) if hm.group(1) is not None else hm.group(2)) or ""
        if not _is_safe_url(href):
            return None
        return tag, f'<a href="{_escape_attr_url(href)}">'

    if tag == "span":
        cm = _CLASS_ATTR_RE.search(attrs)
        if not cm:
            return None
        cls = (cm.group(1) or cm.group(2) or "").strip()
        if cls != "tg-spoiler":
            return None
        return tag, '<span class="tg-spoiler">'

    if tag == "tg-emoji":
        em = _EMOJI_ID_ATTR_RE.search(attrs)
        if not em:
            return None
        eid = em.group(1) or em.group(2)
        return tag, f'<tg-emoji emoji-id="{eid}">'

    return None


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _render_gfm_table(header_line: str, body_lines: list[str]) -> str:
    rows = [_split_table_row(header_line)] + [_split_table_row(r) for r in body_lines]
    ncols = max(len(r) for r in rows)
    padded = [r + [""] * (ncols - len(r)) for r in rows]
    widths = [max(len(r[c]) for r in padded) for c in range(ncols)]
    formatted: list[str] = []
    for idx, row in enumerate(padded):
        formatted.append(" | ".join(row[c].ljust(widths[c]) for c in range(ncols)).rstrip())
        if idx == 0:
            formatted.append("-+-".join("-" * widths[c] for c in range(ncols)))
    escaped = html.escape("\n".join(formatted), quote=False)
    return f"<pre>{escaped}</pre>"


def _format_inline_line(line: str, stash: _Stash) -> str:
    """Apply inline Markdown emphasis to a SINGLE line (no cross-line pairing bugs)."""
    # 1. Bold + italic: ***text***
    line = re.sub(
        r"(?<!\*)\*\*\*(?!\s)(.+?)(?<!\s)\*\*\*(?!\*)",
        lambda m: f"{stash.put('<b><i>')}{m.group(1)}{stash.put('</i></b>')}",
        line,
    )
    # 2. Bold: **text**
    line = re.sub(
        r"(?<!\*)\*\*(?!\s)(.+?)(?<!\s)\*\*(?!\*)",
        lambda m: f"{stash.put('<b>')}{m.group(1)}{stash.put('</b>')}",
        line,
    )
    # 3. Bold: __text__ (word-boundary guarded so snake__case stays intact)
    line = re.sub(
        r"(?<!\w)__(?!\s)(.+?)(?<!\s)__(?!\w)",
        lambda m: f"{stash.put('<b>')}{m.group(1)}{stash.put('</b>')}",
        line,
    )
    # 4. Strikethrough: ~~text~~
    line = re.sub(
        r"(?<!~)~~(?!\s)(.+?)(?<!\s)~~(?!~)",
        lambda m: f"{stash.put('<s>')}{m.group(1)}{stash.put('</s>')}",
        line,
    )
    # 5. Spoiler: ||text||
    line = re.sub(
        r"\|\|(?!\s)(.+?)(?<!\s)\|\|",
        lambda m: f"{stash.put('<tg-spoiler>')}{m.group(1)}{stash.put('</tg-spoiler>')}",
        line,
    )
    # 6. Italic: *text* (never matches across spaces at edges or double stars)
    line = re.sub(
        r"(?<!\*)\*(?!\s|\*)([^\*\n]+?)(?<!\s|\*)\*(?!\*)",
        lambda m: f"{stash.put('<i>')}{m.group(1)}{stash.put('</i>')}",
        line,
    )
    # 7. Italic: _text_ (word-boundary guarded so snake_case_var & URLs stay intact)
    line = re.sub(
        r"(?<!\w)_(?!\s|_)([^_\n]+?)(?<!\s|_)_(?!\w)",
        lambda m: f"{stash.put('<i>')}{m.group(1)}{stash.put('</i>')}",
        line,
    )
    return line


def _convert_block_html_shortcuts(text: str) -> str:
    """Convert common non-Telegram block HTML tags into Telegram-friendly equivalents."""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(
        r"<h[1-6][^<>]*>(.*?)</h[1-6]>",
        lambda m: f"<b>{m.group(1).strip()}</b>\n",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(
        r"<li[^<>]*>(.*?)</li>",
        lambda m: f"\u2022 {m.group(1).strip()}\n",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"</?(?:ul|ol|p|div)[^<>]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n")


def _sanitize_html_mode(text: str) -> str:
    """Sanitize explicit HTML input into strict Telegram Bot API HTML."""
    text = _convert_block_html_shortcuts(text)
    out: list[str] = []
    pos = 0
    for m in _TAG_TOKEN_RE.finditer(text):
        chunk = text[pos:m.start()]
        if chunk:
            chunk = _BARE_AMP_RE.sub("&amp;", chunk)
            chunk = chunk.replace("<", "&lt;").replace(">", "&gt;")
            out.append(chunk)
        norm = _normalize_telegram_tag(m.group(1), m.group(2), m.group(3) or "")
        if norm is not None:
            out.append(norm[1])
        pos = m.end()
    tail = text[pos:]
    if tail:
        tail = _BARE_AMP_RE.sub("&amp;", tail)
        tail = tail.replace("<", "&lt;").replace(">", "&gt;")
        out.append(tail)
    return balance_telegram_html("".join(out))


def balance_telegram_html(html_text: str) -> str:
    """Ensure every Telegram HTML tag is strictly nested and properly closed.

    Drops stray/mismatched closing tags, auto-closes unclosed tags at the end,
    and avoids disallowed nested tags inside <pre>/<code>.
    """
    out: list[str] = []
    stack: list[str] = []
    pos = 0

    for m in _TAG_TOKEN_RE.finditer(html_text):
        out.append(html_text[pos:m.start()])
        closing, name, attrs = m.group(1), m.group(2), m.group(3) or ""
        norm = _normalize_telegram_tag(closing, name, attrs)
        if norm is None:
            out.append(html.escape(m.group(0), quote=False))
            pos = m.end()
            continue

        tag, rendered = norm
        if not closing:
            # Inside <code> (not <pre>), Telegram disallows nested formatting tags.
            if "code" in stack:
                pos = m.end()
                continue
            if "pre" in stack and tag != "code":
                pos = m.end()
                continue
            stack.append(tag)
            out.append(rendered)
        else:
            if tag not in stack:
                # Stray closing tag — drop it so Telegram doesn't return 400.
                pos = m.end()
                continue
            # Close any inner tags in LIFO order up to matching tag.
            while stack:
                top = stack.pop()
                out.append(f"</{top}>")
                if top == tag:
                    break
        pos = m.end()

    out.append(html_text[pos:])
    while stack:
        out.append(f"</{stack.pop()}>")
    return "".join(out)


def render_telegram_html(text: str, fmt: FormatMode = "auto") -> str:
    """Render Markdown (or Telegram HTML in `auto`/`html` mode) into valid Telegram HTML."""
    if not text:
        return ""
    cleaned = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    if not cleaned.strip():
        return ""

    if fmt == "html":
        return _sanitize_html_mode(cleaned)

    stash = _Stash()

    # 1. Fenced code blocks first so nothing inside them is ever touched.
    def _fence_sub(m: re.Match) -> str:
        lang = (m.group(1) or "").strip()
        body = m.group(2)
        if body.endswith("\n"):
            body = body[:-1]
        escaped = html.escape(body, quote=False)
        if lang:
            return stash.put(f'<pre><code class="language-{lang}">{escaped}</code></pre>')
        return stash.put(f"<pre>{escaped}</pre>")

    work = _FENCE_RE.sub(_fence_sub, cleaned)

    # 2. Inline code spans.
    def _inline_code_sub(m: re.Match) -> str:
        code_body = m.group(2) if m.group(2) is not None else m.group(3)
        return stash.put(f"<code>{html.escape(code_body, quote=False)}</code>")

    work = _INLINE_CODE_RE.sub(_inline_code_sub, work)

    # 3. In `auto` mode, preserve valid Telegram HTML tags & gracefully convert
    #    common unsupported HTML tags (<h2>, <ul>, <li>, <br>, <spoiler>).
    if fmt == "auto":
        # Convert common non-Telegram block tags only when genuine closing tags exist.
        if re.search(r"</(?:h[1-6]|ul|ol|li|p|div)>|<br\s*/?>", work, re.IGNORECASE):
            work = _convert_block_html_shortcuts(work)

        def _stash_valid_tag(m: re.Match) -> str:
            norm = _normalize_telegram_tag(m.group(1), m.group(2), m.group(3) or "")
            if norm is None:
                return m.group(0)
            return stash.put(norm[1])

        work = _TAG_TOKEN_RE.sub(_stash_valid_tag, work)

    # 4. Markdown autolinks <https://...> before block/escape passes.
    def _autolink_sub(m: re.Match) -> str:
        url = m.group(1)
        if not _is_safe_url(url):
            return m.group(0)
        return stash.put(f'<a href="{_escape_attr_url(url)}">{html.escape(url, quote=False)}</a>')

    work = _AUTOLINK_RE.sub(_autolink_sub, work)

    # 5. Block-level Markdown pass: tables, blockquotes, headings, rules, lists.
    raw_lines = work.split("\n")
    out_lines: list[str] = []
    i = 0
    n = len(raw_lines)
    while i < n:
        line = raw_lines[i]

        # GFM table: header line with '|', followed by separator line.
        if "|" in line and i + 1 < n and _TABLE_SEP_RE.match(raw_lines[i + 1]):
            body_rows: list[str] = []
            j = i + 2
            while j < n and "|" in raw_lines[j] and raw_lines[j].strip():
                body_rows.append(raw_lines[j])
                j += 1
            out_lines.append(stash.put(_render_gfm_table(line, body_rows)))
            i = j
            continue

        # Blockquote: consecutive lines starting with '>' (optional space).
        if re.match(r"^\s*>", line):
            quote_lines: list[str] = []
            while i < n and re.match(r"^\s*>", raw_lines[i]):
                q = re.sub(r"^\s*>\s?", "", raw_lines[i])
                quote_lines.append(q)
                i += 1
            inner = "\n".join(quote_lines)
            out_lines.append(f"{stash.put('<blockquote>')}{inner}{stash.put('</blockquote>')}")
            continue

        # Horizontal rule
        if _HR_RE.match(line):
            out_lines.append("\u2500" * 10)
            i += 1
            continue

        # Heading: # Title -> <b>Title</b>
        hm = _HEADING_RE.match(line)
        if hm:
            out_lines.append(f"{stash.put('<b>')}{hm.group(1)}{stash.put('</b>')}")
            i += 1
            continue

        # Unordered list item: - item / * item / + item -> • item
        um = _UL_RE.match(line)
        if um:
            indent = um.group(1)
            out_lines.append(f"{indent}\u2022 {um.group(2)}")
            i += 1
            continue

        out_lines.append(line)
        i += 1

    work = "\n".join(out_lines)

    # 6. Markdown links [label](url): stash the opening/closing <a> tags so
    #    inline formatting & entity escaping still apply cleanly to `label`.
    def _md_link_sub(m: re.Match) -> str:
        label, url = m.group(1), m.group(2)
        if not _is_safe_url(url):
            return m.group(0)
        return f'{stash.put(f"""<a href="{_escape_attr_url(url)}">""")}{label}{stash.put("</a>")}'

    work = _MD_LINK_RE.sub(_md_link_sub, work)

    # 7. Escape raw HTML chars (& < >). In `auto` mode avoid double-escaping
    #    already-valid entities like &amp; from HTML callers.
    if fmt == "auto":
        work = _BARE_AMP_RE.sub("&amp;", work)
    else:
        work = work.replace("&", "&amp;")
    work = work.replace("<", "&lt;").replace(">", "&gt;")

    # 8. Inline Markdown emphasis, line by line.
    work = "\n".join(_format_inline_line(ln, stash) for ln in work.split("\n"))

    # 9. Restore placeholders and strictly balance every tag.
    restored = stash.restore(work)
    return balance_telegram_html(restored)


def visible_len(html_text: str) -> int:
    """Character count as Telegram sees it (tags stripped, entities unescaped)."""
    if not html_text:
        return 0
    plain = _TAG_TOKEN_RE.sub("", html_text)
    return len(html.unescape(plain))


def telegram_html_to_plain(html_text: str) -> str:
    """Convert Telegram HTML to clean plain text for last-resort fallback."""
    if not html_text:
        return ""
    stripped = _TAG_TOKEN_RE.sub("", html_text)
    return html.unescape(stripped)


def truncate_telegram_html(html_text: str, max_visible: int, suffix: str = "") -> str:
    """Truncate Telegram HTML to at most `max_visible` visible characters
    without ever splitting a tag or HTML entity, closing all open tags in LIFO order.
    """
    if max_visible <= 0:
        return ""
    if visible_len(html_text) <= max_visible:
        return balance_telegram_html(html_text)

    budget = max(0, max_visible - len(suffix))
    token_re = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9-]*)(\s[^<>]*)?(/?)>|&(?:amp|lt|gt|quot|#\d+|#x[0-9a-fA-F]+);|.", re.DOTALL)

    out: list[str] = []
    stack: list[str] = []
    seen = 0

    for m in token_re.finditer(html_text):
        tok = m.group(0)
        if tok.startswith("<") and m.group(2):
            closing, name, attrs = m.group(1), m.group(2), m.group(3) or ""
            norm = _normalize_telegram_tag(closing, name, attrs)
            if norm is None:
                continue
            tag, rendered = norm
            if not closing:
                if seen >= budget:
                    break
                stack.append(tag)
                out.append(rendered)
            else:
                if tag in stack:
                    while stack:
                        top = stack.pop()
                        out.append(f"</{top}>")
                        if top == tag:
                            break
            continue

        if seen >= budget:
            break
        out.append(tok)
        seen += 1

    # Strip trailing whitespace inside the truncated content cleanly before suffix.
    result = "".join(out).rstrip()
    if suffix:
        result += html.escape(suffix, quote=False)
    while stack:
        result += f"</{stack.pop()}>"
    return balance_telegram_html(result)


def force_telegram_html_safe(html_text: str) -> str:
    """Aggressive Step-A fallback sanitizer for Telegram HTTP 400 parse errors.

    Re-parses strictly through the allowlist, strips any questionable attributes,
    escapes every stray `<`, `>`, `&`, and re-balances all open/close tags.
    """
    if not html_text:
        return ""
    out: list[str] = []
    pos = 0
    for m in _TAG_TOKEN_RE.finditer(html_text):
        chunk = html_text[pos:m.start()]
        if chunk:
            chunk = _BARE_AMP_RE.sub("&amp;", chunk)
            chunk = chunk.replace("<", "&lt;").replace(">", "&gt;")
            out.append(chunk)
        norm = _normalize_telegram_tag(m.group(1), m.group(2), m.group(3) or "")
        if norm is not None:
            out.append(norm[1])
        pos = m.end()
    tail = html_text[pos:]
    if tail:
        tail = _BARE_AMP_RE.sub("&amp;", tail)
        tail = tail.replace("<", "&lt;").replace(">", "&gt;")
        out.append(tail)
    return balance_telegram_html("".join(out))


def is_telegram_parse_error(status_code: int, description: str) -> bool:
    """True when Telegram rejected a send due to HTML entity/tag parsing."""
    desc = (description or "").lower()
    if any(hint in desc for hint in _PARSE_ERROR_HINTS):
        return True
    return status_code == 400 and "parse" in desc and "entit" in desc


def telegram_html_for_panel_preview(html_text: str) -> str:
    """Adapt Telegram HTML for the browser iframe inside `ui.Html`.

    Telegram treats literal `\\n` as a line break, whereas HTML collapses
    newlines outside `<pre>` into spaces. Convert newlines outside `<pre>`
    to `<br>` so the panel card mirrors Telegram's layout.
    """
    if not html_text:
        return "<i>(empty)</i>"
    parts = re.split(r"(<pre>.*?</pre>)", html_text, flags=re.DOTALL)
    rendered: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            rendered.append(part)
        else:
            rendered.append(part.replace("\n", "<br>"))
    return "".join(rendered)
