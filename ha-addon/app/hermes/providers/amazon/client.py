"""Amazon transport: one canonical request, terminal protection, no second transport.

The client lives for the whole process so anonymous cookies and connections
survive between cycles. Page caches are passed in per cycle; a later cycle
always reads prices from the server again.

It presents itself as one consistent browser (3.6.0): curl_cffi's own Chrome
profile sets the TLS handshake and every header in Chrome's order; Hermes only
says which language and platform it has. After a block it sends nothing for a
while, and the first request after that starts a new anonymous visitor.
"""

import os
import random
import threading
import time
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit


from ...constants import AMAZON_COOKIE_MAX_AGE_SECONDS
from ...errors import BotProtectionHermesError, HermesError, error_status
from ...logging_utils import log
from ...traffic import CountedSession, count_curl
from ...storage import load_json, save_json
from ...utils import canonical_amazon_product_url, extract_asin_from_url, normalize_offer_text
from ..http import CURL_TIMINGS, cleaned_html, curl_requests, decode_response_text
from .access import MAIN_LANE, AmazonAccess

try:
    from curl_cffi import CurlOpt
except ImportError:
    CurlOpt = None

PROTECTION_MESSAGE = "Amazon bot koruması nedeniyle doğrulama (captcha) sayfası döndü."
HOLD_MESSAGE = "Amazon engelden sonra molada; istek gönderilmedi."
HOMEPAGE_URL = "https://www.amazon.com.tr/"
# The Chrome release curl_cffi imitates (TLS, HTTP/2 and header order). The user agent and the
# client hints below must name the same release; Linux matches the Pi's own network stack.
IMPERSONATE = "chrome146"
CHROME_MAJOR = "146"
STABLE_PRODUCT_PARAMS = {"smid", "psc", "th"}
SEARCH_PAGE_MARKERS = (
    'data-component-type="s-search-result"',
    "data-component-type='s-search-result'",
    "s-search-result",
    'id="search"',
    "id='search'",
    'data-cy="title-recipe"',
    "data-cy='title-recipe'",
    "puis-card-container",
    "/dp/",
    "/gp/product/",
)
# A cycle's response cache, keyed by (expect_search, request URL).
PageCache = Dict[Tuple[bool, str], str]


def amazon_headers() -> Dict[str, str]:
    """Only what differs from curl_cffi's Chrome profile; it keeps each header in its Chrome position.

    A page opened from a bookmark: no Referer, `Sec-Fetch-Site: none` (the profile's default),
    and no forced reload (`Cache-Control`/`Pragma`), as a normal visit sends.
    """
    return {
        "sec-ch-ua": f'"Chromium";v="{CHROME_MAJOR}", "Not-A.Brand";v="24", "Google Chrome";v="{CHROME_MAJOR}"',
        "sec-ch-ua-platform": '"Linux"',
        "User-Agent": (f"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                       f"Chrome/{CHROME_MAJOR}.0.0.0 Safari/537.36"),
        "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    }


def _ip_resolve_kwargs(ip_family: str) -> Dict[str, object]:
    if CurlOpt is None or ip_family not in {"ipv4", "ipv6"}:
        return {}
    return {"curl_options": {CurlOpt.IPRESOLVE: 1 if ip_family == "ipv4" else 2}}


def is_product_url(url: str) -> bool:
    parsed = urlsplit(url)
    return "amazon." in parsed.netloc.lower() and any(part in parsed.path for part in ("/dp/", "/gp/product/"))


def request_url(url: str) -> str:
    """Canonical product address with only variant-selecting parameters kept."""
    if not is_product_url(url):
        return url
    kept_params = [(key, value) for key, value in parse_qsl(urlsplit(url).query, keep_blank_values=True)
                   if key in STABLE_PRODUCT_PARAMS]
    clean_url = canonical_amazon_product_url(url)
    return f"{clean_url}?{urlencode(kept_params)}" if kept_params else clean_url


class _ChallengeParser(HTMLParser):
    """Visible text and validation forms, ignoring scripts and templates."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignored_depth = 0
        self.in_title = False
        self.title = []
        self.text = []
        self.reason = ""

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "noscript"}:
            self.ignored_depth += 1
        if self.ignored_depth:
            return
        attrs = dict(attrs)
        if tag == "form" and "validatecaptcha" in str(attrs.get("action", "")).lower():
            self.reason = "captcha_formu"
        if tag == "input" and str(attrs.get("id", "")).lower() == "captchacharacters":
            self.reason = "captcha_alani"
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template", "noscript"}:
            self.ignored_depth = max(0, self.ignored_depth - 1)
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if not self.ignored_depth:
            self.text.append(data)
            if self.in_title:
                self.title.append(data)


def protection_reason(html: str) -> str:
    """Why a page is a real challenge; a raw `captcha` word in a script is not one."""
    if not any(marker in html.lower() for marker in ("captcha", "robot", "automated access", "characters")):
        return ""
    parser = _ChallengeParser()
    parser.feed(html)
    if parser.reason:
        return parser.reason
    if "robot check" in normalize_offer_text(" ".join(parser.title)):
        return "robot_check_basligi"
    visible = normalize_offer_text(" ".join(parser.text))
    for marker in ("enter the characters you see below", "type the characters you see",
                   "robot olmadiginizi", "for automated access to amazon"):
        if marker in visible:
            return "gorunen_dogrulama_metni"
    return ""


def is_protection_page(html: str) -> bool:
    return bool(protection_reason(html))


def is_protection_error(exc: BaseException) -> bool:
    """A challenge page or HTTP 429/503: terminal for this read, back off the watch."""
    if isinstance(exc, BotProtectionHermesError) or error_status(exc) in {429, 503}:
        return True
    message = normalize_offer_text(str(exc))
    return any(marker in message for marker in ("captcha", "robot", "bot korumasi", "koruma sayfasi"))


def block_cause(exc: BaseException) -> str:
    """What the block looked like, for the wave line: the challenge's marker or the HTTP status."""
    status_code = error_status(exc) or getattr(exc, "http_status", None)
    reason = getattr(exc, "challenge_reason", "") or ""
    return "/".join(part for part in (reason, f"http_{status_code}" if status_code else "") if part) or "bot_korumasi"


def block_reason(exc: BaseException) -> str:
    status_code = error_status(exc)
    if status_code:
        return f"http_{status_code}"
    if is_protection_error(exc):
        return "bot_korumasi"
    return type(exc).__name__


def _request_type(url: str, expect_search: bool) -> str:
    if expect_search:
        return "arama"
    return "ürün" if is_product_url(url) else "sayfa"


def _short_url(url: str) -> str:
    parsed = urlsplit(str(url or ""))
    return f"{parsed.netloc}{parsed.path}"[:120]


def checked_html(response, expect_search: bool) -> str:
    """Raise for a challenge page, a failed status or a page of the wrong kind."""
    # A failed status wins: an HTTP 503 page is classified as 503 even when it
    # also contains a challenge form.
    response.raise_for_status()
    html = decode_response_text(response)
    reason = protection_reason(html)
    if reason:
        raise BotProtectionHermesError(PROTECTION_MESSAGE, challenge_reason=reason, http_status=response.status_code)
    lowered = html.lower()
    if "amazon" not in lowered or (expect_search and not any(marker in lowered for marker in SEARCH_PAGE_MARKERS)):
        raise HermesError("Amazon beklenen arama/ürün sayfası yerine boş veya farklı bir sayfa döndürdü.")
    return cleaned_html(response)


def _seed_session(session) -> None:
    session.cookies.set("i18n-prefs", "TRY", domain=".amazon.com.tr")
    session.cookies.set("lc-acbtr", "tr_TR", domain=".amazon.com.tr")


COOKIE_SAVE_EVERY_SECONDS = 60


def _cookie_jar(session):
    cookies = session.cookies
    return getattr(cookies, "jar", cookies)


def load_cookies(session, path: Optional[Path], blocked_at: Optional[float] = None) -> int:
    """Put the saved anonymous cookies back, so a restart does not look like a new visitor.

    Cookies saved before the last block belong to the visitor Amazon marked; they are left behind.
    """
    if path is None:
        return 0
    stored = load_json(path, None)
    if isinstance(stored, dict):
        raw_items = stored.get("cookies")
        try:
            saved_at = float(stored["saved_at"])
        except (KeyError, TypeError, ValueError):
            try:
                saved_at = path.stat().st_mtime
            except OSError:
                return 0
    elif isinstance(stored, list):
        raw_items = stored
        try:
            saved_at = path.stat().st_mtime
        except OSError:
            return 0
    else:
        return 0
    if time.time() - saved_at > AMAZON_COOKIE_MAX_AGE_SECONDS:
        return 0
    if blocked_at is not None and saved_at <= blocked_at:
        return 0
    restored = 0
    for item in raw_items if isinstance(raw_items, list) else []:
        try:
            if not str(item["domain"]).endswith("amazon.com.tr"):
                continue
            expires = item.get("expires")
            if expires is not None and float(expires) <= time.time():
                continue
            session.cookies.set(str(item["name"]), str(item["value"]), domain=str(item["domain"]),
                                path=str(item.get("path") or "/"))
            restored += 1
        except (KeyError, TypeError, ValueError):
            continue
    return restored


def save_cookies(session, path: Optional[Path]) -> None:
    if path is None or session is None:
        return
    items = [{"name": cookie.name, "value": cookie.value, "domain": cookie.domain, "path": cookie.path,
              "expires": cookie.expires}
             for cookie in _cookie_jar(session) if str(cookie.domain).endswith("amazon.com.tr")]
    try:
        save_json(path, {"saved_at": time.time(), "cookies": items})
        if path.exists():
            os.chmod(path, 0o600)
    except OSError as exc:
        log(f"Amazon çerezleri kaydedilemedi: {exc}")


class AmazonClient:
    """Process-lived anonymous transports; page/offer caches stay cycle-local."""

    def __init__(self, access: Optional[AmazonAccess] = None, cookies_path: Optional[Path] = None,
                 delay_range: Tuple[float, float] = (0.0, 0.0), sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        # Reads with curl (Chrome TLS); a failed read is raised, never retried through another transport.
        self.requests_session = CountedSession()
        _seed_session(self.requests_session)
        self.curl_session = None
        self._session_ip_family: str = "auto"
        # When the current anonymous visitor (curl session) began; a later block retires it.
        self.identity_started_at = 0.0
        # Request budget (window, slow start) and the cookie jar that survives restarts.
        self.access = access or AmazonAccess()
        # Two lane threads read through this client: the Depo lane ("main") and the variant sweep ("").
        # Requests go one at a time and the two lanes take turns when both wait (3.8.3).
        self._local = threading.local()
        self._turn_lock = threading.Condition()
        self._turn_busy = False
        self._turn_waiting = {MAIN_LANE: 0, "": 0}
        self._last_turn_lane: Optional[str] = None
        self.cookies_path = cookies_path
        self._cookies_saved_at = 0.0
        # Every network request (product, variant, listing, search detail) is
        # preceded by a random wait between the configured minimum and maximum (decimals, no fixed
        # minimum gap on top; 3.8.3); cached pages never wait. Start and block slow-downs stretch it.
        self.delay_range = (float(delay_range[0]), float(delay_range[1]))
        self.sleep = sleep
        self.clock = clock
        # When the last network request ended: the random wait is the time between two requests, so what
        # the page processing in between already took (3.9.1: ~3.5 s on the Pi) counts towards it.
        self._last_request_end: Optional[float] = None
        # Only absent/unreadable offers, with discovery metadata, never successful prices.
        self.unavailable_product_pages: dict = {}
        # Variant pages a watch excludes by title: their neighbours (edges) are kept for a while
        # so the page itself is not requested every sweep. Process-wide, bounded.
        self.excluded_pages: dict = {}
        self._cache_lock = threading.RLock()

    @property
    def lane(self) -> str:
        return getattr(self._local, "lane", "")

    @lane.setter
    def lane(self, value: str) -> None:
        self._local.lane = value

    @property
    def priority_seconds(self) -> Optional[int]:
        return getattr(self._local, "priority_seconds", None)

    @priority_seconds.setter
    def priority_seconds(self, value: Optional[int]) -> None:
        self._local.priority_seconds = value

    def close(self) -> None:
        with self._turn_lock:
            try:
                if self.curl_session is not None:
                    blocked_at = self.access.last_block_at
                    if blocked_at is None or blocked_at < self.identity_started_at:
                        save_cookies(self.curl_session, self.cookies_path)
                    self.curl_session.close()
                    self.curl_session = None
            finally:
                self.requests_session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()

    def fetch(self, url: str, timeout: int, expect_search: bool = False, cache: Optional[PageCache] = None,
              on_request: Optional[Callable[[str, str, str, int], None]] = None, check_access=lambda: None) -> str:
        """Return the cleaned HTML of one Amazon page.

        A challenge or HTTP 429/503 is terminal, and for a while after it nothing
        is sent at all. Never multiply requests through URL/transport variants
        after the server rejects a read. Any other failure is raised as it is.
        `on_request` receives every network request: (method, kind, outcome, ms).
        """
        cache = {} if cache is None else cache
        candidate = request_url(url)
        key = (expect_search, candidate)
        if key in cache:
            return cache[key]
        method = "curl" if curl_requests is not None else "requests"
        html = self._timed(method, candidate, expect_search,
                           lambda: self._http_read(candidate, timeout, expect_search), on_request, check_access)
        cache[key] = html
        return html

    def _timed(self, method: str, url: str, expect_search: bool, read, on_request=None, check_access=lambda: None):
        lane = self.lane
        priority_seconds = self.priority_seconds
        # The window is waited for before the request lock, so a full lane never holds the other one back.
        self.access.wait_for_window(lane, priority_seconds=priority_seconds)
        with self._turn(lane):
            return self._timed_locked(method, url, expect_search, read, on_request, lane, check_access, priority_seconds)

    @contextmanager
    def _turn(self, lane: str):
        """One request at a time. When both lanes wait they take turns, so a busy Depo lane (red watches read
        every round) never starves the variant sweep, and the sweep never holds the Depo lane back for long."""
        lane = MAIN_LANE if lane == MAIN_LANE else ""
        other = "" if lane == MAIN_LANE else MAIN_LANE
        with self._turn_lock:
            self._turn_waiting[lane] += 1
            try:
                while self._turn_busy or (self._turn_waiting[other] and self._last_turn_lane == lane):
                    self._turn_lock.wait()
            finally:
                self._turn_waiting[lane] -= 1
            self._turn_busy = True
        try:
            yield
        finally:
            with self._turn_lock:
                self._turn_busy = False
                self._last_turn_lane = lane
                self._turn_lock.notify_all()

    def _timed_locked(self, method: str, url: str, expect_search: bool, read, on_request, lane: str, check_access,
                      priority_seconds: Optional[int] = None):
        # A random wait between two requests; right after a start, after a block, and as the window fills it stretches.
        low, high = self.delay_range
        delay = random.uniform(low, high) * self.access.gap_multiplier(priority_seconds)
        since_last = None if self._last_request_end is None else self.clock() - self._last_request_end
        remaining = delay if since_last is None else max(0.0, delay - since_last)
        if remaining > 0:
            log(f"Amazon isteği öncesi {remaining:.2f} saniye bekleniyor (aralık {delay:.2f} sn).")
            self.sleep(remaining)
        # Checked last, right before sending: a block may have come while this request waited its turn.
        check_access()
        held = self.access.hold_remaining()
        if held > 0:
            log(f"Amazon engelden sonra molada ({held / 60:.0f} dk kaldı); istek gönderilmedi: {_short_url(url)}")
            raise BotProtectionHermesError(HOLD_MESSAGE, challenge_reason="mola", hold_seconds=held)
        self.access.request_started(lane)
        self.access.count("istek_depo" if lane == MAIN_LANE else "istek_tarama")
        started_at = time.monotonic()
        outcome = "ok"
        blocked = False
        cause = ""
        caught_exc = None
        self._local.last_ip_family = ""
        try:
            return read()
        except Exception as exc:  # noqa: BLE001
            caught_exc = exc
            outcome = block_reason(exc)
            blocked = is_protection_error(exc)
            if blocked:
                cause = block_cause(exc)
                log(f"Amazon engeli: sebep={outcome} | tür={cause} | yöntem={method} | adres={_short_url(url)}")
            raise
        finally:
            self._last_request_end = self.clock()
            observed_family = (
                getattr(self._local, "last_ip_family", "")
                or str((getattr(caught_exc, "hermes_transport", None) or {}).get("ip_family") or "").lower()
            )
            switched_clean = self.access.request_finished(
                blocked, extract_asin_from_url(url) or url, cause,
                ip_family=observed_family, succeeded=(outcome == "ok"),
            )
            if blocked and switched_clean and caught_exc is not None:
                caught_exc.ip_family_switched = True
            if blocked and self.curl_session is not None:
                try:
                    self.curl_session.close()
                finally:
                    self.curl_session = None
            if outcome == "ok":
                self._save_cookies_soon()
            elapsed_ms = round((time.monotonic() - started_at) * 1000)
            kind = _request_type(url, expect_search)
            log(f"Amazon isteği: yöntem={method} | tip={kind} | şerit={'depo' if lane == MAIN_LANE else 'tarama'} | "
                f"sonuç={outcome} | süre={elapsed_ms} ms | adres={_short_url(url)}")
            if on_request is not None:
                on_request(method, kind, outcome, elapsed_ms)

    def _http_read(self, url: str, timeout: int, expect_search: bool) -> str:
        if curl_requests is not None:
            blocked_at = self.access.last_block_at
            if self.curl_session is not None and (
                (blocked_at is not None and blocked_at >= self.identity_started_at)
                or self._session_ip_family != self.access.ip_family
            ):
                # The visitor Amazon marked is retired once the hold is over, or when the IP family switches.
                self.curl_session.close()
                self.curl_session = None
                if blocked_at is not None and blocked_at >= self.identity_started_at:
                    log("Amazon moladan sonra yeni bir anonim ziyaretçi olarak devam ediyor (eski çerezler bırakıldı).")
            if self.curl_session is None:
                self.curl_session = curl_requests.Session(**_ip_resolve_kwargs(self.access.ip_family))
                self._session_ip_family = self.access.ip_family
                self.curl_session.curl_infos = list(CURL_TIMINGS)
                self.identity_started_at = self.access.wall()
                _seed_session(self.curl_session)
                restored = load_cookies(self.curl_session, self.cookies_path, blocked_at)
                if restored:
                    log(f"Amazon çerezleri geri yüklendi: adet={restored}")
                elif self.cookies_path is not None:
                    self._warm_homepage(timeout)
            try:
                response = count_curl(self.curl_session.get(
                    url, headers=amazon_headers(), timeout=timeout, allow_redirects=True,
                    impersonate=IMPERSONATE,
                ), "amazon")
                addr = getattr(response, "primary_ip", "")
                self._local.last_ip_family = ("ipv6" if ":" in addr else "ipv4") if (isinstance(addr, str) and addr) else ""
            except Exception as exc:
                self._handle_curl_exception(exc)
                raise
        else:
            response = self.requests_session.get(url, headers=amazon_headers(), timeout=timeout, allow_redirects=True)
        try:
            return checked_html(response, expect_search)
        except Exception as exc:
            self._attach_transport(exc, response)
            raise

    def _handle_curl_exception(self, exc: Exception) -> None:
        self._attach_transport(exc, getattr(exc, "response", None))
        if (
            not isinstance(exc, (TypeError, AttributeError, ValueError, KeyError))
            and not is_protection_error(exc)
            and error_status(exc) is None
            and self.access.ip_family in {"ipv4", "ipv6"}
        ):
            self.access.note_transport_fallback(self.access.ip_family)
            if self.curl_session is not None:
                try:
                    self.curl_session.close()
                finally:
                    self.curl_session = None

    def _warm_homepage(self, timeout: int) -> None:
        try:
            response = count_curl(self.curl_session.get(
                HOMEPAGE_URL, headers=amazon_headers(), timeout=timeout, allow_redirects=True,
                impersonate=IMPERSONATE,
            ), "amazon")
            addr = getattr(response, "primary_ip", "")
            self._local.last_ip_family = ("ipv6" if ":" in addr else "ipv4") if (isinstance(addr, str) and addr) else ""
        except Exception as exc:
            self._handle_curl_exception(exc)
            raise
        try:
            checked_html(response, expect_search=False)
        except Exception as exc:
            self._attach_transport(exc, response)
            raise
        cookie_count = sum(1 for cookie in _cookie_jar(self.curl_session)
                           if str(getattr(cookie, "domain", "")).endswith("amazon.com.tr"))
        log(f"Amazon ana sayfa ısınması tamamlandı: çerez={cookie_count}")
        if self.delay_range[1] > 0:
            self.sleep(random.uniform(1.5, 3.0))

    @staticmethod
    def _attach_transport(exc, response):
        infos = getattr(response, "infos", None) or {}
        timings = {label: round(infos[info] * 1000, 2) for info, label in CURL_TIMINGS.items() if infos.get(info)}
        address = getattr(response, "primary_ip", "")
        if isinstance(address, str) and address:
            timings["ip_family"] = "IPv6" if ":" in address else "IPv4"
        if timings:
            exc.hermes_transport = timings

    def _save_cookies_soon(self) -> None:
        now = time.monotonic()
        if self.curl_session is not None and now - self._cookies_saved_at >= COOKIE_SAVE_EVERY_SECONDS:
            self._cookies_saved_at = now
            save_cookies(self.curl_session, self.cookies_path)
