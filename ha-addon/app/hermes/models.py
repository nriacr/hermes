from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional

from .constants import DEFAULT_PRIORITY


@dataclass
class WatchRule:
    """One configured URL of a tracking card."""

    name: str
    site: str
    url: str
    target_price: Decimal
    minimum_price: Optional[Decimal] = None
    excluded_terms: List[str] = field(default_factory=list)
    size: str = ""
    # Chosen variant values per dimension ({"Renk": ["Siyah"]}); empty keeps every variant.
    variant_filter: Dict[str, List[str]] = field(default_factory=dict)
    # Night mode: no reads between these local times ("23:00", "07:00"); empty means always read.
    night_start: str = ""
    night_end: str = ""
    include_variations: bool = False
    priority: str = DEFAULT_PRIORITY
    official_seller_only: bool = False
    # Deal and stock notifications of this card arrive without sound.
    silent: bool = False
    # Togg test mode: a failed read moves the card to its next longer interval (state keeps the step).
    test_mode: bool = False
    notify_on_stock: bool = False
    smart_drop_percent: Optional[int] = None
    smart_low_90d: bool = False
    near_target_percent: Optional[int] = None
    archived: bool = False
    purchased_price: Optional[Decimal] = None
    return_guard_until: str = ""
    check_now_token: str = ""
    max_items_to_scan: int = 60
    active: bool = True
    # Shared by every URL in one configured tracking card.
    tracking_id: str = ""


@dataclass
class SearchResultItem:
    title: str
    url: str
    price: Decimal
    is_warehouse: bool = False
    stock_quantity: Optional[int] = None
    seller: Optional[str] = None
    offer_id: str = ""


@dataclass
class PriceSummaryRow:
    seller: str
    product_title: str
    product_url: str
    price: Decimal
    target_price: Decimal
    min_price: Decimal
    max_price: Decimal
    search_group: str = ""
    search_group_label: str = ""
    is_warehouse: bool = False
    tracking_id: str = ""
    priority: str = DEFAULT_PRIORITY
    price_checked_at: str = ""

    @property
    def difference(self) -> Decimal:
        return self.price - self.target_price


@dataclass
class StockSummaryRow:
    seller: str
    product_title: str
    product_url: str
    target_price: Decimal
    reason: str
    checked_at: str = ""


@dataclass
class OfferResult:
    title: str
    price: Decimal
    seller: Optional[str] = None
    url: Optional[str] = None
    is_warehouse: bool = False
    stock_quantity: Optional[int] = None
    # Set only on an offer a provider replays from memory: when it was really read (ISO, UTC).
    checked_at: Optional[str] = None
    source: str = ""
    currency: str = "TRY"
    conditions: str = ""
    # Amazon offerListingId of this exact offer, used only by the opt-in cart action.
    offer_id: str = ""
    # How the price was reached (list price, campaign, coupon), kept for later debugging.
    price_note: str = ""


@dataclass
class TelegramConfig:
    enabled: bool
    api_id: Optional[int]
    api_hash: str = field(repr=False)
    phone_number: str = field(repr=False)
    verification_code: str = field(repr=False)
    channels: List[str]
    keywords: List[str]
    exclude_keywords: List[str]
    saved_messages_enabled: bool = True
    bot_token: str = field(default="", repr=False)


@dataclass
class HermesConfig:
    interval_seconds: int
    request_timeout_seconds: int
    request_delay_min_seconds: int
    request_delay_max_seconds: int
    pushover_user_key: str = field(repr=False)
    pushover_api_token: str = field(repr=False)
    watches: List[WatchRule]
    telegram: TelegramConfig
    config_errors: List[str] = field(default_factory=list)
    quiet_hours_enabled: bool = False
    quiet_hours_start: str = "00:00"
    quiet_hours_end: str = "08:00"
    # One summary message a day at 09:00 (reads, errors, best deals).


@dataclass
class VariantPreview:
    """One variant read live for the settings page's link check."""

    label: str
    price: Optional[Decimal] = None
    in_stock: bool = True
    # Dimension values of this variant, e.g. {"Renk": "Siyah", "Beden": "M"}.
    attributes: Dict[str, str] = field(default_factory=dict)


@dataclass
class ProductPreview:
    """What a link check shows before a card is saved."""

    site: str
    title: str
    variants: List[VariantPreview] = field(default_factory=list)
    # Choice boxes: dimension name -> its values in page order.
    dimensions: Dict[str, List[str]] = field(default_factory=dict)
    # Values ticked before the user chooses (what the card watches when nothing is chosen).
    defaults: Dict[str, List[str]] = field(default_factory=dict)
