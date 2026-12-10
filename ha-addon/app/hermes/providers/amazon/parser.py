import json
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import Comment, NavigableString, Tag

from ...errors import HermesError, OutOfStockHermesError, PriceUnavailableHermesError
from ...models import OfferResult
from ...utils import (
    canonical_amazon_product_url,
    extract_asin_from_url,
    make_amazon_absolute_url,
    normalize_offer_text,
    parse_decimal,
    repair_mojibake,
)
from ..base import (
    extract_jsonld_product,
    extract_price_from_meta,
    extract_title,
    soup_from_html,
)
from .common import _step, visible_text_nodes
from .fastselect import indexed

AMAZON_PRODUCT_SELECTORS = [
    "#corePriceDisplay_desktop_feature_div .a-price .a-offscreen",
    "#corePriceDisplay_desktop_feature_div .aok-offscreen",
    "#corePrice_feature_div .a-price .a-offscreen",
    "#corePrice_feature_div .aok-offscreen",
    "#corePriceDisplay_desktop_feature_div span[data-a-color='price'] .a-offscreen",
    "#corePrice_feature_div span[data-a-color='price'] .a-offscreen",
    "#tp_price_block_total_price_ww .a-offscreen",
    ".apexPriceToPay .a-offscreen",
    "#priceblock_ourprice",
    "#priceblock_dealprice",
]

AMAZON_PRIMARY_PRICE_CONTAINERS = [
    "#corePriceDisplay_desktop_feature_div",
    "#corePrice_feature_div",
    "#apex_desktop",
]

BUYING_OPTION_PRICE_PATTERNS = [
    re.compile(
        r"degis\s+tokus\s+olmadan\s+"
        r"(?P<whole>\d{1,3}(?:\.\d{3})+|\d+)"
        r"(?:,(?P<comma_fraction>\d{1,2})|\s*(?P<plain_fraction>\d{2}))?\s*tl"
    ),
    re.compile(
        r"takas\s+olmadan\s+"
        r"(?P<whole>\d{1,3}(?:\.\d{3})+|\d+)"
        r"(?:,(?P<comma_fraction>\d{1,2})|\s*(?P<plain_fraction>\d{2}))?\s*tl"
    ),
]

AMAZON_VARIATION_QUERY_PARAMS = {"smid", "psc", "th"}
AMAZON_VARIATION_SELECTORS = (
    "#inline-twister-row-color_name li",
    "[id*='inline-twister-row-color'] li",
    "#variation_color_name li",
    "#variation_color li",
    "[id*='variation_color'] li",
    "[id^='variation_'] li",
    "[id^='inline-twister-row-'] li",
)

AMAZON_USED_OFFER_LINK_SELECTOR = "a[href*='offer-listing']"
AMAZON_USED_OFFER_CONTAINER_SELECTORS = (
    ".aod-offer",
    "[data-cy='aod-offer']",
    "#aod-offer",
    "#aod-pinned-offer",
    "#olpOfferList .olpOffer",
    "#usedBuySection",
    "#usedAccordionRow",
    "[data-csa-c-slot-id='usedAccordionRow'][role='button']",
)
AMAZON_LOW_STOCK_SELECTORS = (
    "#availability",
    "#availabilityInsideBuyBox_feature_div",
    "#availability_feature_div",
    "#outOfStock",
)
AMAZON_LOW_STOCK_PATTERN = re.compile(r"stokta\s+sadece\s+(?P<quantity>\d+)\s+adet\s+kaldi")
AMAZON_HIGH_PRICE_SELECTORS = (
    "#desktop_buybox", "#buybox", "#apex_desktop", "#fodcx_feature_div",
    "#corePriceDisplay_desktop_feature_div", "#corePrice_feature_div",
    "#price", "#priceInsideBuyBox_feature_div", *AMAZON_LOW_STOCK_SELECTORS,
)


@dataclass(frozen=True)
class AmazonProductVariation:
    label: str
    url: str


def _normalized_variation_url(raw_url: str, asin: str = "") -> str:
    if not raw_url and not asin:
        return ""
    absolute_url = make_amazon_absolute_url(raw_url) if raw_url else ""
    canonical_url = canonical_amazon_product_url(absolute_url, fallback_asin=asin)
    parsed = urlsplit(absolute_url)
    stable_params = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key in AMAZON_VARIATION_QUERY_PARAMS
    ]
    if not stable_params:
        return canonical_url
    return urlunsplit(("https", "www.amazon.com.tr", urlsplit(canonical_url).path, urlencode(stable_params), ""))


def _variation_url_from_element(element) -> str:
    link = element.select_one("a[href]")
    raw_url = str(link.get("href") or "") if link else ""
    asin = ""
    for node in (element, link):
        if not node:
            continue
        asin = str(node.get("data-asin") or node.get("data-defaultasin") or "").strip()
        if asin:
            break
    asin = asin or extract_asin_from_url(raw_url) or ""
    # A carousel arrow ("←", href "javascript:void(0);") sits in the same rows; only a product is a variation.
    return _normalized_variation_url(raw_url, asin) if asin else ""


def _clean_variation_label(value: str) -> str:
    text = repair_mojibake(value).strip()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"^(?:renk|color|colour)\s*[:\-]\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*(?:seçili|selected)\s*$", "", text, flags=re.IGNORECASE)
    if not text or len(text) > 80:
        return ""
    normalized = normalize_offer_text(text)
    if normalized in {"renk", "color", "colour", "secenek", "seçenek"}:
        return ""
    return text


def _variation_label_from_element(element) -> str:
    candidates = []
    for node in (element, element.select_one("a"), element.select_one("img")):
        if not node:
            continue
        candidates.extend(
            str(node.get(attribute) or "")
            for attribute in ("title", "aria-label", "alt", "data-a-html-content")
        )
    candidates.append(element.get_text(" ", strip=True))
    for candidate in candidates:
        label = _clean_variation_label(candidate)
        if label:
            return label
    return ""


def _load_json(value: str) -> dict:
    try:
        loaded = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _script_product_variations(soup, source_url: str, limit: int) -> list[AmazonProductVariation]:
    """Read concrete ASIN edges in every dimension of the current Twister."""
    for script in soup.select("script[type='a-state'][data-a-state]"):
        state = _load_json(str(script.get("data-a-state") or ""))
        if "twister" not in normalize_offer_text(str(state.get("key") or "")):
            continue

        payload = _load_json(script.get_text("", strip=True))
        dimensions = payload.get("sortedDimValuesForAllDims")
        if not isinstance(dimensions, dict):
            continue
        dimension_values = [value for values in dimensions.values() if isinstance(values, list) for value in values]

        variations: list[AmazonProductVariation] = []
        seen_urls: set[str] = set()
        for value in dimension_values:
            if not isinstance(value, dict) or len(variations) >= max(1, limit):
                continue
            state_name = normalize_offer_text(str(value.get("dimensionValueState") or ""))
            label = _clean_variation_label(str(value.get("dimensionValueDisplayText") or ""))
            asin = str(value.get("defaultAsin") or "").strip()
            raw_url = str(value.get("pageLoadURL") or "")
            if not raw_url and state_name == "selected":
                raw_url = source_url
            url = _normalized_variation_url(raw_url, asin)
            if not label or not url or url in seen_urls:
                continue
            seen_urls.add(url)
            variations.append(AmazonProductVariation(label=label, url=url))

        if variations:
            return variations
    return []


DIMENSION_LABELS = {"color_name": "Renk", "size_name": "Boyut", "style_name": "Stil", "pattern_name": "Desen",
                    "configuration": "Yapılandırma", "flavor_name": "Aroma", "item_package_quantity": "Adet"}


def _json_value_after(html: str, key: str):
    """The JSON value written after `"key":` anywhere in the page (Twister state is not valid HTML attributes)."""
    match = re.search(rf'"{re.escape(key)}"\s*:\s*', html)
    if not match:
        return None
    try:
        return json.JSONDecoder().raw_decode(html, match.end())[0]
    except ValueError:
        return None


def _twister_slice(html: str, anchor_key: str) -> str:
    """Return the script block or local window containing the Twister anchor key."""
    match = re.search(rf'"{re.escape(anchor_key)}"\s*:\s*', html)
    if not match:
        return html
    pos = match.start()
    script_start = html.rfind("<script", 0, pos)
    script_end = html.find("</script>", pos)
    if script_start != -1 and script_end != -1 and html.find("</script>", script_start, pos) == -1:
        return html[script_start:script_end]
    return html[max(0, pos - 20000) : pos + 50000]


def product_dimensions(html: str) -> dict[str, list[tuple[str, bool]]]:
    """Every Twister dimension with its values in page order and whether a new offer is selectable."""
    scope = _twister_slice(html, "sortedDimValuesForAllDims")
    dimensions = _json_value_after(scope, "sortedDimValuesForAllDims")
    if not isinstance(dimensions, dict):
        return {}
    labels = _json_value_after(scope, "variationDisplayLabels")
    if not isinstance(labels, dict):
        labels = _json_value_after(html, "variationDisplayLabels")
    labels = labels if isinstance(labels, dict) else {}
    order = _json_value_after(scope, "dimensions")
    if not isinstance(order, list):
        order = _json_value_after(html, "dimensions")
    keys = [key for key in order if key in dimensions] if isinstance(order, list) else []
    found: dict[str, list[tuple[str, bool]]] = {}
    for key in keys + [key for key in dimensions if key not in keys]:
        name = str(labels.get(key) or "").strip() or DIMENSION_LABELS.get(key) or key.removesuffix("_name").replace("_", " ").capitalize()
        for value in dimensions[key] if isinstance(dimensions[key], list) else []:
            label = _clean_variation_label(str(value.get("dimensionValueDisplayText") or "")) if isinstance(value, dict) else ""
            if label and label not in [item for item, _ in found.get(name, [])]:
                state_name = normalize_offer_text(str(value.get("dimensionValueState") or ""))
                found.setdefault(name, []).append((label, state_name not in {"unavailable", "disabled"}))
    return found


def dimension_combinations(html: str) -> list[tuple[str, dict[str, str]]]:
    """Every concrete variant ASIN with its value in each dimension, e.g. ("B0…", {"Renk": "Abis", "Ölçü": "256 GB"})."""
    scope = _twister_slice(html, "dimensionValuesDisplayData")
    combos = _json_value_after(scope, "dimensionValuesDisplayData")
    order = _json_value_after(scope, "dimensions")
    if not isinstance(order, list):
        order = _json_value_after(html, "dimensions")
    if not isinstance(combos, dict) or not isinstance(order, list):
        return []
    labels = _json_value_after(scope, "variationDisplayLabels")
    if not isinstance(labels, dict):
        labels = _json_value_after(html, "variationDisplayLabels")
    labels = labels if isinstance(labels, dict) else {}
    names = [str(labels.get(key) or "").strip() or DIMENSION_LABELS.get(key) or key.removesuffix("_name").replace("_", " ").capitalize()
             for key in order]
    found = []
    for asin, values in combos.items():
        if re.fullmatch(r"[A-Z0-9]{10}", str(asin)) and isinstance(values, list) and len(values) == len(names):
            found.append((asin, {name: _clean_variation_label(value) for name, value in zip(names, values)
                                if isinstance(value, str) and value.strip()}))
    return found


def parse_product_page(html: str):
    """Parse an Amazon product page once for the provider's page-level readers (indexed selects)."""
    return indexed(soup_from_html(html))


def extract_product_variations(
    html: str,
    source_url: str,
    limit: int,
    soup=None,
) -> list[AmazonProductVariation]:
    """Discover real variant ASINs; callers follow these edges across dimensions.

    A disabled new-product swatch can still have a used offer, so retain its ASIN.
    Never manufacture a color/capacity Cartesian product or reuse swatch prices.
    """
    soup = soup or parse_product_page(html)
    variations = _script_product_variations(soup, source_url, limit)
    seen_urls: set[str] = {extract_asin_from_url(item.url) or item.url for item in variations}
    # The modern Twister exposes the entire family, not just the currently
    # selected color/capacity's neighbours. These are explicit real ASINs.
    for script in soup.select("script[type='a-state'][data-a-state]"):
        state = _load_json(str(script.get("data-a-state") or ""))
        if state.get("key") != "twister-plus-desktop-inline-twister-collapse-view-asins-data":
            continue
        payload = _load_json(script.get_text("", strip=True))
        for asin in payload.get("asinsInCollapsedView", []):
            if not isinstance(asin, str) or not re.fullmatch(r"[A-Z0-9]{10}", asin):
                continue
            url = _normalized_variation_url("", asin)
            if asin not in seen_urls and len(variations) < max(1, limit):
                seen_urls.add(asin)
                variations.append(AmazonProductVariation(label="", url=url))
    for selector in AMAZON_VARIATION_SELECTORS:
        elements = soup.select(selector)
        if not elements:
            continue
        for element in elements:
            if len(variations) >= max(1, limit):
                break
            url = _variation_url_from_element(element)
            identity = extract_asin_from_url(url) or url
            if not url or identity in seen_urls:
                continue
            label = _variation_label_from_element(element)
            if not label:
                continue
            seen_urls.add(identity)
            variations.append(AmazonProductVariation(label=label, url=url))

    if not variations:
        return []

    source_variation_url = _normalized_variation_url(source_url, extract_asin_from_url(source_url) or "")
    if source_variation_url and (extract_asin_from_url(source_variation_url) or source_variation_url) not in seen_urls:
        selected = soup.select_one("#variation_color_name .selection, #variation_color .selection")
        selected_label = _clean_variation_label(selected.get_text(" ", strip=True)) if selected else ""
        variations.insert(0, AmazonProductVariation(label=selected_label, url=source_variation_url))
    return variations[: max(1, limit)]


def selected_variation_label(html: str, soup=None) -> str:
    soup = soup or parse_product_page(html)
    values = []
    for node in soup.select("[id^='inline-twister-expanded-dimension-text-'], [id^='variation_'] .selection"):
        label = _clean_variation_label(node.get_text(" ", strip=True))
        if label and label not in values:
            values.append(label)
    return " / ".join(values)


def title_with_variation(title: str, color: str) -> str:
    clean_title = repair_mojibake(title).strip() or "Amazon ürünü"
    clean_color = _clean_variation_label(color)
    for value in clean_color.split(" / "):
        if value and normalize_offer_text(value) not in normalize_offer_text(clean_title):
            clean_title = f"{clean_title} / {value}"
    return clean_title


def _parse_visible_price(text: str):
    clean = str(text or "").strip()
    if not clean:
        return None
    adjacent_fraction = re.search(r"(?P<whole>\d{1,3}(?:\.\d{3})+)(?P<fraction>\d{2})\s*TL", clean, re.I)
    if adjacent_fraction:
        clean = f"{adjacent_fraction.group('whole')},{adjacent_fraction.group('fraction')} TL"
    try:
        return parse_decimal(clean)
    except HermesError:
        return None


def _ancestor_has_active_row(element) -> bool:
    current = element
    while current is not None and getattr(current, "name", None):
        classes = set(current.get("class") or [])
        if (
            current.get("data-csa-c-is-in-initial-active-row") == "true"
            or "a-accordion-active" in classes
        ):
            return True
        current = current.parent
    return False


def _extract_active_customer_visible_price(soup):
    candidates = []
    for amount_input in soup.select("input[name='items[0.base][customerVisiblePrice][amount]']"):
        price = _parse_visible_price(str(amount_input.get("value") or ""))
        if price is None:
            continue
        candidates.append((_ancestor_has_active_row(amount_input), price))
    for is_active, price in candidates:
        if is_active:
            return price
    if candidates:
        return min(price for _, price in candidates)
    return None


def _price_from_split_spans(price_element):
    whole = price_element.select_one(".a-price-whole")
    if not whole:
        return None
    whole_text = re.sub(r"[^\d.]", "", whole.get_text("", strip=True))
    if not whole_text:
        return None
    fraction = price_element.select_one(".a-price-fraction")
    fraction_text = re.sub(r"\D", "", fraction.get_text("", strip=True)) if fraction else "00"
    fraction_text = (fraction_text or "00")[:2].ljust(2, "0")
    return _parse_visible_price(f"{whole_text},{fraction_text} TL")


def _extract_split_primary_price(soup):
    for container_selector in AMAZON_PRIMARY_PRICE_CONTAINERS:
        container = soup.select_one(container_selector)
        if not container:
            continue
        for price_element in container.select(".a-price"):
            classes = set(price_element.get("class") or [])
            if "a-text-price" in classes or price_element.get("data-a-strike") == "true":
                continue
            price = _price_from_split_spans(price_element)
            if price is not None:
                return price
    return None


def _extract_buying_option_price(soup):
    normalized_text = normalize_offer_text(soup.get_text(" ", strip=True))
    for pattern in BUYING_OPTION_PRICE_PATTERNS:
        match = pattern.search(normalized_text)
        if not match:
            continue
        fraction = match.group("comma_fraction") or match.group("plain_fraction") or "00"
        price = _parse_visible_price(f"{match.group('whole')},{fraction} TL")
        if price is not None:
            return price
    return None


def _extract_visible_primary_price(soup):
    active_price = _extract_active_customer_visible_price(soup)
    if active_price is not None:
        return active_price
    split_price = _extract_split_primary_price(soup)
    if split_price is not None:
        return split_price
    buying_option_price = _extract_buying_option_price(soup)
    if buying_option_price is not None:
        return buying_option_price
    for selector in AMAZON_PRODUCT_SELECTORS:
        element = soup.select_one(selector)
        if not element:
            continue
        raw_value = str(element.get("content") or element.get("value") or "").strip()
        price = _parse_visible_price(raw_value or element.get_text(" ", strip=True))
        if price is not None:
            return price
    return None


_EXCLUDED_PRODUCT_AREA_IDS = frozenset(
    {
        "customerReviews",
        "cm-cr-dp-review-list",
        "reviewsMedley",
        "recommendations",
        "similarities_feature_div",
        "sp_detail",
        "rhf",
        "prodDetails",
        "productDescription",
        "aplus",
        "aplus_feature_div",
    }
)


def _product_area_text(soup) -> str:
    """Visible text excluding reviews, recommendations, descriptions, and script/style tags."""
    parts = []
    for node in visible_text_nodes(soup):
        if any(
            getattr(parent, "get", None)
            and (
                str(parent.get("id") or "") in _EXCLUDED_PRODUCT_AREA_IDS
                or str(parent.get("data-hook") or "").startswith("review")
            )
            for parent in node.parents
        ):
            continue
        text = str(node).strip()
        if text:
            parts.append(text)
    return " ".join(parts)


def extract_low_stock_quantity(html: str = "", soup=None) -> Optional[int]:
    """Return Amazon's explicit low-stock quantity, never a generic stock status."""
    soup = soup or parse_product_page(html)
    texts = [
        element.get_text(" ", strip=True)
        for selector in AMAZON_LOW_STOCK_SELECTORS
        for element in soup.select(selector)
    ]
    # Amazon occasionally moves the availability copy outside its usual block.
    # The exact wording remains mandatory, so this fallback cannot turn a plain
    # "Stokta var" message into a numeric stock result.
    texts.append(_product_area_text(soup))
    for text in texts:
        match = AMAZON_LOW_STOCK_PATTERN.search(normalize_offer_text(text))
        if not match:
            continue
        quantity = int(match.group("quantity"))
        if quantity > 0:
            return quantity
    return None


def is_warehouse_search_url(source_url: str) -> bool:
    """Return true only for an explicit Amazon Depo search category."""
    parsed = urlsplit(str(source_url or ""))
    if not parsed.path.rstrip("/").endswith("/s"):
        return False
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    return any(
        normalize_offer_text(query.get(key, "")).replace("-", " ") == "warehouse deals"
        for key in ("i", "s")
    )


def _is_used_offer_url(url: str) -> bool:
    parsed = urlsplit(str(url or ""))
    if parsed.scheme != "https" or parsed.netloc.casefold() not in {"www.amazon.com.tr", "amazon.com.tr"}:
        return False
    if "offer-listing" not in parsed.path:
        return False
    query = {key.casefold(): value.casefold() for key, value in parse_qsl(parsed.query, keep_blank_values=True)}
    return query.get("condition") in {"used", "secondhand"}


def extract_used_offer_listing_url(html: str, source_url: str = "", soup=None) -> str:
    """Find Amazon's dedicated used-offer listing without guessing a seller."""
    soup = soup or parse_product_page(html)
    for link in soup.select(AMAZON_USED_OFFER_LINK_SELECTOR):
        raw_url = str(link.get("href") or "").strip()
        absolute_url = make_amazon_absolute_url(raw_url) if raw_url else ""
        if _is_used_offer_url(absolute_url):
            return absolute_url
    # Amazon sometimes renders the used-offer text before the offer-listing
    # link is hydrated. In that case the ASIN endpoint is still the only
    # acceptable fallback, and it is tried only when the page itself says a
    # second-hand offer exists.
    page_text = normalize_offer_text(_product_area_text(soup))
    asin = extract_asin_from_url(source_url)
    if asin and any(marker in page_text for marker in ("ikinci el", "kullanilmis")):
        return f"https://www.amazon.com.tr/gp/offer-listing/{asin}?condition=used"
    return ""


def _offer_container_price(container):
    for price_element in container.select(".a-price"):
        classes = set(price_element.get("class") or [])
        if "a-text-price" in classes or price_element.get("data-a-strike") == "true":
            continue
        price = _price_from_split_spans(price_element)
        if price is not None:
            return price
        offscreen = price_element.select_one(".a-offscreen")
        if offscreen:
            price = _parse_visible_price(offscreen.get_text(" ", strip=True))
            if price is not None:
                return price
    return None


def _is_in_used_offer(element) -> bool:
    current = element
    while current is not None and getattr(current, "name", None):
        element_id = str(current.get("id") or "")
        classes = set(current.get("class") or [])
        slot_id = str(current.get("data-csa-c-slot-id") or "")
        if (
            element_id in {"usedBuySection", "usedAccordionRow", "aod-offer", "aod-pinned-offer"}
            or slot_id == "usedAccordionRow"
            or "aod-offer" in classes
            or current.get("data-cy") == "aod-offer"
        ):
            return True
        current = current.parent
    return False


def _seller_name_from_text(value: str) -> Optional[str]:
    text = repair_mojibake(value).strip()
    # Amazon's own seller row is sometimes rendered as plain text rather than
    # the sellerProfileTriggerId link. Extra buy-box text after the seller name
    # must not make an otherwise exact Amazon.com.tr value fail the filter.
    official_seller = re.search(
        r"(?:satıcı|satici|seller)\s*[:：]?\s*(amazon\.com\.tr)(?![\w])",
        text,
        re.IGNORECASE,
    )
    if official_seller:
        return "Amazon.com.tr"
    match = re.search(
        r"(?:satıcı|satici|seller)\s*:?\s*(.+?)"
        r"(?=\s+(?:gönderen|gönderici|ships\s+from|fulfilled\s+by)\s*:?|$)",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    seller = re.sub(r"\s+", " ", match.group(1)).strip(" :-/|\t\n")
    return seller or None


def extract_primary_seller(soup) -> Optional[str]:
    """Read the selected new offer's seller, excluding all used-offer panels."""
    for selector in (
        "#sellerProfileTriggerId",
        "#merchantInfoFeature_feature_div a[href*='seller']",
        "#tabular-buybox a[href*='seller']",
    ):
        for element in soup.select(selector):
            if not _is_in_used_offer(element):
                seller = element.get_text(" ", strip=True)
                if seller:
                    return repair_mojibake(seller).strip()

    for selector in (
        "#merchantInfoFeature_feature_div",
        "#tabular-buybox",
        "#desktop_buybox",
        "#buybox",
    ):
        for element in soup.select(selector):
            if _is_in_used_offer(element):
                continue
            seller = _seller_name_from_text(element.get_text(" ", strip=True))
            if seller:
                return seller
    return None


def extract_verified_warehouse_offers_from_listing(html: str, source_url: str, soup=None) -> list[OfferResult]:
    """Read only explicit Amazon Depo second-hand offers from Amazon's offer list.

    The product's primary price is deliberately never reused here.  Amazon can
    show the normal price and a used offer on the same page, so the seller and
    price must come from one concrete used-offer row.
    """
    soup = soup or parse_product_page(html)
    title, _ = extract_jsonld_product(soup)
    title = title or extract_title(soup) or "Amazon ürünü"
    offers: list[OfferResult] = []
    seen_prices: set = set()
    containers = []
    seen = set()
    for selector in AMAZON_USED_OFFER_CONTAINER_SELECTORS:
        for container in soup.select(selector):
            # Identity, not bs4's structural equality (which compares whole subtrees and was slow).
            if id(container) not in seen:
                seen.add(id(container))
                containers.append(container)

    # An outer used accordion may enclose a more precise offer header: only the innermost rows are read.
    enclosing = {id(parent) for container in containers for parent in container.parents}
    for container in containers:
        # Never read one row's price together with another row's seller.
        if id(container) in enclosing:
            continue
        container_asin = str(container.get("data-csa-c-asin") or "")
        source_asin = extract_asin_from_url(source_url)
        if container_asin and source_asin and container_asin != source_asin:
            continue
        text = normalize_offer_text(container.get_text(" ", strip=True))
        # Both conditions are mandatory. A generic used-offer panel or another
        # merchant must never receive Hermes' DEPO label.
        if "amazon depo" not in text or not any(marker in text for marker in ("ikinci el", "kullanilmis", "used")):
            continue
        price = _offer_container_price(container)
        if price is None or price in seen_prices:
            continue
        seen_prices.add(price)
        offers.append(
            OfferResult(
                title=title,
                price=price,
                seller="Amazon Depo",
                url=source_url,
                is_warehouse=True,
                offer_id=_used_offer_listing_id(container),
            )
        )
    return offers


_OFFER_ID_FIELDS = "input[name='items[0.base][offerListingId]'], input[name='offerListingID']"


def _offer_listing_id(element) -> str:
    """Amazon's id of the exact offer, which its own add-to-cart form posts; empty when absent."""
    field = element.select_one(_OFFER_ID_FIELDS) if element is not None else None
    value = str(field.get("value") or "").strip() if field is not None else ""
    return value if re.fullmatch(r"[A-Za-z0-9%+/=_-]{16,800}", value) else ""


def _used_offer_listing_id(container) -> str:
    """A used row's id: its own form, or the form of the used-offer block enclosing its header."""
    for element in (container, *container.parents):
        if getattr(element, "name", None) is None:
            break
        offer_id = _offer_listing_id(element)
        if offer_id or element.get("id") in _USED_OFFER_IDS or "aod-offer" in (element.get("class") or []):
            return offer_id
    return ""


_TEXTLESS_TAGS = {"script", "style", "template", "noscript"}
_USED_OFFER_IDS = {"usedBuySection", "usedAccordionRow", "aod-offer", "aod-pinned-offer"}


def _skipped_here(element) -> bool:
    """One element's own hidden / used-offer / non-text marks (what the ancestor walks test at each level)."""
    if element.name in _TEXTLESS_TAGS:
        return True
    classes = set(element.get("class", []) or [])
    style = str(element.get("style", "")).casefold().replace(" ", "")
    return (element.get("aria-hidden") == "true" or "aok-hidden" in classes
            or "display:none" in style or "visibility:hidden" in style
            or str(element.get("id") or "") in _USED_OFFER_IDS
            or str(element.get("data-csa-c-slot-id") or "") == "usedAccordionRow"
            or "aod-offer" in classes or element.get("data-cy") == "aod-offer")


def _visible_new_offer_text(container) -> str:
    """Visible text of a container outside used offers, in one walk down the tree.

    Same text as checking every text node's ancestors one by one, which on a 1.3 MB page took
    over a second of the Pi's time per call.
    """
    if any(getattr(element, "name", None) and _skipped_here(element) for element in (container, *container.parents)):
        return ""
    parts = []
    stack = [iter(container.contents)]
    while stack:
        node = next(stack[-1], None)
        if node is None:
            stack.pop()
        elif isinstance(node, Tag):
            if not _skipped_here(node):
                stack.append(iter(node.contents))
        elif isinstance(node, NavigableString) and not isinstance(node, Comment):
            parts.append(str(node).strip())
    return " ".join(parts)


def raise_if_high_price(soup, source_url: str = "") -> None:
    """Treat the selected offer's high-price warning as stock absence by user policy."""
    containers = soup.select(", ".join(AMAZON_HIGH_PRICE_SELECTORS))
    selected = {id(container) for container in containers}
    # A nested container's text is part of its outer container's text; read each region once.
    for container in (item for item in containers if not any(id(parent) in selected for parent in item.parents)):
        if "normalden yuksek fiyat" in normalize_offer_text(_visible_new_offer_text(container)):
            raise OutOfStockHermesError(
                'Stokta yok kabul edildi; Amazon bu ürün için "Normalden yüksek fiyat" uyarısı gösteriyor.',
                product_title=extract_title(soup) or "Amazon ürünü",
                product_url=source_url,
            )


def selected_product_unavailable_reason(soup) -> str:
    """Require a selected-product availability signal, never whole-page text."""
    for node in soup.select("#availability, #availabilityInsideBuyBox_feature_div, #availability_feature_div, #outOfStock"):
        if _is_in_used_offer(node):
            continue
        text = normalize_offer_text(node.get_text(" ", strip=True))
        if any(marker in text for marker in (
            "su anda mevcut degil", "gecici olarak stokta yok", "stokta yok",
            "currently unavailable", "temporarily out of stock", "out of stock",
        )):
            return "Stokta yok; Amazon bu varyant için satın alınabilir yeni teklif göstermiyor."
    return ""


def extract_offers(html: str, source_url: str = "", soup=None, high_price_checked: bool = False) -> list[OfferResult]:
    """Extract normal and used offers separately when Amazon shows both on one page."""
    soup = soup or parse_product_page(html)
    if not high_price_checked:
        raise_if_high_price(soup, source_url)
    warehouse_offers = extract_verified_warehouse_offers_from_listing(html, source_url, soup=soup)
    _step("t_depo")
    primary_seller = extract_primary_seller(soup)
    _step("t_satıcı")
    # Amazon repeats corePrice IDs inside the USED accordion. Its form amount
    # and price must never become the selected new offer, even when active.
    for used_section in soup.select("#usedBuySection, #usedAccordionRow, [data-csa-c-slot-id='usedAccordionRow']"):
        used_section.decompose()
    _step("t_ikinci_el_sil")
    jsonld_title, jsonld_price = extract_jsonld_product(soup)
    title: Optional[str] = jsonld_title or extract_title(soup) or "Amazon ürünü"
    stock_quantity = extract_low_stock_quantity(soup=soup)
    _step("t_başlık_stok")
    offers: list[OfferResult] = []

    unavailable_reason = selected_product_unavailable_reason(soup)
    primary_price = None if unavailable_reason else _extract_visible_primary_price(soup)
    _step("t_fiyat")
    if primary_price is not None:
        offers.append(
            OfferResult(
                title=title,
                price=primary_price,
                seller=primary_seller,
                # A product page's main price always belongs to the selected
                # new offer. A separate second-hand row is added only after
                # its own price and Amazon Depo seller are verified below.
                is_warehouse=False,
                stock_quantity=stock_quantity,
                # Used sections are removed above, so the buy box form is the new offer's.
                offer_id=_offer_listing_id(soup.select_one("#addToCart")),
            )
        )

    offers.extend(warehouse_offers)
    if offers:
        return offers

    if unavailable_reason:
        raise OutOfStockHermesError(unavailable_reason, product_title=title, product_url=source_url)

    for price in (jsonld_price, extract_price_from_meta(soup)):
        if price is not None:
            return [
                OfferResult(
                    title=title,
                    price=price,
                    seller=primary_seller,
                    is_warehouse=False,
                    stock_quantity=stock_quantity,
                )
            ]

    if jsonld_title or extract_title(soup):
        raise PriceUnavailableHermesError("Amazon sayfasından fiyat bulunamadı; stok durumu doğrulanamadı.")
    raise HermesError("Amazon ürün sayfası tanınamadı; fiyat ayrıştırılamadı.")


def extract_offer(html: str, source_url: str = "") -> OfferResult:
    """Compatibility helper for callers that expect Amazon's primary offer only."""
    return extract_offers(html, source_url=source_url)[0]
