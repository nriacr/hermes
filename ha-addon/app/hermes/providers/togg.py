import json
import re
import threading
from decimal import Decimal
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

from ..constants import SITE_TOGG
from ..errors import HermesError, HttpStatusHermesError, OutOfStockHermesError
from ..models import OfferResult, ProductPreview, VariantPreview
from ..utils import normalize_offer_text
from .base import Provider, in_night_window

# The configurator page loads its model list from this public endpoint. A model that can be
# configured appears in the list; a model that is not on sale yet is simply absent.
TOGG_PRODUCTS_ENDPOINT = "https://bff.dfs.togg.cloud/smart-device-products/TUR/getSmartDeviceProducts/v1"
DEFAULT_COLLECTION_HANDLE = "t10x-configurator"
TOGG_PRODUCTS_URL = f"{TOGG_PRODUCTS_ENDPOINT}?collectionHandle={DEFAULT_COLLECTION_HANDLE}"
TOGG_ORIGIN = "https://configurator.togg.com.tr"
_COLLECTION_HANDLE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
_MODEL_CODE_RE = re.compile(r"\b(t\d+[a-z]{1,3})\b")
_CONFIGURATOR_PATH_RE = re.compile(r"([a-z0-9]+-configurator)")


def togg_headers() -> Dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
        "Origin": TOGG_ORIGIN,
        "Referer": TOGG_ORIGIN + "/",
    }


def parse_products(payload: str) -> List[dict]:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise HermesError("Togg ürün listesi okunamadı.") from exc
    products = data.get("products") if isinstance(data, dict) else None
    if not isinstance(products, list):
        raise HermesError("Togg ürün listesi beklenen biçimde gelmedi.")
    return [product for product in products if isinstance(product, dict) and str(product.get("name") or "").strip()]


def _decimal(raw: Any) -> Decimal | None:
    """The list carries plain JSON numbers (dot decimals), unlike the Turkish prices of a page."""
    try:
        value = Decimal(str(raw))
    except (ArithmeticError, ValueError):
        return None
    return value if value.is_finite() and value > 0 else None


def _sct_bracket_key(raw_rate: Any) -> str:
    if raw_rate in (None, ""):
        return ""
    try:
        rate = Decimal(str(raw_rate))
    except (ArithmeticError, ValueError):
        return f"sct_{raw_rate}"
    if rate.is_finite() and rate == rate.to_integral_value():
        return f"sct_{int(rate)}"
    return f"sct_{raw_rate}"


def product_price(product: dict) -> Decimal:
    """The tax-inclusive price in the model's own ÖTV bracket (as the page lists it); 0 when none is shown."""
    price = product.get("price")
    price = price if isinstance(price, dict) else {}
    variants = product.get("variants")
    first = variants[0] if isinstance(variants, list) and variants and isinstance(variants[0], dict) else {}
    brackets = {key: value.get("with_all_taxes") for key, value in price.items()
                if key.startswith("sct_") and isinstance(value, dict)}
    own = brackets.get(_sct_bracket_key(first.get("sct_rate")))
    candidates = [own] if own not in (None, "") else list(brackets.values())
    prices = [value for value in map(_decimal, candidates) if value is not None]
    return min(prices) if prices else Decimal(0)


def extract_offers(payload: str, model: str, source_url: str = "") -> List[OfferResult]:
    """The model's offer when the list shows it; a model missing from the list is a stock state."""
    wanted = normalize_offer_text(model)
    if not wanted:
        raise HermesError("Togg kartında model adı (name alanı) zorunlu, örneğin: T10X V2 RWD Uzun Menzil.")
    products = parse_products(payload)
    matches = [product for product in products if wanted in normalize_offer_text(product["name"])]
    if not matches:
        raise OutOfStockHermesError(f"Togg modeli listede yok: {model}", model, source_url)
    return [OfferResult(title=str(product["name"]).strip(), price=product_price(product), seller="Togg", url=source_url or None)
            for product in matches]


MODEL_DIMENSION = "Model"


def collection_handle_for(url: str, model_name: str = "") -> str:
    """Resolve the Togg configurator collection handle from the URL or model name."""
    parsed = urlparse(str(url or "").strip())
    query = parse_qs(parsed.query)
    for key in ("collectionHandle", "collection_handle", "model"):
        for raw in query.get(key, ()):
            candidate = str(raw or "").strip().casefold()
            if _MODEL_CODE_RE.fullmatch(candidate):
                return f"{candidate}-configurator"
            if _COLLECTION_HANDLE_RE.fullmatch(candidate):
                return candidate
    path = parsed.path.casefold()
    path_match = _CONFIGURATOR_PATH_RE.search(path)
    if path_match and _COLLECTION_HANDLE_RE.fullmatch(path_match.group(1)):
        return path_match.group(1)
    code_match = _MODEL_CODE_RE.search(path.replace("/", " ").replace("-", " "))
    if code_match:
        return f"{code_match.group(1)}-configurator"
    name_match = _MODEL_CODE_RE.search(normalize_offer_text(model_name))
    if name_match:
        return f"{name_match.group(1)}-configurator"
    return DEFAULT_COLLECTION_HANDLE


def products_url(collection_handle: str = DEFAULT_COLLECTION_HANDLE) -> str:
    handle = collection_handle if _COLLECTION_HANDLE_RE.fullmatch(str(collection_handle or "")) else DEFAULT_COLLECTION_HANDLE
    return f"{TOGG_PRODUCTS_ENDPOINT}?collectionHandle={handle}"


def fetch_products(session, timeout: int, collection_handle: str = DEFAULT_COLLECTION_HANDLE) -> str:
    target_url = products_url(collection_handle)
    response = session.get(target_url, headers=togg_headers(), timeout=timeout)
    if response.status_code >= 400:
        raise HttpStatusHermesError(response.status_code, target_url)
    return response.text


class ToggProvider(Provider):
    site = SITE_TOGG
    notifies_stock_return = True
    # The card names the watched model; the link check lists the models to choose from.
    card_options = ("model", "night_mode", "test_mode")
    allows_silent = False
    allows_smart_alerts = False

    def read_due(self, watch) -> bool:
        """Night mode pauses the card's reads between its two times."""
        return not in_night_window(watch)

    def __init__(self) -> None:
        self.payloads: Dict[str, str] = {}
        self._payload_lock = threading.Lock()

    def begin_cycle(self) -> None:
        with self._payload_lock:
            self.payloads.clear()

    def _products_payload(self, ctx: Any, collection_handle: str = DEFAULT_COLLECTION_HANDLE) -> str:
        """One request per collection handle per cycle serves every Togg card."""
        with self._payload_lock:
            if collection_handle not in self.payloads:
                self.payloads[collection_handle] = fetch_products(ctx.session, ctx.timeout, collection_handle)
            return self.payloads[collection_handle]

    def inspect(self, url, ctx):
        handle = collection_handle_for(url)
        products = parse_products(fetch_products(ctx.session, ctx.timeout, handle))
        names = [str(product["name"]).strip() for product in products]
        variants = [VariantPreview(name, product_price(product) or None, True, {MODEL_DIMENSION: name})
                    for name, product in zip(names, products)]
        title = "Togg" if handle == DEFAULT_COLLECTION_HANDLE else f"Togg {handle.removesuffix('-configurator').upper()}"
        return ProductPreview(self.site, title, variants, {MODEL_DIMENSION: names})

    def read(self, watch, ctx, outcome):
        handle = collection_handle_for(watch.url, watch.name)
        return extract_offers(self._products_payload(ctx, handle), watch.name, source_url=watch.url)
