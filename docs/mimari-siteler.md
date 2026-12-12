# Hermes mimarisi · Siteler (sağlayıcılar)

[Ana mimari](mimari.md)

## 8. Sites

### Amazon (`providers/amazon/`)

- File split (4.11.3, behavior unchanged): `__init__.py` holds `AmazonProvider` (reads and
  variant families); `rhythm.py` the read schedule (`WatchRhythm`, `RhythmMixin`: due,
  busy, sweep, intervals); `pagecache.py` the per-cycle page cache and absence/exclusion
  memory (`PageCacheMixin`); `matching.py` search-result ownership by card name.
- `client.py`: one canonical request (curl with Chrome TLS, or requests). A
  challenge page or HTTP 429/503 is terminal: no retry, no other transport.
  Any other failure is raised as it is: no second transport, no browser (Chromium
  was removed from the image in 4.5.0).
  Sessions and cookies live for the whole process; pages are cached only
  within a cycle. One consistent browser (since 3.6): curl_cffi's `chrome146`
  profile sets TLS, HTTP/2 and every header in Chrome's order; Hermes only
  overrides the language, the Linux platform and the matching Chrome 146 user
  agent and client hints. No Referer (a bookmark visit, `Sec-Fetch-Site: none`)
  and no forced reload. After a block the client sends nothing for
  `AMAZON_BLOCK_HOLD_SECONDS` (the ladder's first step, 5 minutes since 3.7; a refused request raises a
  `mola` protection error without touching the network), and the first request
  after that closes the old session and starts a new anonymous visitor; cookies
  saved before the last block are not restored after a restart.
- Challenge detection looks at validation forms/inputs, a Robot Check title
  or explicit instructions; script text alone is not a challenge.
- Speed governor (since 3.7, `AmazonAccess.speed_factor`): a block wave doubles
  every category's reading interval (x2, x4 on the next wave, never more;
  `AMAZON_SLOWDOWN_MAX`), and every clean `AMAZON_SLOWDOWN_RECOVER_SECONDS`
  (10 minutes) halves it again until the normal speed is back; nothing needs
  to switch it. The provider asks it for every interval (`main_interval`,
  `sweep_interval`). The factor and its clock survive restarts in
  `amazon_access.json` (schema 3; an older file is ignored). The old hour of
  half speed after a block is gone: speed is the goal, so only the governor and
  the pause slow Amazon down.
- Protection back-off (since 3.3; every block is site-wide since 3.6): the
  2026-10-04 log showed that a block marks the visitor, not the page (43 of
  the 60 requests right after a block were blocked too), so the first block
  pauses every Amazon watch (5 → 10 → 20 → 30 minutes since 3.7,
  `PROTECTION_PAUSE_LADDER_SECONDS`); the first read after the pause is the
  single probe. A failed probe climbs one step; a successful read after the
  pause clears the guard. During the pause neither a further block (the other
  lane's read that was under way) nor a success of a read that began before it
  changes the guard. The pause survives restarts (`state.json`). A blocked
  watch keeps its last rows on the table (they carry their read time). Guards
  of older versions (one per watch) are dropped at the first cycle.
- Request budget (`access.py`, since 3.3): a rolling 35-minute window caps how
  many requests may start. The limit begins at 400 (300 before 3.7) and rises 5 % after every
  clean hour in which the window reached 80 % of it (never above 500). The first
  site-wide block records the window count as the threshold and lowers the limit
  once to 85 % of it (floor 200); later blocks only record the threshold (the
  3.3.0 night showed blocks do not follow the request count). The main-page lane
  (Depo reads) may exceed the limit by 20 %. After a site-wide block the minimum
  request gap doubles for an hour, and for ten minutes after every start. Limit,
  threshold and slow start survive restarts in `amazon_access.json`; since
  3.5.1 the window itself and the last hour's requests and blocks are rebuilt
  at start from the bounded `request_window` table of `hermes.db` (`AmazonAccess.restore`;
  the Depo lane's share starts unused) (schema 2; a
  3.3.0 file is ignored and the limit starts at 300); cookies in
  `amazon_cookies.json`. Every ten minutes (checked at every fetch
  since 3.5.1, so also during a long sweep) the log gets one `Amazon ölçüm:`
  line (window, limit, threshold, requests/min, last-hour requests and blocks,
  the day's block waves, Depo checks and verified offers, skipped excluded
  pages). Each block wave (the first block after a success) gets one
  `Amazon engel dalgası:` line with its number of the day, its cause (challenge
  marker and/or HTTP status), the page, the requests of the hour before it and
  the calm time since the previous block; the day's count survives restarts.
- One read per watch and round (since 3.9, `WatchRhythm`): a product watch is
  read as a whole, its configured page with the used listing (where Depo offers
  show) and every variant of its family. All cards use the shared
  `PRIORITY_INTERVAL_SECONDS`: 1, 5, 15, 30, 60 minutes, 3, 6 or 12 hours.
  The former `cycle` choice migrates to `1m` without changing watch identity
  or rewriting stored history. Unknown pre-3.12 choices stay at 6 hours.
  A one-minute watch is read at most once per search round; its minimum
  interval is 60 seconds, and long rounds may extend that interval. Price
  never changes the chosen interval. The work runs in two lanes (since 3.5): the Depo lane
  thread reads the single-page products (once per round), the sweep thread
  works through the variant families and search pages. Both go through one
  request turn (one request at a time; since 3.8.3 the two lanes alternate when
  both wait), one rolling window (the Depo lane may use all of it; the sweep
  all but the part of the Depo reserve not used yet, the reserve being what the
  Depo lane used in the last 35 minutes, at least 12 requests, at most 28 % of
  the limit; and the sweep steps aside while the Depo lane waits for a slot) and one pause: a block on either lane
  stops both. The Depo lane's reads use caches of their own, so they never get a
  page the sweep fetched earlier in the same cycle. Between sweeps the other variants' offers are replayed
  from memory with `OfferResult.checked_at` (the time they were really read);
  the cycle shows them but adds no price point and no alert for them. Search
  watches follow the sweep interval.
- Product families (`include_variations`, at most 60 ASINs) follow the real
  Twister edges of every fetched page. Exclusions are applied to the title and
  selected variant before any price is read; discovery continues. A page a
  watch excludes by title is read once for its neighbours; the neighbours are
  then kept for 15–45 minutes (spread per page) and the page itself is not
  requested again (`client.excluded_pages`; the watch's exclusion terms are
  part of the key). A first page lists only one dimension's edges, so the page
  cannot be skipped before it was read once. A verified Amazon Depo offer is
  yielded before the next variant is read.
- An explicitly unavailable or unpriced variant is not requested again for
  five minutes (process-wide, at most 512 entries); prices are never cached.
- By owner policy, `Normalden yüksek fiyat` in the selected product's purchase
  area is treated as unavailable before reading any price or used-offer listing.
  It creates no read error; sibling discovery continues and normal scheduled
  probes resume price monitoring after the warning disappears. Hidden/script
  text and unrelated recommendation/review sections do not trigger this rule.
- Search pages stop at "All Departments / Tüm Kategoriler içindeki sonuçlar",
  match the card name as a phrase, give overlapping models to the most specific
  card, and inspect matching product pages for verified Depo offers.
- DEPO requires second-hand evidence and the Amazon Depo seller together. New
  and Depo offers of one ASIN are separate rows. "Stokta sadece N adet kaldı"
  adds `(Stok N)`.
- `official_seller_only` keeps only `Amazon.com.tr` new offers; verified Depo
  offers are always kept.

### Others

- Hepsiburada: product, variant and search pages; payable campaign prices
  (`Sepete özel`, Premium) win; each variant keeps its own price and label;
  search cards get their variant label from the product page.
- Trendyol: current product data from `__envoy__SHARED_PROPS`; each size's
  own price and stock. Link inspection discovers same-slug product candidates
  sequentially and includes only pages with the same `productGroupId` and
  matching content ID; unrelated same-name products stay separate. Inspection
  lists color/size combinations, normal watches honor the selected colors and
  size. Missing size prices never inherit the main price; Plus pricing is used
  only for the selected size. Coupon requests are disabled (the endpoint
  refuses Hermes on the Pi with HTTP 403).
- Network, Beymen Club: `Sepette` / `2 ve üzeri` campaign prices win; requested
  sizes are case-insensitive; a missing size is a stock state.
- Zara, H&M: colors and the requested size; a missing size is a stock state.
- Togg: the configurator's public model list (one request per cycle for all Togg cards); the card `name` is the model, matched as a phrase. A model in the list is in stock, a missing one is a stock state; stock-return notice.
- IKEA: product pages only. Price from the product JSON-LD; stock from the page's own `CheckStoreStocks` service. In stock when the online store or IKEA Bayrampaşa reports `full`/`critical`; other stores are ignored, both missing is a stock state, stock-return notifies. Every page loads reCAPTCHA, so only a page without product data is a challenge.
