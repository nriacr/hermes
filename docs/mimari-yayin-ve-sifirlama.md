# Hermes mimarisi · Yayın kapısı ve istatistik sıfırlama

[Ana mimari](mimari.md)

## Release gate

Run `tools/check.sh` with Python 3.12. Existing provider regressions and 4.0 fault/migration/concurrency tests
must pass. Inspect the diff for unused paths, secrets and unrelated files. The existing workflow builds the container and runs the tests. Runtime startup is checked locally and on the Pi. Validate real desktop/mobile routes and client interactions.

After committing/pushing main, `tools/install_rpi.sh` verifies a full backup containing Hermes, reruns checks,
validates HA configuration, refreshes the repository, installs the exact version, and checks both `/health`
and a completed 4.0 read through `/runtime`. Record live memory/CPU, migration counts, job progress and queue
states. Rollback and backup policy: [Alfred backup recipe](https://github.com/nriacr/alfred/blob/main/tarifler/yedek-ve-kullanici-verisi.md#hermes-kurulum-ve-geri-alma).
Do not declare speed or reliability gains from one short observation window.

Home Assistant's native daily full backup owns the schedule. Updates reuse the newest full backup
(or the explicitly supplied backup) and verify that it contains Hermes; they do not create a new backup.
Only an explicit owner request creates an extra backup. A restoration returns code and data to that
backup's time, so subsequent changes are lost. Do not add a Codex backup schedule or monitoring task.
HA's native backup API labels automatic backups `partial` even when every component is selected.
`tools/backup_rpi.py` checks their contents: HA, Hermes, share, SSL and media must be included.
The native daily plan includes every app, the database and all four optional folders. The restore
tool supports the existing encrypted daily backups, keeping the configured key in memory only.

## Statistical reset

`POST /reset-statistics` clears all successful/failed/partial/interrupted reads, request
measurements, cycles, finished jobs and resolved incidents in one durable transaction
at the command barrier. `/reset-errors` remains a compatible alias for this same action.
The button confirms the complete scope; it is shared by ingress/public/mobile.
`meta.statistics_reset` records the timestamp, actual cleared counts and zero remaining
counts at commit, so a queued reset can be verified while new reads accumulate.

Prices, min/max, state/summary snapshots and JSON exports, watches, outbox/suppression,
unfinished jobs, last successful read state and open incidents remain intact. Active
incidents predating the reset stay in the dashboard; statistical problem history starts
with events updated/resolved after the reset. The last-cycle tile reads statistical
`cycles`, never the retained price summary.

`request_window` is the bounded last hour of operational request times/durations/outcomes,
seeded once from existing request measurements and committed/pruned with each request.
It is independent of erasable statistics so reset/restart preserves provider pacing.
It contains no product URL, watch identity, price or credentials.

### Saved Messages quick add

Mobile share links are resolved by Hermes on the Pi, checking each redirect
against private/local addresses. Telegram's product preview is a fallback;
resolution and product inspection run off the Telegram event loop. The shared
provider inspection supplies the color/size options, with one poll at a time,
then the interval poll and the target price. Long polls include all choices
and allow skipping a section without saving the skip label as a variant.
A failed poll stops the flow and asks the user to reshare the link; a price
cannot bypass unfinished polls. Replies to the actual price prompt and bare
prices both work. Saved Messages and poll updates serialize their pending-state
changes together. Successful option persistence is followed by the summary
confirmation and the normal Hermes restart.

### Owner-only bot quick add

An optional `telegram_bot_token` starts a second Telegram client in the existing
listener event loop with a MemorySession. The personal login still owns channel
monitoring and supplies the bot owner's immutable numeric user ID. Only private
messages/callbacks from that ID can inspect links or change watches. No public
endpoint, webhook, extra server or first-message pairing is used. The token is
masked in settings, omitted from config repr and redacted from logging; blank
settings input preserves it. Bot failures retry independently of channel reads.

`telegram/bot.py` owns bot transport and persisted conversation state in
`/data/telegram_bot_quick_add.json`. It reuses the existing provider inspection,
variant choice application and locked watch writer. Color/size buttons toggle
multiple choices and require explicit completion; pagination preserves choices.
Model/interval buttons select one value. A flow/step/message identity rejects
stale callbacks, and an asyncio lock serializes text and callback answers. State
survives reconnect/restart and expires after 24 hours. Saved Messages retains its
existing poll transport for compatibility.

Target suggestions retain the provider's exact decimal price and match all
selected dimensions. The minimum in-stock selected price is shown as the basis.
Discounts 5/10/15/25/40 percent round upward to multiples of 50 TL; duplicate and
non-lower targets are omitted. Missing prices fall back to manual entry. One
target button or a typed price completes the watch once, using the existing
Supervisor option persistence and restart; it cannot bypass unfinished choices.
