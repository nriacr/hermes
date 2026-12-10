import os
import random
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from html import unescape
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse, urlunparse

from .constants import AMAZON_BASE_URL, DEFAULT_HEADERS, MEDIAMARKT_HOSTS, SITE_HOST_DOMAINS, SITE_LABELS, SITE_MEDIAMARKT, USER_AGENTS
from .errors import HermesError

MOJIBAKE_MARKERS = ("Ã", "Ä", "Å", "Â", "�")
ASIN_URL_PATTERN = re.compile(r"/(?:dp|gp/product)/([A-Z0-9]{10})")
HEPSIBURADA_PRODUCT_URL_PATTERN = re.compile(
    r"/(?:[^\s'\"<>]+)-(?:p|pm)-[A-Z0-9]+",
    re.IGNORECASE,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Errors read before this moment belong to the previous run (see recent watch errors).
PROCESS_STARTED_AT = datetime.now(timezone.utc)


@dataclass(frozen=True)
class SystemLoad:
    """How busy the Pi was at a failed read: CPU use (1-minute load per core) and free memory."""

    cpu_percent: Optional[int] = None
    memory_mb: Optional[int] = None

    @property
    def text(self) -> str:
        parts = []
        if self.cpu_percent is not None:
            parts.append(f"sistem yükü %{self.cpu_percent}")
        if self.memory_mb is not None:
            parts.append(f"boş bellek {self.memory_mb} MB")
        return " · ".join(parts)


def system_load() -> SystemLoad:
    """Read without raising; inside the add-on container both values describe the whole Pi."""
    try:
        cpu_percent: Optional[int] = round(os.getloadavg()[0] / (os.cpu_count() or 1) * 100)
    except (AttributeError, OSError):
        cpu_percent = None
    memory_mb = None
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    memory_mb = int(line.split()[1]) // 1024
                    break
    except (OSError, ValueError, IndexError):
        pass
    return SystemLoad(cpu_percent, memory_mb)


def local_now() -> datetime:
    return datetime.now().astimezone()


def format_local_datetime(value: datetime) -> str:
    return value.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def parse_iso_datetime(value: Any):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def parse_decimal(raw_value: str) -> Decimal:
    cleaned = str(raw_value).strip()
    cleaned = cleaned.replace("TL", "").replace("TRY", "")
    cleaned = cleaned.replace("\xa0", "").replace(" ", "")
    cleaned = re.sub(r"[^\d,.-]", "", cleaned)
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "." in cleaned:
        groups = cleaned.split(".")
        if len(groups) > 1 and all(len(group) == 3 for group in groups[1:]):
            cleaned = "".join(groups)
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise HermesError(f"Fiyat ayrıştırılamadı: {raw_value!r}") from exc


def parse_bool(raw_value: Any, default: bool = False) -> bool:
    if raw_value is None:
        return default
    if isinstance(raw_value, bool):
        return raw_value
    if isinstance(raw_value, str):
        return raw_value.strip().casefold() in {"1", "true", "yes", "on", "evet"}
    return bool(raw_value)


def repair_mojibake(value: Any) -> str:
    text = unescape(str(value or ""))
    for _ in range(3):
        if not any(marker in text for marker in MOJIBAKE_MARKERS):
            return text
        try:
            fixed = text.encode("latin-1").decode("utf-8")
        except UnicodeError:
            return text
        before = sum(text.count(m) for m in MOJIBAKE_MARKERS)
        after = sum(fixed.count(m) for m in MOJIBAKE_MARKERS)
        if after >= before:
            return text
        text = fixed
    return text


def normalize_offer_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value).casefold())
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = normalized.replace("ı", "i")
    return re.sub(r"\s+", " ", normalized).strip()


def normalize_key(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()


def normalize_item_key(*parts: str) -> str:
    return normalize_key("_".join(parts))


def format_tl(value: Decimal, with_currency: bool = False) -> str:
    amount = Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_DOWN)
    formatted = f"{amount:,}".replace(",", ".")
    return f"{formatted} TL" if with_currency else formatted


def format_signed_tl(value: Decimal, with_currency: bool = False) -> str:
    sign = "+" if value >= 0 else "-"
    return f"{sign}{format_tl(abs(value), with_currency=with_currency)}"


def format_duration(seconds: float | int | None) -> str:
    if seconds is None:
        return "-"
    total_seconds = max(0, int(round(float(seconds))))
    minutes, remaining_seconds = divmod(total_seconds, 60)
    if minutes:
        return f"{minutes} dk {remaining_seconds} sn"
    return f"{remaining_seconds} sn"


def shorten_log_text(value: str, max_length: int = 90) -> str:
    clean = re.sub(r"\s+", " ", repair_mojibake(value)).strip()
    if len(clean) <= max_length:
        return clean
    return clean[: max_length - 3].rstrip() + "..."


def log_cell(value: str, width: int, align: str = "left") -> str:
    text = shorten_log_text(value, width)
    return text.rjust(width) if align == "right" else text.ljust(width)


def make_amazon_absolute_url(raw_url: str) -> str:
    if raw_url.startswith("//"):
        return f"https:{raw_url}"
    if raw_url.startswith("http://") or raw_url.startswith("https://"):
        return raw_url
    if raw_url.startswith("/"):
        return f"{AMAZON_BASE_URL}{raw_url}"
    return f"{AMAZON_BASE_URL}/{raw_url}"


def extract_asin_from_url(url: str):
    match = ASIN_URL_PATTERN.search(url)
    return match.group(1) if match else None


def is_amazon_search_url(url: str) -> bool:
    parsed = urlparse(str(url or ""))
    host = parsed.netloc.casefold()
    if "amazon." not in host:
        return False
    if parsed.path.rstrip("/") == "/s":
        return True
    query = parse_qs(parsed.query)
    return "k" in query and not any(part in parsed.path for part in ("/dp/", "/gp/product/"))


def is_hepsiburada_product_url(url: str) -> bool:
    parsed = urlparse(str(url or ""))
    if "hepsiburada" not in parsed.netloc.casefold():
        return False
    return HEPSIBURADA_PRODUCT_URL_PATTERN.search(parsed.path) is not None


def is_hepsiburada_search_url(url: str) -> bool:
    parsed = urlparse(str(url or ""))
    if "hepsiburada" not in parsed.netloc.casefold():
        return False
    return not is_hepsiburada_product_url(url)


def is_search_url(url: str) -> bool:
    """A search page lists many products; its card name is the match phrase."""
    return is_amazon_search_url(url) or is_hepsiburada_search_url(url)


def watch_name_required_for_url(url: str) -> bool:
    return is_search_url(url)


def canonical_amazon_product_url(raw_url: str, fallback_asin: str = "") -> str:
    absolute_url = make_amazon_absolute_url(raw_url)
    asin = extract_asin_from_url(absolute_url) or fallback_asin
    if asin:
        return f"{AMAZON_BASE_URL}/dp/{asin}"
    return absolute_url.split("?", 1)[0]


def canonical_tracking_url(raw_url: str) -> str:
    """Return a stable URL key while preserving non-Amazon variant queries."""
    url = str(raw_url or "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    if "amazon." in parsed.netloc.casefold():
        return canonical_amazon_product_url(url).casefold()
    if not parsed.scheme or not parsed.netloc:
        return url
    return urlunparse(
        (
            parsed.scheme.casefold(),
            parsed.netloc.casefold(),
            parsed.path.rstrip("/"),
            parsed.params,
            parsed.query,
            "",
        )
    )


def tracking_offer_identity(raw_url: str, is_warehouse: bool = False) -> str:
    """Identify a tracked offer without merging new and Amazon Depo stock."""
    url = canonical_tracking_url(raw_url)
    if not url:
        return ""
    return f"{url}|{'warehouse' if is_warehouse else 'normal'}"


def tracking_offer_title_identity(
    title: str,
    tracking_id: str,
    seller: str,
    is_warehouse: bool = False,
) -> str:
    """Identify one displayed offer when Amazon publishes it through two searches.

    Amazon's regular search and its Warehouse search can expose the same offer
    with different product links. A configured tracking card is the boundary:
    within it, an equal seller, condition and display title represent one offer.
    The stock suffix is transient page metadata, not a different product.
    """
    card_id = str(tracking_id or "").strip()
    if not card_id:
        return ""
    normalized_title = normalize_offer_text(re.sub(r"\s*\(stok\s+\d+\)\s*$", "", str(title or ""), flags=re.IGNORECASE))
    normalized_seller = normalize_offer_text(seller)
    if not normalized_title or not normalized_seller:
        return ""
    condition = "warehouse" if is_warehouse else "normal"
    return f"{card_id}|{normalized_seller}|{condition}|{normalized_title}"


def detect_site_from_url(url: str) -> str:
    raw = str(url or "").strip()
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").casefold()
    try:
        port = parsed.port
    except ValueError:
        port = -1
    if scheme not in {"http", "https"} or parsed.username or parsed.password or port not in {None, 80, 443} or not host:
        raise HermesError(f"Desteklenmeyen site alan adı: {host or raw}")
    if host in MEDIAMARKT_HOSTS:
        return SITE_MEDIAMARKT
    for domains, site in SITE_HOST_DOMAINS:
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return site
    raise HermesError(f"Desteklenmeyen site alan adı: {host or raw}")


def safe_http_url(url: Any) -> str:
    """Return url only if it uses http(s) with a network host; blocks javascript:/data: links."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return raw


def site_label(site: str) -> str:
    return SITE_LABELS.get(site, site.title())


def referer_for_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}/"
    return AMAZON_BASE_URL + "/"


def build_headers(url: str) -> Dict[str, str]:
    headers = dict(DEFAULT_HEADERS)
    headers["User-Agent"] = random.choice(USER_AGENTS)
    headers["Referer"] = referer_for_url(url)
    return headers
