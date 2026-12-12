# Hermes mimarisi · Çalışma zamanı ve veri

[Ana mimari](mimari.md)

## Responsibilities

| Module | Responsibility |
|---|---|
| `app.py` | One process, panel/Telegram lifecycle, runtime health and safe startup |
| `monitor/runner.py` | Independent site deadlines, bounded round recovery, command barrier |
| `monitor/cycle.py` | One site round, streamed provider reads, measurement and HA publication |
| `monitor/results.py` | Validated price/filter/stock evaluation and incremental publication |
| `monitor/scheduling.py`, `state.py`, `summary.py`, `alerts.py` | Scheduling, suppression/history rules, derived panel, warnings |
| `providers/<site>` | Site-owned fetching, parsing, stock, variants and pricing semantics |
| `database.py`, `history.py`, `storage.py` | One locked SQLite writer, migrations/history, compatible JSON export |
| `delivery.py`, `notifier.py` | Durable single-consumer outbox, bounded retry, actual Pushover transport |
| `diagnostics.py` | Jobs, incidents, recovery, bounded retention and secret-free numerical health |
| `web/` | One router/render model for ingress, desktop and mobile; `static/` and `templates/` assets |
| `telegram/listener.py` | Telegram transport, keyword selection and Saved Messages quick add |
| `homeassistant.py`, `supervisor.py` | Existing sensors/event, persistent warnings, options and restart |

## Runtime and scheduling

Card frequency has eight shared intervals: 1, 5, 15, 30, 60 minutes, 3, 6 and
12 hours. The old `cycle` key is a read-time alias for `1m`; the existing longer
choices retain their intervals. The panel emits only current keys on save,
new model instances default to `1m`. Telegram quick-add asks for the interval
and uses `15m` only as a compatibility fallback. Existing state,
read records and watch identities are preserved. Historical `cycle` and `high`
samples still contribute to the fastest-card statistics. All panel dots use
one CSS color property palette from red to green.

The main thread coordinates a sequential queue for each active site. Completion starts that site's interval;
other sites do not wait for it. `MonitorService` enables a process-local startup scan: all active
watch URLs are due once regardless of their last check and priority interval, including product,
search and main-page-only lane watches. The intent is consumed only when the diagnostic job starts;
previous empty-result retry timestamps do not defer that one startup check.
Provider readiness, site pauses and request pacing remain authoritative. Deferred cards retain
startup intent until allowed. Finite standalone cycle callers keep ordinary scheduling unless
explicitly enabling this startup intent; `RUN_ONCE` uses the same `MonitorService` initialization.
After that single attempt the regular priority deadlines apply, also following failed/empty/stock reads.
No timestamps, price history, notification suppression, request window or guards are reset.
`runtime.startup_scan` exposes total/pending/started/completed/successful counts without card identities;
job evidence labels startup reads for verification. Existing provider priority order is retained. The finite
`run_cycle()` diagnostic uses the same round implementation; it is not a second scheduler.
Amazon's own two lanes, serialization, budgets, visitor handling, variant parsing and rhythm remain intact.
Long variant streams commit and publish each validated opportunity as it arrives.

One shared monitor RLock protects changes to state, summary and delivery suppression. A Database RLock
serializes short transactions. Never acquire the monitor lock while holding the Database lock. Pushover/network
calls run outside both. Panel resets wait for all current readers to finish, then run under the monitor lock;
a new notification generation makes old queued opportunities invalid. A reset never clears price history unless
it is specifically the min/max action.

Round exceptions affect that site's deadline only (bounded delay, up to 300 seconds). A normal stock/empty result
is distinct from operational failure. Each ordinary provider has a progress deadline; Amazon retains a three-hour
allowance for its existing budget waits. Requests carry finite transport timeouts. Python threads cannot be
forcibly terminated safely: when progress is lost, Supervisor's `/health` watchdog restarts the whole process.
Shutdown uses one 60-second budget shared by readers and cleanup beneath Supervisor’s 90-second timeout.
Readers check cancellation before new requests; completed observations remain durable. Unsent outbox jobs are
left for the next startup rather than drained during shutdown. Active writers are never closed underneath.
Separate reader processes and an autonomous code-writing AI are not part of this architecture.

Completed watch results publish their stock rows immediately, including mixed available/unavailable
variants. The site's stock list is derived from all active watch states under the monitor lock, rather
than accumulating summary-only variants. Watches not read yet retain their previous positive stock
evidence and original timestamps; other sites remain untouched. Site-round publication uses the same
state-derived list so obsolete variants cannot return at round end. Price history and suppression are
not reset, and provider fetching/parsing semantics are unchanged.

At startup the published table is reduced to rows owned by active watches (`drop_unconfigured_summary_rows`):
rows of deleted or paused watches and removed links are dropped. The configuration cannot change while
Hermes runs, because saving it restarts Hermes. Kept rows, read times, price history and suppression
are written back unchanged.

## Durable data and migration

`/data/hermes.db` is authoritative for state/summary snapshots, observations, jobs, incidents and notification intent.
All writers share one connection and WAL with `synchronous=FULL`. A validated changed price, updated offer state
and its outbox intent commit together. A failed transaction rolls back the pending marker; an uncommitted
opportunity cannot be considered notified. Suppression and outbox acknowledgement also commit together.
JSON exports use fsync plus atomic rename and keep the existing `/data` interface for compatibility and rollback.
Options/Telegram credentials and sessions stay in their existing managed files, outside SQLite diagnostics.

On the first 4.0 start, existing state keys/min/max/suppression and old SQLite price points are preserved.
The new snapshot becomes authoritative; the migration records numerical counts once. Missing legacy JSON is
allowed; malformed critical JSON without a valid SQLite snapshot is an explicit startup failure and is never
silently replaced. With a valid authoritative snapshot, a corrupt JSON export can be regenerated.
A database failure preserves files and leaves the panel process available with failing monitor health.

Old valid card IDs are reused as the initial `id` field and saved through Supervisor without a restart.
New cards get UUIDs. Settings edits carry the existing ID; product URL still forms the separate offer identity,
so changing to a different product does not merge unrelated product histories. Unsupported links are skipped
individually. Startup skips a malformed card and reports it; UI save validation is strict.

The existing ports (8099/8100), slug, token-protected public paths, HA sensors/event and options remain.
`/runtime` requires a PIN session on both surfaces and returns counts/timing only.
Authenticated HA maintenance uses `/internal/runtime`: only the Supervisor peer
172.30.32.2 with its validated ingress path can reach it, never the public listener.
Release tools use the existing HA WebSocket helper to create an ingress session;
the session stays in memory and no public link or owner PIN is used for maintenance.
`/health` remains a minimal liveness/progress gate. No raw options, messages, URLs or credentials are returned
by runtime diagnostics.

## Delivery and recovery

One durable consumer serves price, stock, Telegram and warning messages. Telegram marks a message seen only
after the corresponding intent is persisted; its message ID deduplicates reprocessing across restarts.
Price delivery requires the same current price, no read error, a matching reset generation, and an observation
at most five minutes old. Stale entries expire; a fresh read can recreate an expired intent. Stock alerts share
freshness/identity checks but can be above the price target. Telegram/warning entries expire after 24 hours.

A successful HTTP and Pushover `status=1` mean the service accepted a message. They do not prove phone display.
Transient failures receive at most six attempts with increasing delays. Definite API/4xx rejection stops;
the existing successful Pushover-test action can retry failed jobs after the user repairs the configuration.
Failures stay visible until the failed jobs are resolved. An accepted request whose response is lost can still
produce a duplicate on retry; the API has no transactional exactly-once guarantee with the local database.

Critical delivery rejection/repeated round failure is recorded once per incident episode and communicated through
Home Assistant persistent notifications, independent of Pushover. Resolved incidents are closed. The independent
HA automation in `tools/homeassistant/hermes_availability_watch.json` watches Supervisor's running sensor and
warns if Hermes is off/unavailable for two minutes; recovery clears the same notification. Thus a completely
stopped Hermes need not notify itself. It complements, rather than replaces, Supervisor's restart watchdog.
