import json
import re
import time
from decimal import Decimal
from typing import Any, Dict, Iterable, List
from urllib.parse import urlencode, urljoin

import requests

from ..constants import CHROME_CLIENT_HINTS, SITE_HM
from ..errors import HermesError, OutOfStockHermesError
from ..logging_utils import log
from ..traffic import count_curl
from ..models import OfferResult, ProductPreview, VariantPreview
from ..utils import build_headers, normalize_offer_text, parse_decimal, repair_mojibake
from .base import Provider, extract_title, iter_json_objects, outside_variant_filter, soup_from_html
from .product_page import product_json, explicit_price, visible_price, scoped_soup
from .http import HtmlResponse, curl_requests, read_site_html

OUT_OF_STOCK_MARKERS = (
    "benzer urunler",
    "benzer ürünler",
    "stokta yok",
    "tukendi",
    "tükendi",
    "out of stock",
    "sold out",
    "unavailable",
    "not available",
)


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", repair_mojibake(str(value or ""))).strip()


def _strip_parenthetical(value: str) -> str:
    return _clean(re.sub(r"\([^)]*\)", " ", value))


def _size_tokens(value: str) -> set[str]:
    normalized = normalize_offer_text(_strip_parenthetical(value))
    ignored = {"eu", "us", "uk", "yas", "yaş", "yil", "yıl", "beden", "size"}
    return {token for token in re.findall(r"[a-z0-9]+", normalized) if token not in ignored}


def _size_matches(variant_size: str, requested_size: str) -> bool:
    requested = normalize_offer_text(_strip_parenthetical(requested_size))
    variant = normalize_offer_text(_strip_parenthetical(variant_size))
    if not requested:
        return True
    if requested == variant:
        return True
    requested_tokens = _size_tokens(requested)
    variant_tokens = _size_tokens(variant)
    return bool(requested_tokens) and requested_tokens.issubset(variant_tokens)


def _is_available(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value > 0
    if isinstance(value, dict):
        for key in ("available", "inStock", "isAvailable", "stock", "stockLevel", "quantity"):
            if key in value:
                return _is_available(value.get(key))
        text = " ".join(_clean(item) for item in value.values())
        normalized = normalize_offer_text(text)
        return not any(marker in normalized for marker in OUT_OF_STOCK_MARKERS)
    if isinstance(value, list):
        return any(_is_available(item) for item in value)
    normalized = normalize_offer_text(str(value))
    if normalized in {"true", "instock", "in stock", "available"}:
        return True
    if normalized in {"false", "0", "outofstock", "soldout", "unavailable"}:
        return False
    return not any(marker in normalized for marker in OUT_OF_STOCK_MARKERS)


def _json_payloads(html: str) -> Iterable[Any]:
    soup = soup_from_html(html)
    for script in soup.find_all("script"):
        raw = script.string or script.get_text(" ", strip=True)
        if not raw:
            continue
        raw = raw.strip()
        if script.get("type") and "json" in str(script.get("type")).casefold():
            try:
                yield json.loads(raw)
                continue
            except json.JSONDecodeError:
                pass
        for pattern in (
            r"window\.__HM_STATE__\s*=\s*(\{.*?\})\s*;",
            r"window\.__PRODUCT_DATA__\s*=\s*(\{.*?\})\s*;",
            r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\})\s*;",
        ):
            match = re.search(pattern, raw, re.S)
            if not match:
                continue
            try:
                yield json.loads(match.group(1))
            except json.JSONDecodeError:
                continue


def _field(data: dict, names: tuple[str, ...]) -> Any:
    for name in names:
        if name in data and data.get(name) not in (None, ""):
            return data.get(name)
    return None


def _price_from_value(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            price = parse_decimal(str(value))
        except HermesError:
            return None
        return price if price.is_finite() and price > 0 else None
    if isinstance(value, str):
        try:
            price = parse_decimal(value)
        except HermesError:
            return None
        return price if price.is_finite() and price > 0 else None
    if isinstance(value, list):
        candidates = [_price_from_value(item) for item in value]
        candidates = [item for item in candidates if item is not None]
        return candidates[0] if len(set(candidates)) == 1 else None
    if isinstance(value, dict):
        for key in (
            "formattedValue",
            "formattedPrice",
            "currentPrice",
            "salePrice",
            "redPrice",
            "whitePrice",
            "price",
            "value",
            "amount",
        ):
            price = _price_from_value(value.get(key))
            if price is not None:
                return price
    return None


def _price_from_product(data: dict) -> Decimal | None:
    for key in ("prices", "price", "priceInfo", "currentPrice", "salePrice", "redPrice", "whitePrice", "offers"):
        price = _price_from_value(data.get(key))
        if price is not None:
            return price
    return None


def _size_name(size_data: Any) -> str:
    if isinstance(size_data, str):
        return _strip_parenthetical(size_data)
    if not isinstance(size_data, dict):
        return ""
    value = _field(size_data, ("name", "size", "sizeName", "label", "displayName", "value"))
    return _strip_parenthetical(_clean(value))


def _size_available(size_data: Any) -> bool:
    if isinstance(size_data, str):
        return True
    if not isinstance(size_data, dict):
        return False
    for key in ("available", "inStock", "isAvailable", "stock", "stockLevel", "quantity", "availability"):
        if key in size_data:
            return _is_available(size_data.get(key))
    text = " ".join(_clean(value) for value in size_data.values())
    return _is_available(text)


def _sizes_from_product(data: dict) -> list[tuple[str, bool]]:
    raw_sizes = _field(data, ("sizes", "sizeVariants", "variantSizes", "skus", "stock", "availability"))
    sizes: list[tuple[str, bool]] = []
    if isinstance(raw_sizes, list):
        for size_data in raw_sizes:
            size_name = _size_name(size_data)
            if size_name:
                sizes.append((size_name, _size_available(size_data)))
    elif isinstance(raw_sizes, dict):
        for key, value in raw_sizes.items():
            if isinstance(value, dict):
                size_name = _size_name(value) or _strip_parenthetical(str(key))
                sizes.append((size_name, _size_available(value)))
            else:
                sizes.append((_strip_parenthetical(str(key)), _is_available(value)))
    return sizes


def _variants_from_product(data: dict) -> list[dict]:
    variants: list[dict] = []
    for key in ("colors", "colourVariants", "colorVariants", "articles", "variants", "products"):
        raw_variants = data.get(key)
        if isinstance(raw_variants, list):
            variants.extend(item for item in raw_variants if isinstance(item, dict))
        elif isinstance(raw_variants, dict):
            variants.extend(item for item in raw_variants.values() if isinstance(item, dict))
    return variants


def _product_like_objects(html: str) -> list[dict]:
    objects: list[dict] = []
    for payload in _json_payloads(html):
        for item in iter_json_objects(payload):
            if not isinstance(item, dict):
                continue
            has_name = bool(_field(item, ("name", "title", "productName")))
            has_price = _price_from_product(item) is not None
            has_sizes = bool(_sizes_from_product(item))
            has_variants = bool(_variants_from_product(item))
            if has_name and (has_price or has_sizes or has_variants):
                objects.append(item)
    return objects


def _absolute_url(raw_url: str, source_url: str) -> str:
    return urljoin(source_url or "https://www2.hm.com/", _clean(raw_url))


def _display_title(product_name: str, color: str, size: str) -> str:
    parts = [_clean(product_name)]
    for value in (color, size):
        clean = _clean(value)
        if clean and normalize_offer_text(clean) not in {normalize_offer_text(item) for item in parts}:
            parts.append(clean)
    return " / ".join(parts)


def _offers_from_data(data: dict, source_url: str, requested_size: str = "") -> list[OfferResult]:
    base_name = _clean(_field(data, ("name", "title", "productName")) or "H&M ürünü")
    base_color = _clean(_field(data, ("color", "colorName", "colour", "colourName", "swatchColorName")))
    base_price = _price_from_product(data)
    base_url = _absolute_url(_clean(_field(data, ("url", "link", "productUrl")) or source_url), source_url)
    products = [data] + _variants_from_product(data)
    offers: list[OfferResult] = []

    for product in products:
        name = _clean(_field(product, ("name", "title", "productName")) or base_name)
        color = _clean(_field(product, ("color", "colorName", "colour", "colourName", "swatchColorName")) or base_color)
        price = _price_from_product(product) or base_price
        url = _absolute_url(_clean(_field(product, ("url", "link", "productUrl")) or base_url), source_url)
        sizes = _sizes_from_product(product)
        if price is None:
            continue
        if not sizes and not requested_size:
            if not _is_available(product):
                continue
            offers.append(OfferResult(title=_display_title(name, color, ""), price=price, seller="H&M", url=url))
            continue
        exact_sizes = [
            (size_name, available) for size_name, available in sizes
            if requested_size and normalize_offer_text(_strip_parenthetical(size_name)) == normalize_offer_text(_strip_parenthetical(requested_size))
        ]
        candidate_sizes = exact_sizes or sizes
        for size_name, available in candidate_sizes:
            if requested_size and not _size_matches(size_name, requested_size):
                continue
            if not available:
                continue
            offers.append(
                OfferResult(
                    title=_display_title(name, color, size_name),
                    price=price,
                    seller="H&M",
                    url=url,
                )
            )
    return offers


def _fallback_offer(html: str, source_url: str) -> OfferResult | None:
    soup = scoped_soup(soup_from_html(html))
    title = extract_title(soup) or ""
    product = product_json(soup, title, source_url)
    jsonld_price = explicit_price(product) if product else None
    price = jsonld_price or visible_price(soup, ["head meta[property='product:price:amount']", "head meta[property='og:price:amount']"]) or _fallback_text_price(str(soup))
    if price is None:
        return None
    title = title or _clean(soup.find("h1").get_text(" ", strip=True) if soup.find("h1") else "H&M ürünü")
    color_element = soup.find(string=re.compile(r"\b(Renk|Colour|Color)\b", re.I))
    color = ""
    if color_element:
        color = re.sub(r"^(Renk|Colour|Color)\s*:?\s*", "", _clean(color_element), flags=re.I)
    return OfferResult(title=_display_title(title, color, ""), price=price, seller="H&M", url=source_url)


def _fallback_text_price(html: str) -> Decimal | None:
    text = _clean(soup_from_html(html).get_text(" ", strip=True))
    candidates: list[Decimal] = []
    for match in re.finditer(r"(\d{1,3}(?:\.\d{3})*(?:,\d{2})?)\s*(?:TL|₺)", text, flags=re.I):
        try:
            parsed = parse_decimal(match.group(1))
        except HermesError:
            continue
        if parsed > 0:
            candidates.append(parsed)
    return candidates[0] if len(set(candidates)) == 1 else None


def extract_offers(html: str, source_url: str = "", size: str = "") -> List[OfferResult]:
    requested_size = _clean(size)
    offers: List[OfferResult] = []
    seen: set[tuple[str, str, str]] = set()
    matched_size = False
    matched_available = False
    stock_title = ""
    stock_url = ""
    fallback_title = ""
    fallback_url = ""

    for product in _product_like_objects(html):
        base_name = _clean(_field(product, ("name", "title", "productName")) or "H&M ürünü")
        base_color = _clean(_field(product, ("color", "colorName", "colour", "colourName", "swatchColorName")))
        base_url = _absolute_url(_clean(_field(product, ("url", "link", "productUrl")) or source_url), source_url)
        if requested_size and not fallback_title:
            fallback_title = _display_title(base_name, base_color, requested_size)
            fallback_url = base_url
        product_offers = _offers_from_data(product, source_url, requested_size)
        sizes = _sizes_from_product(product)
        if requested_size and sizes:
            exact = [
                (size_name, available) for size_name, available in sizes
                if normalize_offer_text(_strip_parenthetical(size_name)) == normalize_offer_text(_strip_parenthetical(requested_size))
            ]
            for size_name, available in exact or sizes:
                if _size_matches(size_name, requested_size):
                    matched_size = True
                    matched_available = matched_available or available
                    if not stock_title:
                        stock_title = _display_title(base_name, base_color, size_name)
                        stock_url = base_url
        for offer in product_offers:
            key = (normalize_offer_text(offer.title), str(offer.price), normalize_offer_text(offer.url or ""))
            if key in seen:
                continue
            seen.add(key)
            offers.append(offer)

    if offers:
        return offers
    if requested_size:
        title = stock_title or fallback_title
        url = stock_url or fallback_url
        if not matched_size:
            raise OutOfStockHermesError(f"H&M beden bulunamadı: {requested_size}", title, url)
        if not matched_available:
            raise OutOfStockHermesError(f"H&M beden stokta değil: {requested_size}", title, url)
        raise OutOfStockHermesError(f"H&M beden fiyatı bulunamadı: {requested_size}", title, url)

    fallback = _fallback_offer(html, source_url)
    if fallback:
        return [fallback]
    raise HermesError("H&M sayfasından fiyat/stok bilgisi bulunamadı.")


def extract_offer(html: str, source_url: str = "") -> OfferResult:
    return extract_offers(html, source_url=source_url)[0]


# ---------------------------------------------------------------------------
# Fetching: H&M's product search API returns every color with its sizes.
# ---------------------------------------------------------------------------

HM_API_BASE_URL = "https://api.hm.com/search-services/v1/tr_tr/search/byids"
ACCESS_DENIED_MARKERS = (
    "access denied",
    "sec-if-cpt",
    "you don't have permission to access",
    "akamai bot manager",
    "akamai security",
)


def is_access_denied_page(html: str) -> bool:
    normalized = normalize_offer_text(html)
    return any(marker in normalized for marker in ACCESS_DENIED_MARKERS)


def hm_headers(url: str) -> Dict[str, str]:
    headers = build_headers(url)
    headers.update(
        {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Origin": "https://www2.hm.com",
            "Referer": url,
            **CHROME_CLIENT_HINTS,
        }
    )
    return headers


def article_id_from_url(url: str) -> str:
    match = re.search(r"productpage\.(\d+)\.html", url)
    if match:
        return match.group(1)
    raise HermesError("H&M linkinden ürün kodu okunamadı.")


def _api_url(article_ids: List[str]) -> str:
    unique_ids = list(dict.fromkeys(article_id for article_id in article_ids if article_id))
    return f"{HM_API_BASE_URL}?{urlencode({'ids': '|'.join(unique_ids), 'touchPoint': 'DESKTOP'})}"


def _api_get(session: requests.Session, api_url: str, source_url: str, timeout: int) -> Dict[str, Any]:
    headers = hm_headers(source_url)
    if curl_requests is not None:
        response = count_curl(curl_requests.get(api_url, headers=headers, timeout=timeout, impersonate="chrome124"))
    else:
        response = session.get(api_url, headers=headers, timeout=timeout)
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError as exc:
        raise HermesError("H&M API ürün verisini JSON olarak döndürmedi.") from exc
    if not isinstance(data, dict):
        raise HermesError("H&M API beklenmeyen ürün verisi döndürdü.")
    return data


def _products_from_api_data(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    product_list = (data.get("articles") or {}).get("productList") if isinstance(data.get("articles"), dict) else None
    return [item for item in product_list if isinstance(item, dict)] if isinstance(product_list, list) else []


def fetch_hm_page(session: requests.Session, url: str, timeout: int, *, selected_colors=(), color_memory=None) -> HtmlResponse:
    article_id = article_id_from_url(url)
    products = _products_from_api_data(_api_get(session, _api_url([article_id]), url, timeout))
    if not products:
        raise HermesError("H&M API ürün verisi döndürmedi.")
    now = time.monotonic()
    swatch_ids: dict[str, None] = {}
    skipped_ids = set()
    for product in products:
        for swatch in product.get("swatches") or []:
            if not isinstance(swatch, dict):
                continue
            sku = str(swatch.get("articleId") or "").strip()
            if not sku or sku == article_id:
                continue
            label = normalize_offer_text(_clean(swatch.get("colorName") or swatch.get("colourName")))
            known = color_memory.get(sku) if color_memory is not None else None
            if not label and known and now < known[1]:
                label = known[0]
            if selected_colors and label and label not in selected_colors:
                skipped_ids.add(sku)
            else:
                swatch_ids[sku] = None
    if skipped_ids - swatch_ids.keys():
        log(f"H&M seçilmeyen renkler toplu istekten çıkarıldı: ürün={article_id} | adet={len(skipped_ids - swatch_ids.keys())}")
    if swatch_ids:
        products = _products_from_api_data(_api_get(session, _api_url([article_id, *swatch_ids]), url, timeout))
        if not products:
            raise HermesError("H&M API varyasyon verisi döndürmedi.")
    if color_memory is not None:
        for product in products:
            sku = str(product.get("id") or product.get("articleId") or "").strip()
            label = normalize_offer_text(_clean(_field(product, ("colorName", "colourName", "swatchColorName"))))
            if sku in swatch_ids and label:
                if sku not in color_memory and len(color_memory) >= 512:
                    color_memory.pop(next(iter(color_memory)))
                color_memory[sku] = (label, now + 3600)
    html = (
        '<html><body><script type="application/json" id="hm-product-data">'
        f"{json.dumps({'products': products}, ensure_ascii=False)}"
        "</script></body></html>"
    )
    return HtmlResponse(url, html)


class HMProvider(Provider):
    site = SITE_HM

    def __init__(self) -> None:
        self.pages: dict = {}
        self.color_memory: dict[str, tuple[str, float]] = {}

    def begin_cycle(self) -> None:
        self.pages = {}

    card_options = ("size", "variant_filter", "notify_on_stock")

    def inspect(self, url, ctx):
        """Every colour of the page (its swatches) with each size, price and stock."""
        html = read_site_html(fetch_hm_page(ctx.session, url, ctx.timeout), "H&M", is_access_denied_page,
                              message="H&M bot koruması nedeniyle ürün verisi okunamadı.")
        variants, colors, sizes, title = [], [], [], ""
        for data in _product_like_objects(html):
            name = _clean(_field(data, ("name", "title", "productName")) or "H&M ürünü")
            color = _clean(_field(data, ("color", "colorName", "colour", "colourName", "swatchColorName")))
            price = _price_from_product(data)
            title = title or name
            if color and color not in colors:
                colors.append(color)
            for size, available in _sizes_from_product(data):
                if size not in sizes:
                    sizes.append(size)
                variants.append(VariantPreview(" / ".join(part for part in (color, size) if part), price, available,
                                               {key: value for key, value in (("Renk", color), ("Beden", size)) if value}))
        if not variants:
            return super().inspect(url, ctx)
        dimensions = {key: values for key, values in (("Renk", colors), ("Beden", sizes)) if values}
        return ProductPreview(self.site, title, variants, dimensions)

    def keeps_offer(self, watch, offer) -> bool:
        """Only the chosen colours; each colour is a whole part of the offer title."""
        dimension = outside_variant_filter(watch, offer.title, whole_parts=True)
        if dimension:
            log(f"H&M varyant seçimi nedeniyle sonuç atlandı ({dimension}): {offer.title}")
        return not dimension

    def read(self, watch, ctx, outcome):
        colors = frozenset(normalize_offer_text(value) for value in watch.variant_filter.get("Renk", []))
        key = (watch.url, colors)
        if key not in self.pages:
            self.pages[key] = fetch_hm_page(ctx.session, watch.url, ctx.timeout, selected_colors=colors, color_memory=self.color_memory)
        html = read_site_html(
            self.pages[key], "H&M", is_access_denied_page,
            message="H&M bot koruması nedeniyle ürün verisi okunamadı.",
        )
        offers = extract_offers(html, source_url=watch.url, size=watch.size)
        if watch.size:
            log(f"H&M beden kontrol edildi: {watch.name or watch.url} | beden={watch.size} | adet={len(offers)}")
        return offers
