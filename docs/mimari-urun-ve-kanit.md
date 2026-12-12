# Hermes mimarisi · Ürün doğrulama ve kanıt

[Ana mimari](mimari.md)

## Evidence and retention

Each job records a durable ID, version, watch/site, planned/actual start, scheduling delay, result, total time,
request count/time, persistence time, provider/wait remainder, non-secret configuration fingerprint and offer
source/currency/condition/read time. Request rows link to the job. The provider/wait remainder is not claimed
as pure parsing time. Partial variant errors are retained even when other variants succeed. Known secrets are
redacted before diagnostic persistence. No authenticated raw page or full response headers are captured.

Completed jobs, request/read measurements, resolved incidents and terminal outbox rows retain 30 days;
cycle history retains 90 days; user price points/min/max are not automatically deleted. Open incidents and
pending notification intent are retained until resolved/processed. Hata Sıfırla clears the user's statistical
error view; operational incidents remain until the underlying issue is resolved.

The numerical endpoint exposes preserved migration counts, jobs/reads, outbox states, observation age per site,
and p50/p95 measured scheduling/delivery delays. Delivery delay starts at local intent persistence, not at the
unknown instant the commerce site changed its price. System load is correctly labeled as load, not actual CPU
utilization. Actual Pi CPU/memory is measured externally through Supervisor during release verification.

## Product validation and panel

Providers keep their own positive product/variant identity, seller, condition and stock rules. Product-scoped
helpers reject recommendation/related/cross-sell sections, match JSON-LD to the current product, and require
an explicit payable price. Broad minimum-of-any-script fallbacks were removed from ordinary providers.
Ambiguous prices are errors, not guessed opportunities or asserted missing stock. Site campaign rules stay
with their provider. A genuine steep price drop is not rejected merely because it is a good opportunity.

One responsive panel uses the same router, actions, data and shared styling for public/ingress/mobile.
Static CSS/JS and the HTML shell are separate files. Appearance is preserved; unused old style classes were
removed. Form bodies/timeouts are bounded. Destructive actions retain confirmation. No separate mobile UI,
extra frontend service or external font request is required.

Management authorization is centralized in `web/server.py` with a guest GET allowlist
(home, home live fragment, static assets and operational health). All other pages
and all state changes require server authorization. `web/access.py` persists only
a salted PBKDF2-SHA256 verifier (600,000 iterations) and global attempt limits;
missing, unsupported, corrupt or unwritable security state never grants access.
Five failures within a minute lock new login attempts for a minute, including after
a process restart. Four ASCII digits are required and leading zeroes are preserved.
The PIN is configured/recovered only from Supervisor-authenticated HA ingress,
not through the token URL or client-supplied forwarded-IP headers.

Random HttpOnly SameSite=Strict cookies are scoped to the actual public/ingress
path, marked Secure on HTTPS, and rotated after PIN verification. Sessions and
CSRF tokens live only in memory, are bounded to 128, and expire after 15 minutes
without management activity. Anonymous challenges expire after five minutes;
unauthenticated traffic cannot evict authenticated sessions. Every POST, including
unlock, recovery and lock, validates the session's CSRF token. Background polling
does not extend authorization. Client inactivity handling removes sensitive form
values even when offline; the server independently enforces expiry. All management
responses are no-store; cookies, PINs and token paths are not written to request logs.
`web/pin.py`, `static/pin.js` and `static/session.js` implement one shared responsive
screen: automatic submit after the fourth digit and explicit/manual locking.
