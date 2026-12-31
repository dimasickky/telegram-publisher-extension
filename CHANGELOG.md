# Changelog

All notable changes to Telegram Publisher are documented here.

## v0.12.0 — 2026-12-31 — GUI Channel/Group Picker, Active Default Channel & Zero-Typing Linking

### Added
- **Native Telegram Picker Buttons in Sidebar (`panels.py`, `handlers_connect.py`)** — added `create_add_bot_links()` and sidebar **Add to Channel** (`?startchannel&admin=post_messages+edit_messages+delete_messages`) / **Add to Group** (`?startgroup&admin=delete_messages+pin_messages`) buttons so users pick chats directly in Telegram without typing `@username` or `chat_id`.
- **Inline Manual Link Form (`panels.py`)** — added collapsible **Link by @** (`Link Existing Chat`) form backed by `ui.Form(action="link_channel")` for already-added chats, eliminating manual chat commands.
- **Active Default Channel Selection (`storage.py`, `handlers_connect.py`, `panels.py`, `skeleton.py`)** — added `set_default_telegram_channel` tool (`telegram-publisher-extension.channel_selected` event), `is_default` flag on `TelegramChannel`, click-to-select active channel in sidebar `ui.List`, auto-defaulting on first linked chat, and `default_channel_id` / `default_channel_title` in `channels_overview` skeleton.
- **Test Coverage (`tests/test_panels_and_needs_human.py`)** — added unit tests covering Telegram picker deep-links, inline manual-link form, default-channel switching, skeleton snapshot fields, and `channel_id` auto-resolution.

### Changed
- **Optional `channel_id` Across Tools (`models.py`, `handlers_publish.py`, `handlers_generate.py`, `handlers_read.py`, `handlers_analyze.py`)** — made `channel_id` optional in `PostToChannelParams`, `GenerateDraftParams`, `GetRecentPostsParams`, and `AnalyzePostsParams`, resolving automatically to the active default (or sole linked) channel/group.
- **Account Link Metadata (`handlers_connect.py`, `storage.py`)** — persisted `telegram_username` during `/start` bind and emitted `telegram-publisher-extension.connect_telegram` so the sidebar header refreshes immediately.
- **Manifest (`app.py`, `imperal.json`)** — bumped version to `v0.12.0` and rebuilt `imperal.json`.

## v0.11.0 — 2026-12-31 — Canonical Markdown -> Telegram HTML & WYSIWYG Draft Parity

### Added
- **Canonical Formatting Pipeline (`telegram_format.py`)** — pure-stdlib Markdown -> Telegram Bot API HTML converter (`render_telegram_html` with `format="auto"|"markdown"|"html"`), strict entity escaping (`&`, `<`, `>`), GFM tables, lists, blockquotes, links, fenced/inline code, tag balancing (`balance_telegram_html`), visible character counting (`visible_len`), tag-safe truncation (`truncate_telegram_html`), and panel preview newline adaptation (`telegram_html_for_panel_preview`).
- **Two-Step HTTP 400 Fallback (`telegram_client.py`)** — added `tg_send_html` with automatic recovery on Telegram entity parse errors (Step A: `force_telegram_html_safe` allowlist re-sanitization + tag balancing; Step B: clean plain-text fallback without `parse_mode` so drafts and posts never disappear silently).
- **Test Coverage (`tests/test_telegram_format.py`, `tests/test_post_to_channel.py`, `tests/test_post_to_channels.py`, `tests/test_generate_draft.py`)** — 78 unit tests covering Markdown/HTML parity across panel preview, DM draft, and live publish, crosspost previews/DMs, visible length limits, tag-safe truncation, `<tg-spoiler>` normalization, and two-step 400 fallback.

### Changed
- **WYSIWYG Publishing & Crossposting (`handlers_publish.py`, `models.py`)** — added `format: Literal["auto", "markdown", "html"] = "auto"` to `PostToChannelParams` and `PostToChannelsParams`; unified rendering across panel `ui.Html` preview, DM drafts (`parse_mode="HTML"` with `tg_ok` logging + fallback), and confirmed channel publishing; checked Telegram's 1024/4096 caps against `visible_len(rendered_html)` instead of raw markup length; added WYSIWYG preview UI and draft DM delivery for `post_to_channels(confirm=False)`.
- **AI Draft Generator (`handlers_generate.py`)** — replaced invalid `<spoiler>` with `<tg-spoiler>` in `_ALLOWED_TAGS`, updated prompt for Markdown + Telegram HTML support, normalized legacy `<spoiler>` tags, and replaced raw `text[:char_limit]` slicing with tag-safe `truncate_telegram_html`.
- **Manifest (`app.py`, `imperal.json`)** — bumped version to `v0.11.0` and rebuilt `imperal.json`.

## v0.10.0 — 2026-12-30 — Imperal SDK v6.20.0 File Bus Hardening

### Changed
- **File Bus Upload Decoding (`handlers_media.py`)** — migrated `upload_post_photo` decoding to `imperal_sdk.files.read_file_param(..., max_bytes=10 MB)` with fail-closed `FileRefError` handling.
- **Dependencies & Manifest (`app.py`, `requirements.txt`, `imperal.json`)** — bumped to `v0.10.0`, pinned `imperal-sdk>=6.20.0`, and rebuilt `imperal.json`.

## v0.9.0 — 2026-12-07 — SDK 6.18.1 `needs_human` Auth Contract & Sidebar Redesign

### Added
- **SDK 6.18.1 `needs_human` Contract** (`handlers_connect.py`, `handlers_publish.py`, `handlers_media.py`) — structured `needs_human` (`kind="means"`) guidance on `TG_NOT_LINKED`, `TG_BOT_NOT_ADMIN`, `TG_NOT_CHANNEL_ADMIN`, and `TG_BOT_CANNOT_POST` errors.
- **Test Coverage** (`tests/test_panels_and_needs_human.py`) — unit tests covering structured `needs_human` metadata and disconnected/connected sidebar rendering.

### Changed
- **Sidebar Redesign (`panels.py`)** — upgraded sidebar using 100% deployer-safe DUI components: 3-step onboarding card when disconnected, sticky account header with `ui.Avatar`, `Connected` badge & refresh button, channel readiness `ui.Stats`, read-only permission `ui.Alert`, searchable channel cards with `@username` quick links, and structured Next Post Media staging card.
- **Dependencies & Manifest** — bumped version to `0.9.0`, pinned `imperal-sdk>=6.18.1`, and rebuilt `imperal.json`.

## v0.8.3 — 2026-12-07 — Version Sync, Sidebar Stats & SDK 6.18.1 Compliance

### Changed

- **Version sync (`app.py` / `imperal.json`)** — resolved version drift between `app.py` (`0.8.1`) and `imperal.json` (`0.8.2`), releasing unified `0.8.3` including the sidebar Stats summary dashboard.
- **SDK 6.18.1 compliance** — rebuilt `imperal.json` against `imperal-sdk` 6.18.1 (0 errors, 0 warnings, 0 DUI prop issues) and relaxed `requirements.txt` pin (`imperal-sdk>=6.13.0`).
- **Verification** — re-verified full 55-test suite against `imperal-sdk` 6.18.1.

## v0.8.2 — 2026-11-10 — SDK 6.5.3 & Manifest category

### Changed

- **imperal-sdk 5.9.12 → 6.5.3** — bumped SDK requirement in `requirements.txt` and `imperal.json`.
- **Manifest category** — declared `"category": "communication"` for platform catalog indexing.

## v0.8.1 — 2026-09-07 — Batch Crossposting & Tests

### Added

- **Batch Crossposting (`post_to_channels`)** — publish the same post to multiple linked Telegram channels simultaneously with two-step preview/confirm flow (`confirm=False` draft preview, `confirm=True` dispatch with bounded concurrency).
- **Automated Test Suite** — added `tests/test_post_to_channels.py` covering multi-channel preview, publication dispatch, and unlinked/permission validation.

## v0.8.0 — 2026-09-07 — SDK 5.15.1, SWR caching

### Added

- **Stale-While-Revalidate Caching** — added `stale_while_revalidate=True, cache_ttl=60` to sidebar panel for instant UI rendering.

### Changed

- **imperal-sdk 5.13.1 → 5.15.1** — bumped SDK requirement and regenerated manifest.

## v0.7.4 — 2026-08-31 — SDK 5.13.1, public re-scoping API

### Changed

- **imperal-sdk 5.9.22 → 5.13.1** — new gateway namespaces
  (`ctx.conversations/users/apps/rbac`), unified callable catalog,
  tray/menu contributions, `tests/`-fixture deploy scan fix.
- `storage._store_for` now uses `ctx.store.for_user(uid)` — the public
  API that replaced the rebuild-from-private-attributes workaround.

## [0.7.3] - 2026-08-16

### Changed

- **Bumped `imperal-sdk` 5.9.12 → 5.9.22.** Diffed both wheels directly before
  touching the pin — every change on the way is additive and defaulted, and
  this module touches none of the changed surfaces. Zero behavior change.

### Notes

- **Known technical debt, not addressed in this release.** `storage.py` still
  reads `ctx.store._gateway_url` / `._auth_token` directly to build a scoped
  client for the webhook partition — a private-attribute workaround the
  SDK's own 5.9.x changelog names this extension in, as one of three carrying
  it. 5.9.22 ships the intended replacement, `StoreClient.for_user(user_id)`,
  but migrating is being tracked separately so it can be tested in isolation
  rather than bundled into a version bump.

## [0.7.2] - 2026-07-27

### Fixed

- **`/start` could silently do nothing once enough link codes were parked.**
  `find_and_consume_link_code` scanned the first 200 rows for a matching code.
  That collection lives in the shared `__webhook__` partition — it holds the
  pending codes of *every* user at once — so past 200 rows a valid code stopped
  being found and linking failed with nothing to show for it. Now a
  `where={"code": ...}` lookup. The TTL check that lived inside the old loop is
  preserved, and there is a test pinning it so the fix cannot quietly drop it.
- **Channel and digest lookups were scans with a hidden ceiling.** Finding a
  channel by `chat_id` read the first 100 rows and compared in Python; a channel
  past that point became invisible. Now `where=`-filtered.
- Bare `limit=100` / `limit=200` at call sites replaced by named ceilings
  (`_OWN_PARTITION_LIMIT`, `_SHARED_SWEEP_LIMIT`) so a cap can no longer read
  like "everything".

### Notes

- **`chat_id` is matched as a string on purpose.** It arrives from the LLM as
  text but is stored as a number, which is exactly why the old code compared
  `str(...) == str(...)`. A naive `where={"chat_id": chat_id}` would be an exact
  match and would stop finding channels — so the lookup normalises the type
  first. This is the trap that made the telegram fix different from the others.
- **`claim_pending_channels` deliberately keeps its full sweep.** It doubles as
  the only expiry cleanup this shared collection has, so narrowing it to one
  user would look tidier while letting other users' stale rows accumulate
  forever. A test now pins that behaviour against a future "cleanup".
- **Why this is not cursor paging.** `Page` carries `cursor`/`has_more` and
  `StoreProtocol` advertises `cursor=`, but the real client
  (`imperal_sdk/store/client.py`, SDK 5.9.12) accepts only `limit` — page 2
  cannot be requested. So: `where=` for point lookups, named ceilings for real
  lists.
- 7 new tests. 52 total.

## [0.7.1] - 2026-07-27

### Fixed

- **The channel style digest never actually reached the assistant.** The
  ambient snapshot nested `recurring_words` and `recent_posts` *inside* each
  channel entry, and the platform's classifier projection skips nested
  dict/list values inside a list item — so those two fields were not truncated,
  they were dropped entirely before the model saw them. Everything the digest
  exists for ("write a post in my channel's usual tone") was invisible while
  looking perfectly fine in the panel and in tests. Previews are now a
  top-level list and the word list a joined string, both of which render.
- **Post previews broke the snapshot envelope.** Posts are multi-line by
  nature, the envelope is one line per section, and the raw `\n\n` between a
  headline and its body split values across lines. Previews are collapsed to a
  single line before being capped.
- **Long field names pushed real data out of the render.** Each item is cut at
  ~110 characters and a *key name* spends that budget exactly like a value:
  with `posts_analysed` / `typical_post_chars` / `whole_history_scanned` the
  labels plus the numeric chat id consumed almost the whole allowance and the
  style hint was truncated away. Renamed to `posts` / `avg_chars` /
  `full_scan` / `words`, and ordered so the variable-length string comes last.

### Changed

- Skeleton `ttl` 300s → 60s, matching the platform's own mail section. Sample
  size 10 → 6 previews: six arrive intact inside the ~700-char list budget
  where ten were cut off mid-list. A shorter hint that survives beats a longer
  one that does not.

### Added

- `test_skeleton_shape_survives_classifier_budgets` — asserts the three
  projection rules (scalars only inside items, the 6-field window, the item
  cap) instead of trusting them. Violating them is a silent failure, not a
  loud one, which is how the bug above survived a green suite.

## [0.7.0] - 2026-07-26

### Fixed

- **Every read of a channel silently stopped after 20 posts.** `t.me/s/` serves
  one page at a time, and the scraper fetched exactly one page and sliced it —
  so `limit` was a lie above 20, and tone-matching a draft sampled "the most
  recent 20" no matter what was asked for. The page is paginated (`?before=<id>`,
  the oldest id on the page being the cursor), which the code never used.
  Reading now walks backwards page by page until it has what was asked for or
  the channel runs out.

  Parsing had to become id-aware for that, since the cursor is a message id.
  Ids are treated as navigation and text as payload: if Telegram ever renames
  the `data-post` attribute, pages whose text still parses keep returning text
  instead of reporting an empty channel.

### Added

- **`analyze_channel_posts` — a real batch pass over a channel's history.**
  Pages back through the whole archive (up to `max_posts`, default 200),
  computes length statistics and recurring vocabulary, and caches the result.

  Depth picks the execution mode. A shallow scan answers inside the turn. A
  deep one is spawned via `ctx.background_task(long_running=True)` — 1800s
  instead of the 180s a normal call gets — because a timeout mid-walk would
  throw away every fetch already made. Where no kernel spawn hook exists (dev
  mode, tests) it degrades to running inline rather than failing.

- **The skeleton now carries the channel's own posts.** `channels_overview`
  reports, per channel, how many posts were analysed, the typical post length,
  recurring words and the last few post previews — so "write like my channel"
  has a style signal in ambient context, before any tool is chosen.

  It reads the cached digest and never scrapes. That split is the point: the
  skeleton is refreshed on a timer for every user whether or not anyone is
  discussing Telegram, so a network fetch in that path would be a slow-loop
  hazard, and a failing fetch would degrade ambient context rather than one
  explicit call. Batch work writes the cache; ambient context reads it.

- Disconnecting a channel now drops its cached digest too — otherwise the
  skeleton would keep advertising the style of a channel no longer linked.

## [0.6.1] - 2026-07-26

### Fixed

- **An attached photo was invisible to the assistant, so it refused to use it.**
  0.6.0 shipped the upload and the automatic pickup, but nothing ever *told*
  the assistant a photo was waiting. Asked to "use the photo I attached", the
  only honest conclusion available to it was that it had to read the file
  first — which no extension can do, since nothing in the SDK's `Context`
  carries attachments. So it declined a request that was in fact ready to run:
  the bytes were already on Telegram's side and `post_to_channel` attaches
  them by `file_id` without ever seeing them.

  The state is now visible where decisions get made, as a flag rather than as
  file content:
  - `channels_overview` (skeleton) reports `photo_attached`, the file name, and
    the 1024-character caption limit that comes with it — ambient context, so
    it is known before a tool is even chosen, and drafting targets the right
    length from the start.
  - `get_telegram_connection_status` reports the same, and says the photo will
    be sent automatically.
  - `post_to_channel`'s own description now states plainly that the image does
    not need to be seen, cannot be, and that a post must never be stalled over
    it.
  - `upload_post_photo`'s confirmation spells out the next step: just write the
    post, leave `photo_url` empty.

## [0.6.0] - 2026-07-26

### Added

- **Posting a photo no longer requires hosting it somewhere public first.**
  `post_to_channel` could only take `photo_url`, so illustrating a post meant
  finding a public URL for an image the user already had in front of them.
  There is now an upload widget in the sidebar: drop an image in, and the next
  post goes out with it. The `photo_url` route is untouched and still wins when
  both are present — something named explicitly must never be overridden by a
  photo staged earlier.

  Mechanically, the upload does not store bytes in Imperal. It POSTs them to
  the author's own DM with the bot (multipart, the only form the Bot API
  accepts for a file with no public URL) and keeps the `file_id` Telegram
  returns — a durable handle that `sendPhoto` accepts in the same field as a
  URL. Two things fall out of that: the author sees the actual image in the
  same client that will publish it, and nothing token-bearing is ever stored.
  The obvious alternative — `getFile` — hands back a URL with the bot token
  embedded in the path, and that token is an app-scope secret shared by every
  user of this extension, so it must never reach a browser.

  The staging slot holds exactly one photo per user: "the photo I just
  attached" is a staging area, not a media library, so a second upload replaces
  the first rather than leaving orphans nobody clears. It is freed
  automatically once a post that used it is confirmed sent — never before, so a
  failed send leaves the photo in place for the retry, and never after a post
  that carried a URL instead.

- `clear_staged_photo` — drop a pending photo without posting it.

### Changed

- The post-length check now depends on whether the post carries an image: a
  photo post is a captioned post, and Telegram caps captions at 1024 characters
  against 4096 for plain text. Previously a caption-length overflow was only
  discovered by Telegram rejecting the send; it is now caught up front, with an
  error that says *why* the limit is lower.

### Note

- A file attached to a **chat message** still cannot be used — not a gap in
  this extension. Nothing in the SDK's `Context` carries message attachments,
  so no extension can read one; the panel upload widget is the only route a
  file has in.

## [0.5.0] - 2026-07-24

### Security

- **`link_channel` never checked that the caller had any claim to the channel.**
  It verified the BOT was an admin — but the bot identity is an app-scope secret
  shared by every Imperal user, so "the bot is an admin here" says nothing about
  who is asking. Knowing a public @username was therefore enough for any user to
  link someone else's channel to their own account and publish into it: the bot's
  own admin rights would carry the request out. Now the caller's linked Telegram
  account must itself appear in `getChatAdministrators` for that chat (creators
  included), checked before the bot's own rights. The webhook path never had this
  hole — it attributes a channel to `my_chat_member.from`, the person who actually
  performed the promotion.

### Fixed

- **Draft previews could silently never arrive.** The preview DM is our own
  framing wrapped around the author's text, but it was sent with
  `parse_mode: HTML` — so any markup outside Telegram's narrow subset (an
  unclosed tag, a heading, a list) made the whole `sendMessage` fail. Since the
  DM helper swallows every exception by design (a failed DM must not turn a
  successful preview into an error), the draft then vanished with no trace: the
  post published fine on confirm, but the author never saw it first. Sent as plain
  text now, which is what a draft should show anyway — markup included.
- **Drafts came out far too short.** The prompt stated only Telegram's hard cap
  ("max 4096 characters"), and a ceiling is not a goal: output landed at three
  terse paragraphs that read like placeholders in a real feed. It now states a
  target range (900–1500 chars, 600–950 for photo captions) plus the shape a post
  that length should have — hook, context, why it matters, lead-in to the link —
  while explicitly forbidding padding. The tone-matching block no longer tells the
  model to match the samples' *length*, which would have perpetuated short posts
  in a channel that already had them.
- The two-step draft→confirm flow was described as "first call previews" but
  nothing stopped a caller passing `confirm=true` immediately, publishing straight
  to a public channel with no preview. The tool and parameter descriptions now
  state that a go-ahead authorises the DRAFT, not the publication, and that every
  post in a batch must be drafted first.

## [0.4.0] - 2026-07-24

### Fixed

- **A channel could be added correctly and stay invisible forever.**
  `_handle_my_chat_member` resolved the promoting Telegram user to an
  `imperal_id` and, when there wasn't one yet, silently discarded the update.
  But promoting the bot BEFORE running `/start` is a perfectly natural order and
  nothing prevents it — and that discarded event was unrecoverable: Telegram
  never replays updates, and the Bot API exposes no method to enumerate the chats
  a bot belongs to. The result was the worst kind of failure: the user had done
  everything right (bot added, admin, can post) and the channel list stayed empty
  with no diagnostic and no way back. Such promotions are now parked in
  `tg_pending_channels` (shared `__webhook__` partition, keyed by promoting
  `telegram_user_id`) and claimed by `_handle_start` on bind, so either order
  works. The bind confirmation names the channels it picked up, and the sidebar
  refreshes via the usual `channel_connected` event.
- `can_post` was derived by reading `can_post_messages` unconditionally, but that
  admin right exists only on CHANNELS — in a group/supergroup it is absent from
  the admin record entirely, since posting there isn't an admin privilege. An
  admin bot in a supergroup was therefore stored as `can_post=false` and
  `post_to_channel` refused a chat it could genuinely publish to. All three paths
  (webhook, parked, manual) now go through `derive_can_post()`.
- `tg_error_message()` was being called with the whole response object instead of
  its `(status_code, description)` pair, which raised `TypeError: unhashable
  type: 'HTTPResponse'` instead of producing an error message — meaning any
  failed `sendMessage`/`sendPhoto` crashed the handler rather than reporting why.
  Added the resp-shaped `tg_error_from()` wrapper so the unpacking lives in one
  place, and moved both call sites onto it.
- Auto-discovery never persisted the channel's public `@username`, which
  `get_channel_recent_posts` and `generate_draft`'s tone sampling read off the
  stored record — so tone matching silently didn't work for auto-linked public
  channels. Now saved on every path.

### Added

- `link_channel` — link a channel by `@username`, numeric chat id, or a pasted
  `t.me/...` link. Fallback path only, for the one case that genuinely cannot be
  automatic: the bot was made admin when no webhook existed at all (e.g. before
  this extension was set up), so Telegram delivered nothing and, since updates
  are never replayed and there is no "list my chats" method, nothing can be
  re-requested. Verifies against Telegram rather than trusting the caller —
  `getChat` (chat visible to the bot), then `getChatAdministrators` + `getMe`
  (bot really is an admin), then `derive_can_post` (it may actually post) — with
  a distinct error code per failure (`TG_CHAT_NOT_REACHABLE`,
  `TG_BOT_NOT_ADMIN`, `TG_BOT_CANNOT_POST`).

### Notes

- No `setWebhook` call was added, deliberately. `my_chat_member` IS delivered
  under `setWebhook`'s default `allowed_updates` — the default is "all types
  except `chat_member`, `message_reaction`, `message_reaction_count`"; it is
  `chat_member` (other users' membership) that must be requested explicitly, not
  `my_chat_member` (the bot's own). Passing an explicit list would only narrow
  delivery, and calling `setWebhook` from a per-user install hook would rewrite
  the shared bot's webhook for every user on every install.

## [0.3.0] - 2026-07-24

### Added

- `generate_draft` — writes a channel post from a short brief using the SDK's
  `ctx.ai.complete()` bridge (same call shape as sql-db's `nl_to_sql` / tasks'
  `ai_breakdown_task`). If the target channel is public, it samples the
  channel's own recent posts (reusing `handlers_read`'s `t.me/s/` scraper) to
  match its existing tone instead of writing generically; private channels
  (no history available) skip sampling and just write to the brief. The
  prompt bakes in Telegram's hard constraints up front — the limited HTML
  subset and the correct character cap (4096 text / 1024 photo caption) — so
  the result is postable as-is straight into `post_to_channel`.
- `post_to_channel` preview call now also has the bot itself DM the linked
  Telegram user the same draft (best-effort, fire-and-forget — a DM failure
  never turns a successful preview into an error), so the draft is seen from
  inside the actual publishing bot's chat, not only as a card in Imperal's UI.
  Confirmation still happens back in chat (`confirm=true`), not via any
  in-Telegram button — kept deliberately simple, no `callback_query` handling.

## [0.2.0] - 2026-07-24

### Changed

- `post_to_channel` now has an explicit two-step confirm flow, same pattern as
  github-connector's destructive tools (`delete_branch`/`merge_pull_request`):
  the first call (`confirm=false`, the default) renders a draft preview in
  chat — the actual HTML-formatted text, the photo if any, and which channel
  it targets — and does **not** contact Telegram at all. Only a second call
  with `confirm=true` (same arguments) actually publishes. `PostResult` gained
  a `needs_confirmation` field to reflect which state a given response is.
- Rationale: Telegram's HTML subset is limited (b/i/u/s/a/code/pre/blockquote/
  spoiler only) — seeing the rendered draft before it goes live catches a bad
  render (wrong formatting, wrong channel) before the post is public, instead
  of after, when it would need a manual delete/edit in the channel itself.

## [0.1.0] - 2026-07-22

### Added

- Initial extension skeleton — own-storage design (no separate backend service), one shared Imperal bot for all users.
- `connect_telegram` — one-shot deep-link (`t.me/<bot>?start=<code>`) identity bind, mirroring the deep-link pattern used by the platform's own Telegram connector (researched, not reused directly — see `extensions/telegram-publisher.md` §2).
- `get_telegram_connection_status` — read-only connection check.
- `telegram_updates` webhook — single endpoint handling `/start <code>` linking, `my_chat_member` channel auto-discovery (records `can_post_messages` per channel), and a `channel_post` ingest stub for a future live archive.
- `list_telegram_channels` — SDL entity list of linked channels.
- `post_to_channel` — text or photo post to a linked channel, with a pre-flight `can_post` check (distinct from "is admin" — Telegram admin rights are granular).
- `disconnect_telegram_channel` — unlink a channel record (does not remove the bot from the chat itself).
- `get_channel_recent_posts` — best-effort recent-post read for PUBLIC channels via their `t.me/s/<username>` preview page (the Bot API itself has no history-fetch method).
- Skeleton: `channels_overview` ambient context + link/unlink alerting.

### Known limitations (v1)

- No full history for private channels — Telegram's Bot API has no equivalent method; this is a protocol limit, not a gap in this extension.
- No live-forward archive of channel posts yet — `channel_post` updates are received but not persisted (v2 idea).
- MTProto/user-client login intentionally not offered — see README "What it deliberately does NOT do".

### Status

Code complete, not yet deployed. Requires a registered Telegram bot token (Developer Portal → Secrets: `telegram_bot_token`, `telegram_webhook_secret`) before any live testing can begin.
