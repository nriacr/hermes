"""Hepsiburada product detail pages: the lowest seller offer from the page and embedded listings."""

import re
from dataclasses import replace
from decimal import Decimal
from typing import Iterable, Optional

from ...errors import HermesError
from ...logging_utils import ProblemLog
from ...models import OfferResult
from ...utils import normalize_offer_text, repair_mojibake
from ..base import extract_price_from_selectors, extract_title
from .common import (
    product_candidates_once,
    product_soup,
    DETAIL_PRICE_SELECTORS,
    PRODUCT_URL_RE,
    HepsiburadaCandidate,
    _absolute_url,
    _clean_text,
    _dedupe_candidates,
    _embedded_text,
    _json_object_at,
    _log_candidates,
    _product_id_from_url,
    _readable_source_text,
)
from .prices import (
    _cart_special_prices,
    _has_premium_marker,
    _listing_mapping_price,
    _premium_tag_discount,
    _premium_prices,
    _valid_prices_from_text,
)
from .search import _search_candidates_from_dom, _search_candidates_from_json
from .variants import _selected_variant_listing_mappings, _visible_lines_until_details


def _detail_seller(lines: list[str]) -> str:
    joined = "\n".join(lines)
    match = re.search(r"Satıcı\s*:?[ \t]*\n?[ \t]*([^\n]{2,80})", joined, re.IGNORECASE)
    if match:
        seller = re.split(r"(Takip et|Satıcıya sor|Değerlendirme)", match.group(1), maxsplit=1)[0]
        seller = _clean_text(seller.replace("Resmi Satıcı", ""))
        if seller and normalize_offer_text(seller) not in {"ol", "satici ol", "satici"}:
            return seller
    return ""


def _select_best_candidate(
    candidates: list[HepsiburadaCandidate],
    *,
    official_seller_only: bool = False,
) -> HepsiburadaCandidate:
    if official_seller_only:
        official = [item for item in candidates if normalize_offer_text(item.seller) == "hepsiburada"]
        if official:
            return official[0]
    return candidates[0]


def _embedded_listing_mappings(text: str, selected_product_id: str = "") -> Iterable[dict]:
    selected_mappings = _selected_variant_listing_mappings(text, selected_product_id)
    current = _current_product_listing_mapping(text, selected_product_id)
    if current or selected_mappings:
        seen = set()
        # The current product carries its live price and campaign tags. The
        # compact variant list can contain an older price for the same listing.
        for mapping in ([current] if current else []) + selected_mappings:
            listing_id = str(mapping.get("listingId") or "").strip()
            seller = str(mapping.get("merchantName") or "").strip()
            if not seller:
                continue
            key = listing_id or f"{seller}:{mapping.get('finalPriceOnSale')}:{mapping.get('minimumPrice')}"
            if key in seen:
                continue
            seen.add(key)
            yield mapping
        return
    if selected_product_id:
        return

    start_pattern = re.compile(r'\{(?="(?:aiBasedShipmentDay|merchantId)"[\s\S]{0,1400}?"listingId")')
    seen = set()
    for match in start_pattern.finditer(text):
        mapping = _json_object_at(text, match.start())
        if not mapping:
            continue
        listing_id = str(mapping.get("listingId") or "").strip()
        seller = str(mapping.get("merchantName") or "").strip()
        if not listing_id or not seller:
            continue
        key = listing_id or f"{seller}:{match.start()}"
        if key in seen:
            continue
        seen.add(key)
        yield mapping


def _current_product_listing_mapping(text: str, selected_product_id: str) -> Optional[dict]:
    if not selected_product_id:
        return None
    pattern = re.compile(r'"sku"\s*:\s*"' + re.escape(selected_product_id) + r'"', re.IGNORECASE)
    for match in pattern.finditer(text):
        position = match.start()
        for _ in range(20):
            position = text.rfind("{", 0, position)
            if position < 0:
                break
            mapping = _json_object_at(text, position)
            if (
                mapping
                and str(mapping.get("sku") or "").upper() == selected_product_id.upper()
                and mapping.get("listingId")
                and mapping.get("merchantName")
                and isinstance(mapping.get("prices"), list)
            ):
                # Keep only this seller's own pricing fields. Nested variants,
                # recommendations and other sellers must not supply prices/tags.
                keys = ("sku", "listingId", "merchantName", "prices", "minimumPrices", "paymentTag", "tagList")
                return {key: mapping[key] for key in keys if key in mapping}
            position -= 1
    return None


def _embedded_detail_candidates(soup, source_url: str = "") -> list[HepsiburadaCandidate]:
    return product_candidates_once(soup, ("embedded", source_url), lambda: _build_embedded_candidates(soup, source_url))


def _build_embedded_candidates(soup, source_url: str) -> list[HepsiburadaCandidate]:
    html = _embedded_text(soup)
    if '"merchantName"' not in html or not any(key in html for key in ('"minimumPrice"', '"finalPriceOnSale"', '"prices"')):
        return []
    selected_product_id = _product_id_from_url(source_url)
    title = extract_title(soup) or "Hepsiburada ürünü"
    candidates = []
    for mapping in _embedded_listing_mappings(html, selected_product_id):
        price = _listing_mapping_price(mapping)
        if price is None:
            continue
        seller = _clean_text(mapping.get("merchantName") or "")
        has_coupon = _premium_tag_discount(mapping) > 0
        if mapping.get("sku") and has_coupon:
            detail = _detail_candidate(soup, warn_missing_premium=False)
            if detail and detail.has_preferred_price and normalize_offer_text(detail.seller) == normalize_offer_text(seller):
                price = detail.price
        listing_id = str(mapping.get("listingId") or "").strip()
        url = _absolute_url(str(mapping.get("url") or "")) if PRODUCT_URL_RE.search(str(mapping.get("url") or "")) else ""
        seller_key = normalize_offer_text(seller)
        identity = f"{selected_product_id}:{seller_key}" if selected_product_id and seller_key else listing_id
        identity = identity or f"{seller.casefold()}:{price}"
        candidates.append(
            HepsiburadaCandidate(
                title=title,
                price=price,
                url=url,
                seller=seller,
                identity=identity,
                has_preferred_price=has_coupon,
            )
        )
    return _dedupe_candidates(candidates)


def extract_embedded_variant_offer(
    html: str,
    source_url: str,
    *,
    official_seller_only: bool = False,
) -> Optional[OfferResult]:
    soup = product_soup(html)
    candidates = _embedded_detail_candidates(soup, source_url=source_url)
    if not candidates:
        return None
    _log_candidates(candidates)
    best = _select_best_candidate(candidates, official_seller_only=official_seller_only)
    return OfferResult(
        title=repair_mojibake(best.title),
        price=best.price,
        seller=best.seller or None,
        url=source_url,
    )


# The same page fails the same way every round; one line per product per 30 minutes is enough.
_PREMIUM_PROBLEMS = ProblemLog(interval=1800)


def _detail_candidate(soup, *, warn_missing_premium: bool = True) -> Optional[HepsiburadaCandidate]:
    title = extract_title(soup) or "Hepsiburada ürünü"
    lines = _visible_lines_until_details(soup)
    seller = _detail_seller(lines)
    line_text = "\n".join(lines)
    cart_special_prices = _cart_special_prices(line_text)
    premium_prices = _premium_prices(line_text)
    readable_source_text = ""
    if not cart_special_prices or not premium_prices:
        readable_source_text = _readable_source_text(soup)
        if not cart_special_prices:
            cart_special_prices = _cart_special_prices(readable_source_text)
        if not premium_prices:
            premium_prices = _premium_prices(readable_source_text)
    if warn_missing_premium and not premium_prices and (_has_premium_marker(line_text) or _has_premium_marker(readable_source_text)):
        _PREMIUM_PROBLEMS.failure(title, "Hepsiburada Premium metni bulundu ama fiyat ayrıştırılamadı.")
    preferred_prices = [*cart_special_prices, *premium_prices]
    price = min(preferred_prices) if preferred_prices else None
    if price is None:
        price = extract_price_from_selectors(soup, DETAIL_PRICE_SELECTORS)
    if price is None:
        line_prices = _valid_prices_from_text(line_text)
        price = min(line_prices) if line_prices else None
    if price is None:
        return None
    return HepsiburadaCandidate(
        title=title,
        price=price,
        url="",
        seller=seller,
        has_preferred_price=bool(preferred_prices),
    )


def _product_candidates(soup, source_url: str, selected_product_id: str) -> list[HepsiburadaCandidate]:
    return product_candidates_once(soup, ("product", source_url, selected_product_id),
                                   lambda: _build_product_candidates(soup, source_url, selected_product_id))


def _build_product_candidates(soup, source_url: str, selected_product_id: str) -> list[HepsiburadaCandidate]:
    candidates = list(_embedded_detail_candidates(soup, source_url=source_url))
    detail = _detail_candidate(soup, warn_missing_premium=not any(item.has_preferred_price for item in candidates))
    if detail and (detail.has_preferred_price or not candidates):
        if not detail.seller:
            current = _current_product_listing_mapping(_embedded_text(soup), selected_product_id)
            if current:
                detail = replace(detail, seller=_clean_text(current.get("merchantName") or ""))
        detail.identity = f"{selected_product_id}:{normalize_offer_text(detail.seller)}"
        candidates.append(detail)
    return _dedupe_candidates(candidates)


def extract_offer(
    html: str,
    source_url: str = "",
    *,
    official_seller_only: bool = False,
) -> OfferResult:
    soup = product_soup(html)
    selected_product_id = _product_id_from_url(source_url)
    if selected_product_id:
        candidates = _product_candidates(soup, source_url, selected_product_id)
    else:
        candidates = _search_candidates_from_dom(soup)
        if not candidates:
            candidates = _search_candidates_from_json(soup)
        if not candidates:
            candidates = _embedded_detail_candidates(soup, source_url=source_url)
        if not candidates:
            detail = _detail_candidate(soup)
            candidates = [detail] if detail else []
    if not candidates:
        raise HermesError("Hepsiburada sayfasından fiyat bulunamadı.")

    _log_candidates(candidates)
    best = _select_best_candidate(candidates, official_seller_only=official_seller_only)
    return OfferResult(
        title=repair_mojibake(best.title),
        price=best.price,
        seller=best.seller or None,
        url=best.url or None,
    )


def shown_seller(html: str, source_url: str) -> str:
    """The seller the product page itself sells from; the only one its HTML proves is buyable."""
    soup = product_soup(html)
    current = _current_product_listing_mapping(_embedded_text(soup), _product_id_from_url(source_url))
    if current:
        return _clean_text(current.get("merchantName") or "")
    return _detail_seller(_visible_lines_until_details(soup))


def live_listings(payload) -> list[dict]:
    """Salable listings from the listings API."""
    data = payload.get("data") if isinstance(payload, dict) else None
    listings = data.get("listings") if isinstance(data, dict) else None
    return [
        listing for listing in (listings if isinstance(listings, list) else [])
        if isinstance(listing, dict) and listing.get("isSalable") is not False
    ]


def live_seller_prices(listings: list[dict]) -> dict[str, Decimal]:
    """Live listing prices by normalized seller name."""
    prices: dict[str, Decimal] = {}
    for listing in listings:
        seller = normalize_offer_text(_clean_text(listing.get("merchantName") or ""))
        price = _listing_mapping_price(listing)
        if seller and price is not None:
            prices[seller] = price
    return prices


def extract_verified_offer(
    html: str,
    source_url: str,
    shown: str,
    live_prices: dict[str, Decimal],
    *,
    official_seller_only: bool = False,
) -> OfferResult:
    """The lowest offer among sellers that can really be bought.

    The page's compact seller list can keep sellers that are gone or carry old
    prices. Sellers other than the shown one count only with their live price.
    """
    soup = product_soup(html)
    shown_key = normalize_offer_text(shown)
    candidates = []
    seen_sellers = set()
    for candidate in _product_candidates(soup, source_url, _product_id_from_url(source_url)):
        seller = normalize_offer_text(candidate.seller)
        if seller == shown_key:
            candidates.append(candidate)
            seen_sellers.add(seller)
        elif seller in live_prices:
            candidates.append(replace(candidate, price=live_prices[seller]))
            seen_sellers.add(seller)
    if official_seller_only and "hepsiburada" in live_prices and "hepsiburada" not in seen_sellers:
        title = extract_title(soup) or "Hepsiburada ürünü"
        candidates.append(
            HepsiburadaCandidate(
                title=title,
                price=live_prices["hepsiburada"],
                url=source_url,
                seller="Hepsiburada",
                identity=f"{_product_id_from_url(source_url)}:hepsiburada",
            )
        )
    if not candidates:
        raise HermesError("Hepsiburada sayfasından satın alınabilir fiyat bulunamadı.")
    candidates = _dedupe_candidates(candidates)
    _log_candidates(candidates)
    best = _select_best_candidate(candidates, official_seller_only=official_seller_only)
    return OfferResult(
        title=repair_mojibake(best.title),
        price=best.price,
        seller=best.seller or None,
        url=source_url,
    )
