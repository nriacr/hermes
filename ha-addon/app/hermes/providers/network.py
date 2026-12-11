import json
import re

from ..constants import SITE_NETWORK
from ..errors import HermesError, OutOfStockHermesError
from ..logging_utils import log
from ..models import OfferResult
from ..utils import normalize_offer_text, parse_decimal
from .base import (
    Provider,
    extract_jsonld_product,
    extract_title,
    size_preview,
    soup_from_html,
)
from .http import fetch_with_retries, read_site_html
from .product_page import product_json, explicit_price, visible_price, scoped_soup, unavailable
from .size_availability import clean_size, requested_size_state, size_matches

NETWORK_SELECTORS = [
    ".product-detail__price",
    ".product-price",
    ".price-current",
    ".current-price",
    ".new-price",
    ".discount-price",
    ".sales-price",
    "[data-testid='price']",
    "[itemprop='price']",
]

PRICE_PATTERN = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+(?:,\d{2})?)"

NETWORK_BASKET_PATTERNS = [
    re.compile(
        r"(?<!\d)\d+\s*ve\s*(?:üzeri|uzeri)(?:\s+adet)?(?:\s+(?:için|icin))?\s*"
        rf"(?P<price>{PRICE_PATTERN})\s*tl",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"\d+\s*ve\s*(?:üzeri|uzeri|ve\s*üzeri|ve\s*uzeri).{0,120}?sepette\s*"
        rf"(?P<price>{PRICE_PATTERN})\s*tl",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        rf"sepette\s*(?P<price>{PRICE_PATTERN})\s*tl",
        re.IGNORECASE | re.DOTALL,
    ),
]


def _extract_basket_price(soup):
    text = soup.get_text(" ", strip=True)
    candidates = []
    for pattern in NETWORK_BASKET_PATTERNS:
        for match in pattern.finditer(text):
            try:
                price = parse_decimal(match.group("price"))
            except HermesError:
                continue
            if price > 0:
                candidates.append(price)
    return min(candidates) if candidates else None


def _network_product_payload(html: str) -> dict:
    """Return Network's server-rendered product payload without touching other providers."""
    match = re.search(r"\bvar\s+product\s*=\s*", html)
    if not match:
        return {}
    try:
        # The payload contains nested objects, so a balanced JSON decoder is
        # safer than a regular expression that has to guess where it ends.
        payload, _ = json.JSONDecoder().raw_decode(html[match.end() :].lstrip())
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _network_requested_size_state(html: str, requested_size: str) -> tuple[bool, bool]:
    """Read Network's authoritative ``Sizes`` / ``NoStock`` values first."""
    product = _network_product_payload(html)
    sizes = product.get("Sizes") if isinstance(product, dict) else None
    if isinstance(sizes, list):
        requested_norm = normalize_offer_text(clean_size(requested_size))
        exact_sizes = [
            size for size in sizes
            if isinstance(size, dict) and normalize_offer_text(clean_size(size.get("ValueText"))) == requested_norm
        ]
        found = False
        available = False
        for size in exact_sizes or sizes:
            if not isinstance(size, dict) or not size_matches(size.get("ValueText"), requested_size):
                continue
            found = True
            available = available or not bool(size.get("NoStock"))
        if found:
            return found, available

    # Preserve a narrow fallback for future Network markup changes. This only
    # decides stock state; Network's price parser remains fully isolated here.
    return requested_size_state(html, requested_size)


def extract_offer(html: str, source_url: str = "") -> OfferResult:
    soup = scoped_soup(soup_from_html(html))
    title = extract_title(soup) or ""
    product = product_json(soup, title, source_url)
    title = title or (product or {}).get("name") or "Network urunu"
    if product and unavailable(product):
        raise OutOfStockHermesError("Network ürünü stokta yok.", title, source_url)
    jsonld_price = explicit_price(product) if product else None
    basket_price = _extract_basket_price(soup)

    for price in (
        basket_price,
        jsonld_price,
        visible_price(soup, NETWORK_SELECTORS + ["head meta[property='product:price:amount']", "head meta[property='og:price:amount']"]),
    ):
        if price is not None:
            campaign = basket_price == price
            return OfferResult(title=title, price=price, seller=None, url=source_url or None,
                source="product-campaign" if campaign else "selected-product-price",
                conditions="Üründe gösterilen sepet/adet kampanyası" if campaign else "")

    raise HermesError("Network sayfasindan fiyat bulunamadi.")


def extract_offers(html: str, source_url: str = "", size: str = "") -> list[OfferResult]:
    """Read Network's price only when the requested apparel size is available."""
    requested_size = str(size or "").strip()
    if not requested_size:
        return [extract_offer(html, source_url=source_url)]
    found, available = _network_requested_size_state(html, requested_size)
    if not found or not available:
        soup = soup_from_html(html)
        title = extract_jsonld_product(soup)[0] or extract_title(soup) or "Network urunu"
        if not found:
            raise OutOfStockHermesError(
                f"Network beden bulunamadı: {requested_size}", title, source_url
            )
        raise OutOfStockHermesError(
            f"Network beden stokta değil: {requested_size}", title, source_url
        )
    return [extract_offer(html, source_url=source_url)]


class NetworkProvider(Provider):
    site = SITE_NETWORK

    card_options = ("size", "notify_on_stock")

    def inspect(self, url, ctx):
        html = read_site_html(fetch_with_retries(ctx.session, url, ctx.timeout), "Network")
        offer = extract_offer(html, source_url=url)
        sizes = _network_product_payload(html).get("Sizes")
        sizes = [(str(size.get("ValueText") or "").strip(), not size.get("NoStock"))
                 for size in sizes if isinstance(size, dict)] if isinstance(sizes, list) else []
        return size_preview(self.site, offer.title, offer.price, sizes)

    def read(self, watch, ctx, outcome):
        response = fetch_with_retries(ctx.session, watch.url, ctx.timeout)
        offers = extract_offers(read_site_html(response, "Network"), source_url=watch.url, size=watch.size)
        if watch.size:
            log(f"Network beden kontrol edildi: {watch.name or watch.url} | beden={watch.size} | adet={len(offers)}")
        return offers
