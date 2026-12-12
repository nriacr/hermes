import os
import secrets
from pathlib import Path

APP_VERSION = "4.49.6"
PROCESS_BOOT_ID = secrets.token_hex(6)

# Persistent add-on data. File names are a public interface: 2.x releases read
# the same files, so a rollback never loses history or notification state.
# HERMES_DATA_DIR is only for running Hermes outside Home Assistant.
DATA_DIR = Path(os.getenv("HERMES_DATA_DIR", "/data"))
OPTIONS_PATH = DATA_DIR / "options.json"
STATE_PATH = DATA_DIR / "state.json"
SUMMARY_PATH = DATA_DIR / "latest_price_summary.json"
CYCLE_HISTORY_PATH = DATA_DIR / "cycle_history.json"
# History and measurements since 3.2 (see history.py); the JSON files above
# keep their data for a rollback.
DATABASE_PATH = DATA_DIR / "hermes.db"
AMAZON_ACCESS_PATH = DATA_DIR / "amazon_access.json"
AMAZON_COOKIES_PATH = DATA_DIR / "amazon_cookies.json"
TELEGRAM_SESSION_PATH = DATA_DIR / "telegram_keyword_alert"
TELEGRAM_LOGIN_STATE_PATH = DATA_DIR / "login_state.json"
TELEGRAM_SEEN_MESSAGES_PATH = DATA_DIR / "seen_messages.json"
TELEGRAM_STATUS_PATH = DATA_DIR / "status.json"
TELEGRAM_ERROR_EVENTS_PATH = DATA_DIR / "error_events.json"
DIAGNOSTIC_LOG_PATH = DATA_DIR / "hermes.log.jsonl"
TELEGRAM_QUICK_ADD_PATH = DATA_DIR / "telegram_quick_add.json"

INGRESS_PORT = 8099
PUBLIC_PORT = 8100
PUSHOVER_URL = "https://api.pushover.net/1/messages.json"

SITE_AMAZON = "amazon"
SITE_HEPSIBURADA = "hepsiburada"
SITE_TRENDYOL = "trendyol"
SITE_NETWORK = "network"
SITE_BEYMENCLUB = "beymenclub"
SITE_ZARA = "zara"
SITE_HM = "hm"
SITE_TOGG = "togg"
SITE_IKEA = "ikea"
SITE_MEDIAMARKT = "mediamarkt"
MEDIAMARKT_HOSTS = {"mediamarkt.com.tr", "www.mediamarkt.com.tr"}
SITE_LABELS = {
    SITE_AMAZON: "Amazon",
    SITE_HEPSIBURADA: "Hepsiburada",
    SITE_TRENDYOL: "Trendyol",
    SITE_NETWORK: "Network",
    SITE_BEYMENCLUB: "Beymen Club",
    SITE_ZARA: "Zara",
    SITE_HM: "H&M",
    SITE_TOGG: "Togg",
    SITE_IKEA: "IKEA",
    SITE_MEDIAMARKT: "MediaMarkt",
}
# Allowed domain suffixes checked per site (exact match or subdomain).
SITE_HOST_DOMAINS = (
    (("hepsiburada.com",), SITE_HEPSIBURADA),
    (("trendyol.com",), SITE_TRENDYOL),
    (("network.com.tr",), SITE_NETWORK),
    (("beymenclub.com",), SITE_BEYMENCLUB),
    (("zara.com",), SITE_ZARA),
    (("hm.com",), SITE_HM),
    (("togg.com.tr",), SITE_TOGG),
    (("ikea.com.tr",), SITE_IKEA),
    (("mediamarkt.com.tr",), SITE_MEDIAMARKT),
    (("amazon.com.tr", "amazon.com", "amazon.de", "amazon.co.uk"), SITE_AMAZON),
)
# Zara and H&M cards without a group are shown under this group.

AMAZON_BASE_URL = "https://www.amazon.com.tr"
NOTIFY_REPEAT_SECONDS = 24 * 60 * 60
RETRY_STATUS_CODES = {429, 500, 502, 503, 504}
RETRY_DELAYS_SECONDS = [10, 30, 75]
DEFAULT_REQUEST_TIMEOUT_SECONDS = 20
DEFAULT_REQUEST_DELAY_MIN_SECONDS = 3
DEFAULT_REQUEST_DELAY_MAX_SECONDS = 8
DEFAULT_INTERVAL_SECONDS = 60
SEARCH_RESULT_LIMIT = 60
SEARCH_ERROR_NOTIFICATION_HOUR = 11
TELEGRAM_STATUS_HEARTBEAT_SECONDS = 60 * 60
# All card surfaces and providers use this one interval scale. Compatibility
# keeps pre-3.12 unknown/missing choices at their previous six-hour interval.
PRIORITY_INTERVAL_SECONDS = {"10s": 10, "15s": 15, "20s": 20, "30s": 30, "45s": 45,
                             "1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800,
                             "60m": 3600, "3h": 10800, "6h": 21600, "12h": 43200}
# Every known choice, shortest first (scheduling order).
PRIORITIES = tuple(PRIORITY_INTERVAL_SECONDS)
# The choices an ordinary card offers; a site may offer its own list (Togg: seconds to 5 minutes).
CARD_PRIORITIES = ("1m", "3m", "5m", "15m", "30m", "60m", "3h", "6h", "12h")
TOGG_PRIORITIES = ("10s", "15s", "20s", "30s", "45s", "1m", "5m")
DEFAULT_PRIORITY = "1m"
COMPATIBILITY_PRIORITY = "6h"
PRIORITY_LABELS = {"10s": "10 sn", "15s": "15 sn", "20s": "20 sn", "30s": "30 sn", "45s": "45 sn", "1m": "1 dk", "3m": "3 dk", "5m": "5 dk", "15m": "15 dk", "30m": "30 dk",
                   "60m": "60 dk", "3h": "3 saat", "6h": "6 saat", "12h": "12 saat"}
PRIORITY_DESCRIPTIONS = {key: f"{label} arayla taranır" for key, label in PRIORITY_LABELS.items()}
# Minimum time between two request starts to one site, on top of the random
# request delay (Network only; since 3.8.3 Amazon has none: its client waits the configured
# random delay before every request instead).
SITE_MIN_REQUEST_GAP_SECONDS = {
    SITE_NETWORK: 1.0,
}


def normalize_priority(value) -> str:
    """Migrate the removed every-cycle choice; preserve older six-hour choices."""
    text = str(value or "").strip().casefold()
    if text == "cycle":
        return DEFAULT_PRIORITY
    return text if text in PRIORITIES else COMPATIBILITY_PRIORITY


def site_priorities(site) -> tuple:
    return TOGG_PRIORITIES if site == SITE_TOGG else CARD_PRIORITIES


def site_priority(value, site) -> str:
    """A stored choice the card's site does not offer becomes the nearest choice it does."""
    choices = site_priorities(site)
    priority = normalize_priority(value)
    if priority in choices:
        return priority
    seconds = PRIORITY_INTERVAL_SECONDS[priority]
    return min(choices, key=lambda choice: abs(PRIORITY_INTERVAL_SECONDS[choice] - seconds))

# -- Amazon access control (3.3.0) ---------------------------------------------
# Measured 2026-10-03 (Pi logs, 1,147 requests): three unbroken runs at ~10.8
# requests/min ran 32-36 minutes (347-395 requests) before the first block.
# After a block the whole site pauses; each failed single probe climbs one step.
# 3.6.0: the 2026-10-04 Pi log (3,130 requests, 60 blocks) showed that a block marks the
# visitor, not the page: 43 of the 60 requests right after a block were blocked too. The
# first block pauses all of Amazon. Since 41 clean hours at 6 requests/min showed that the
# blocks came from Hermes' mixed-up browser identity (fixed in 3.6.0) and not from volume,
# 3.7.0 keeps the pause short and lets the speed governor below do the careful part.
PROTECTION_PAUSE_LADDER_SECONDS = (5 * 60, 10 * 60, 20 * 60, 30 * 60)
# Speed governor (3.7.0, dynamic AIMD in 4.49.5): a block wave scales every
# category's reading interval gently (x1.5, at most x4); each clean
# AMAZON_SLOWDOWN_RECOVER_SECONDS steps it back until normal speed returns.
AMAZON_SLOWDOWN_STEP = 1.5
AMAZON_SLOWDOWN_MAX = 4.0
AMAZON_SLOWDOWN_RECOVER_SECONDS = 15 * 60
# For ten minutes after every start the minimum gap between requests doubles.
AMAZON_START_SLOW_SECONDS = 10 * 60
AMAZON_START_SLOW_FACTOR = 2.0
# Rolling request window (35 minutes): starts at 200, adapts dynamically (AIMD)
# between 90 and 260, and brakes proactively as the window fills up.
AMAZON_WINDOW_SECONDS = 35 * 60
AMAZON_WINDOW_START_LIMIT = 200
AMAZON_WINDOW_MIN_LIMIT = 90
AMAZON_WINDOW_MAX_LIMIT = 260
AMAZON_IP_SWITCH_HOLD_SECONDS = 30
AMAZON_IP_SWITCH_COOLDOWN_SECONDS = 60
AMAZON_IP_FAMILY_COOLDOWN_SECONDS = 30 * 60
AMAZON_WINDOW_RAISE_EVERY_SECONDS = 60 * 60
AMAZON_WINDOW_RAISE_FACTOR = 1.05
AMAZON_WINDOW_RAISE_MIN_USE = 0.75
AMAZON_WINDOW_THRESHOLD_FACTOR = 0.85
AMAZON_WINDOW_ADAPT_DECAY = 0.90
AMAZON_WINDOW_LOW_VOL_DECAY = 0.95
AMAZON_BRAKE_START_RATIO = 0.80
AMAZON_BRAKE_HIGH_RATIO = 0.92
AMAZON_BRAKE_MID_FACTOR = 1.4
AMAZON_BRAKE_MAX_FACTOR = 2.2
AMAZON_FAST_PRIORITY_MAX_SECONDS = 180
AMAZON_SLOW_WINDOW_SHARE = 0.95
AMAZON_FAST_INTERVAL_BRAKE_WEIGHT = 0.5
AMAZON_SLOW_INTERVAL_BRAKE_WEIGHT = 1.0
# 3.3.1: a block lowers the limit only once (never below 200) and the limit may rise again
# after every clean hour. The first 3.3.0 night showed that blocks do not follow the request
# count (one came at 0.2 requests/min), so a limit that fell with every block only starved
# the site (300 -> 119).
# 3.5.0: the Depo lane (main pages with their used listings) reads on its own thread, apart
# from the variant sweep, and shares the window and the pause with it. It may use the whole
# window limit; the sweep lane may use all of it except the part of the Depo lane's 28 % share
# that the Depo lane has not used yet.
AMAZON_MAIN_LANE_SHARE = 0.28
# 3.5.2: the share is not held back idle. The sweep leaves the Depo lane only what it still
# needs: as much as it used in the last 35 minutes, at least this many requests, at most the share.
AMAZON_MAIN_LANE_FLOOR = 12
# How many gaps between two reads of the same watch the measurement line looks at (a red watch: the round time).
AMAZON_MAIN_GAPS_KEPT = 200
# After a block the client itself sends nothing for this long, so a read already under way
# in the other lane stops at its next request instead of collecting more blocks.
AMAZON_BLOCK_HOLD_SECONDS = PROTECTION_PAUSE_LADDER_SECONDS[0]
# 3.9.0: a product watch is read as a whole (its configured page with the used listing, where Amazon Depo
# offers show up, and every variant): a one-minute card at most once per search round, the others every
# PRIORITY_INTERVAL_SECONDS. A variant page that a watch excludes by title is read once
# for its neighbours and then taken from memory for 30 minutes.
AMAZON_EXCLUDED_PAGE_REFRESH_SECONDS = 6 * 3600
AMAZON_STATS_LOG_SECONDS = 10 * 60
AMAZON_COOKIE_MAX_AGE_SECONDS = 7 * 24 * 60 * 60

DEFAULT_HEADERS = {
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate",  # no brotli decoder in the add-on
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

CHROME_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
CHROME_CLIENT_HINTS = {
    "sec-ch-ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Linux"',
}
USER_AGENTS = [
    CHROME_USER_AGENT,
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]
