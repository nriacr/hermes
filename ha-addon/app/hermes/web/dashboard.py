"""The Özet Tablo home screen: deal cards, price tiles with history, stock list, Telegram and errors."""

import re
import sqlite3
import threading
import time
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from html import escape
from operator import itemgetter
from statistics import median
from typing import Any, Dict, List, Optional, Tuple

from ..config import read_options, watch_urls
from ..constants import (
    APP_VERSION,
    DATABASE_PATH,
    PRIORITY_DESCRIPTIONS,
    PRIORITY_LABELS,
    STATE_PATH,
    SUMMARY_PATH,
    TELEGRAM_STATUS_PATH,
    normalize_priority,
)
from ..logging_utils import log
from ..storage import load_json
from ..diagnostics import Diagnostics
from ..utils import PROCESS_STARTED_AT, format_tl, is_search_url, parse_bool, parse_iso_datetime, repair_mojibake, safe_http_url, site_label
from .opportunities import history_pane
from .pages import link, render_notice, render_page, site_avatar, site_theme_class
from ..pricestats import MIN_HISTORY_DAYS, WINDOW_DAYS, window_stats
from .pricechart import SPOT_SIZE, load_histories, load_targets, ranged_chart, offer_index, sparkline, with_current

# -- formatting ---------------------------------------------------------------------


def parse_turkish_money(value) -> Optional[Decimal]:
    text = str(value or "").strip().replace("TL", "").replace(" ", "")
    text = text.replace("+", "").replace(".", "").replace(",", ".")
    if not text or text == "-":
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def display_tl(value, signed: bool = False) -> str:
    """Whole Turkish lira, e.g. `1.500 TL`; kuruş are never displayed."""
    text = str(value or "").strip()
    amount = parse_turkish_money(text)
    if amount is None:
        return text or "-"
    sign = ("-" if amount < 0 or text.startswith("-") else "+") if signed else ""
    whole_lira = abs(amount).quantize(Decimal("1"), rounding=ROUND_DOWN)
    return f"{sign}{whole_lira:,} TL".replace(",", ".")


def _parse_local_time(value):
    raw = str(value or "").strip()
    try:
        return datetime.strptime(raw, "%Y-%m-%d %H:%M:%S").astimezone()
    except ValueError:
        return parse_iso_datetime(raw)


def relative_time_text(value) -> str:
    parsed = _parse_local_time(value)
    if not parsed:
        return "-"
    elapsed = max(0, int((datetime.now().astimezone() - parsed.astimezone()).total_seconds()))
    if elapsed < 60:
        return "az önce" if elapsed < 10 else f"{elapsed} sn önce"
    minutes = elapsed // 60
    if minutes < 60:
        return f"{minutes} dk önce"
    hours = minutes // 60
    return f"{hours} sa önce" if hours < 24 else f"{hours // 24} gün önce"


def elapsed_text(seconds: int) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} sn önce"
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} dk {rest} sn önce"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} sa {minutes} dk önce" if hours < 24 else f"{hours // 24} gün önce"


def live_ago_html(value) -> str:
    parsed = _parse_local_time(value)
    if not parsed:
        return "<b>-</b>"
    elapsed = int((datetime.now().astimezone() - parsed.astimezone()).total_seconds())
    return f"<b data-ago='{int(parsed.timestamp())}'>{escape(elapsed_text(elapsed))}</b>"


def duration_text(seconds_value, fallback="-") -> str:
    if seconds_value in (None, ""):
        return str(fallback or "-")
    try:
        total_seconds = max(0, int(round(float(seconds_value))))
    except (TypeError, ValueError):
        return str(fallback or "-")
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes} dk {seconds} sn" if minutes else f"{seconds} sn"


def is_target_hit(row: Dict[str, Any]) -> bool:
    explicit = row.get("is_target_hit")
    if isinstance(explicit, bool):
        return explicit
    price, target = parse_turkish_money(row.get("price")), parse_turkish_money(row.get("target"))
    if price is not None and target is not None:
        return price <= target
    difference = parse_turkish_money(row.get("difference"))
    return difference is not None and difference <= 0


# -- offers ---------------------------------------------------------------------------

STOCK_SUFFIX = re.compile(r"\s*\(Stok\s+(\d+)\)\s*$", re.IGNORECASE)
VARIANT_SPLIT = re.compile(r"\s*[,/;]\s*")
MAX_VARIANT_TAGS = 3
NEW_DAYS = 3  # a watch without any price change counts as "yeni" this long after its first record
MOVER_TITLES = {"fall": "Düşüştekiler", "rise": "Yükseliştekiler"}
MOVER_RECENT_DAYS = 3
MOVER_BASELINE_DAYS = 7
MOVER_MIN_CHANGE = Decimal("0.5")
MOVER_COUNT = 3  # biggest falls, then biggest rises, open the watch list (one row each)


def priority_dot(priority) -> str:
    """Shared interval mark: red (1 minute) through orange/yellow to green (12 hours)."""
    key = normalize_priority(priority)
    text = escape(PRIORITY_DESCRIPTIONS[key], quote=True)
    return f'<i class="priority-dot priority-{key}" title="{text}" aria-label="{text}"></i>'


@dataclass
class Offer:
    """One published price row with what the home screen shows about it."""
    row: Dict[str, Any]
    seller: str
    title: str
    stock: str
    site: str
    price: Decimal
    target: Decimal
    low: Decimal
    high: Decimal
    hit: bool
    warehouse: bool
    checked_at: str
    points: list = field(default_factory=list)
    target_points: list = field(default_factory=list)  # recorded target changes of the card, oldest first
    partner_points: list = field(default_factory=list)  # the same product's other offer (Depo <-> new or other store)
    partner_names: Tuple[str, str] = ("Yeni", "Depo")
    partner_color: Optional[str] = None
    smart_threshold: Optional[float] = None

    @property
    def gap_share(self) -> Decimal:
        """How far above (or below, negative) the target the price is, as a share of the target."""
        return (self.price - self.target) / self.target if self.target else Decimal("0")


def build_offers(rows: List[Dict[str, Any]], state: Dict[str, Any]) -> List[Offer]:
    with _stage("geçmiş"):
        histories = load_histories(DATABASE_PATH, offer_index(state), rows)
        target_lines = load_targets(DATABASE_PATH, rows)
    offers = []
    for row, points, target_line in zip(rows, histories, target_lines, strict=False):
        price = parse_turkish_money(row.get("price"))
        if price is None:
            continue
        target = parse_turkish_money(row.get("target")) or Decimal("0")
        seller = repair_mojibake(row.get("seller") or "-")
        full_title = repair_mojibake(row.get("product_title") or "-").strip() or "-"
        stock = STOCK_SUFFIX.search(full_title)
        checked_at = str(row.get("price_checked_at") or "")
        moment = _parse_local_time(checked_at) or datetime.now().astimezone()
        offers.append(Offer(
            row=row, seller=seller, title=STOCK_SUFFIX.sub("", full_title) or full_title, stock=stock.group(1) if stock else "",
            site=site_theme_class(seller), price=price, target=target,
            low=parse_turkish_money(row.get("min_price")) or price, high=parse_turkish_money(row.get("max_price")) or price,
            hit=is_target_hit(row), warehouse=parse_bool(row.get("is_warehouse"), default=False), checked_at=checked_at,
            points=with_current(points, price, moment), target_points=target_line,
        ))
    _pair_partners(offers)
    return offers


SITE_HEX_COLORS = {
    "site-amazon": "#f0be86",
    "site-hepsiburada": "#ff6000",
    "site-trendyol": "#f27a1a",
    "site-network": "#c9ccd6",
    "site-beymenclub": "#d4b896",
    "site-zara": "#ffffff",
    "site-hm": "#e50010",
    "site-togg": "#00b5e2",
    "site-ikea": "#ffdb00",
    "site-mediamarkt": "#df0000",
}


def _pair_partners(offers: List[Offer]) -> None:
    """Link each offer to the same product's Depo counterpart or a sibling store on the same card."""
    by_identity: Dict[tuple, Dict[bool, Offer]] = {}
    by_card: Dict[str, List[Offer]] = {}
    for offer in offers:
        identity = (str(offer.row.get("product_url") or ""), str(offer.row.get("tracking_id") or ""))
        if identity[0]:
            by_identity.setdefault(identity, {}).setdefault(offer.warehouse, offer)
        tid = str(offer.row.get("tracking_id") or "").strip()
        if tid:
            by_card.setdefault(tid, []).append(offer)
    for pair in by_identity.values():
        if len(pair) == 2:
            pair[True].partner_points, pair[False].partner_points = pair[False].points, pair[True].points
            pair[True].partner_names = ("Depo", "Yeni")
            pair[False].partner_names = ("Yeni", "Depo")
    for card_offers in by_card.values():
        for offer in card_offers:
            if offer.partner_points:
                continue
            sibling = next(
                (other for other in card_offers if other is not offer and other.site != offer.site and other.points),
                None,
            )
            if sibling is not None:
                offer.partner_points = sibling.points
                offer.partner_names = (offer.seller, sibling.seller)
                offer.partner_color = SITE_HEX_COLORS.get(sibling.site, "#ffd35c")


def variant_labels(titles: List[str]) -> List[List[str]]:
    """What differs between the results of one watch (storage, color), so equal-looking tiles can be told apart."""
    segments = [[part for part in VARIANT_SPLIT.split(title) if part] for title in titles]
    common = [part for part in segments[0] if all(part in other for other in segments)] if segments else []
    if not common:  # nothing in common: a tag would only repeat the whole title
        return [[] for _ in titles]
    return [[part for part in parts if part not in common][:MAX_VARIANT_TAGS] for parts in segments]


def lira(value: Decimal) -> str:
    return format_tl(value, with_currency=True)


def price_parts(value: Decimal) -> str:
    return f"{format_tl(value)}<small>TL</small>"


def percent_text(value: float | Decimal) -> str:
    return f"{abs(value):.1f}".replace(".", ",")


def change_chip(offer: Offer) -> str:
    """Price movement since the first recorded point: lower is good (green), higher is red."""
    if len(offer.points) < 2:
        fresh = offer.points and datetime.now().astimezone() - offer.points[0][0] <= timedelta(days=NEW_DAYS)
        return f"<span class='ov-chg flat'>{'yeni' if fresh else 'sabit'}</span>"
    first = offer.points[0][1]
    change = (float(offer.price) - first) / first * 100 if first else 0.0
    if abs(change) < 0.05:
        return "<span class='ov-chg flat'>sabit</span>"
    direction, symbol = ("up", "▲") if change > 0 else ("down", "▼")
    since = escape(offer.points[0][0].strftime("%d.%m.%Y"), quote=True)
    return f"<span class='ov-chg {direction}' title='İlk kayıtlı fiyata göre ({since})'>{symbol} %{percent_text(change)}</span>"


def sustained_price_change(offer: Offer, now: datetime) -> Optional[Decimal]:
    """Compare adjacent windows of daily prices, with a check against the latest price."""
    daily = []
    for day in range(MOVER_BASELINE_DAYS + MOVER_RECENT_DAYS - 1, 0, -1):
        moment = now - timedelta(days=day)
        index = bisect_right(offer.points, moment, key=itemgetter(0))
        if not index:
            return None
        daily.append(Decimal(str(offer.points[index - 1][1])))
    daily.append(offer.price)

    baseline = median(daily[:MOVER_BASELINE_DAYS])
    if baseline <= 0:
        return None
    recent = median(daily[MOVER_BASELINE_DAYS:])
    change = (recent - baseline) * 100 / baseline
    latest_change = (offer.price - baseline) * 100 / baseline
    if abs(change) < MOVER_MIN_CHANGE or abs(latest_change) < MOVER_MIN_CHANGE or change * latest_change <= 0:
        return None
    return change


def mover_change_chip(change: Decimal) -> str:
    direction, symbol = ("up", "▲") if change > 0 else ("down", "▼")
    title = "Son 3 günün ortanca fiyatı, önceki 7 güne göre"
    return f"<span class='ov-chg {direction}' title='{title}'>{symbol} %{percent_text(change)}</span>"


def _mover_card_key(offer: Offer) -> str:
    row = getattr(offer, "row", None)
    if isinstance(row, dict):
        return str(row.get("tracking_id") or row.get("search_group") or row.get("product_url") or id(offer))
    return str(id(offer))


def _unique_card_movers(items: List[Tuple[Offer, Decimal]]) -> List[Tuple[Offer, Decimal]]:
    seen = set()
    unique = []
    for offer, change in items:
        key = _mover_card_key(offer)
        if key in seen:
            continue
        seen.add(key)
        unique.append((offer, change))
    return unique


def mover_columns(offers: List[Offer]) -> List[Tuple[str, List[Tuple[Offer, Decimal]]]]:
    """The largest percentage changes first, by direction, at most one representative per watch card."""
    now = datetime.now().astimezone()
    falls, rises = [], []
    for offer in offers:
        change = sustained_price_change(offer, now)
        if change is not None:
            (falls if change < 0 else rises).append((offer, change))
    falls.sort(key=itemgetter(1))
    rises.sort(key=itemgetter(1), reverse=True)
    return [("fall", _unique_card_movers(falls)), ("rise", _unique_card_movers(rises))]


def average_chip(offer: Offer) -> str:
    """How far today's price sits from the recent average ("is this really a discount?")."""
    stats = window_stats(offer.points, _parse_local_time(offer.checked_at) or datetime.now().astimezone())
    if not stats or stats.days < MIN_HISTORY_DAYS or not stats.average:
        return ""
    share = (float(offer.price) - stats.average) / stats.average * 100
    days = min(WINDOW_DAYS, int(stats.days))
    if abs(share) < 1:
        return f"<span class='ov-chg flat'>{days} gün ortalamasında</span>"
    direction, word = ("down", "altında") if share < 0 else ("up", "üstünde")
    low = " · dip" if float(offer.price) <= stats.low else ""
    return f"<span class='ov-chg {direction}'>{days} gün ortalamasının %{percent_text(abs(share))} {word}{low}</span>"


def ago_html(value: str) -> str:
    return f"<span class='ov-ago'>{escape(relative_time_text(value))}</span>"


def site_dot(offer: Offer) -> str:
    depo = "<span class='ov-depo'>DEPO</span>" if offer.warehouse else ""
    return f"<span class='ov-site'>{escape(offer.seller)}</span>{depo}"


def detail_html(offer: Offer, *, base: str = ".", pin_unlocked: bool = False, csrf: str = "") -> str:
    """Everything known about one offer; shown in the sheet that opens when its card is tapped."""
    proximity = max(0, min(100, int(offer.target / offer.price * 100))) if offer.price else 0
    gap = abs(offer.price - offer.target)
    if offer.hit:
        gap_chip = ("<span class='ov-chg down'>hedef fiyatta</span>" if gap == 0
                    else f"<span class='ov-chg down'>hedefin {escape(lira(gap))} altında</span>")
    else:
        gap_chip = f"<span class='ov-chg flat'>hedefe {escape(lira(gap))} var</span>"
    facts = [("En düşük", lira(offer.low)), ("En yüksek", lira(offer.high)), ("Satıcı", offer.seller)]
    if offer.stock:
        facts.append(("Stok", f"{offer.stock} adet"))
    cells = "".join(f"<div class='ov-fact'><span>{escape(label)}</span><b>{escape(text)}</b></div>" for label, text in facts)
    if not offer.warehouse:
        interval = PRIORITY_LABELS[normalize_priority(offer.row.get("priority"))]
        cells += f"<div class='ov-fact'><span>Tarama sıklığı</span><b>{priority_dot(offer.row.get('priority'))}{escape(interval)}</b></div>"
    now_dt = _parse_local_time(offer.checked_at) or datetime.now().astimezone()
    stats = window_stats(offer.points, now_dt)
    avg_90d = stats.average if stats and stats.days >= MIN_HISTORY_DAYS and stats.average > 0 else None
    all_time_low = min(offer.points, key=lambda p: p[1]) if len(offer.points) > 1 else None
    if stats and stats.days >= MIN_HISTORY_DAYS:
        days = min(WINDOW_DAYS, int(stats.days))
        cells += (f"<div class='ov-fact'><span>Son {days} gün en düşük</span><b>{lira(Decimal(str(round(stats.low))))}</b></div>"
                  f"<div class='ov-fact'><span>Son {days} gün ortalaması</span><b>{lira(Decimal(str(round(stats.average))))}</b></div>")
    if offer.partner_points:
        other_last = offer.partner_points[-1][1]
        cheaper = offer.partner_names[0] if float(offer.price) <= other_last else offer.partner_names[1]
        cells += f"<div class='ov-fact'><span>En ucuz</span><b>{escape(cheaper)}</b></div>"
    cells += f"<div class='ov-fact'><span>Son güncelleme</span><b>{escape(relative_time_text(offer.checked_at))}</b></div>"
    if len(offer.points) > 1:
        cells += (f"<div class='ov-fact'><span>İlk kayıtlı fiyat</span><b>{lira(Decimal(str(offer.points[0][1])))}</b></div>"
                  f"<div class='ov-fact'><span>Takip başlangıcı</span><b>{offer.points[0][0].strftime('%d.%m.%Y')}</b></div>")
    chart = (ranged_chart(offer.points, float(offer.target), now_dt,
                          offer.partner_points, offer.partner_names, offer.target_points,
                          avg_90d=avg_90d, all_time_low=all_time_low,
                          smart_threshold=offer.smart_threshold, partner_color=offer.partner_color)
             if offer.points
             else "")
    product_url = safe_http_url(offer.row.get("product_url"))
    link_html = (f"<a class='ov-d-link' href='{escape(product_url, quote=True)}' target='_blank' rel='noopener noreferrer'>Ürüne git →</a>"
                 if product_url else "")
    depo = "<span class='ov-depo'>DEPO</span>" if offer.warehouse else ""
    tracking_id = str(offer.row.get("tracking_id") or "").strip()
    pin_actions = ""
    if pin_unlocked and tracking_id:
        check_url = escape(link(base, "settings/check-card"), quote=True)
        settings_url = escape(link(base, "settings") + f"#card-{tracking_id}", quote=True)
        pin_actions = (
            "<div class='ov-sheet-actions'>"
            f"<button type='button' class='button secondary' data-detail-check-now='{escape(tracking_id, quote=True)}' "
            f"data-check-url='{check_url}' data-csrf='{escape(csrf, quote=True)}'>Şimdi kontrol et</button>"
            f"<a class='button secondary' href='{settings_url}'>Ayarlarda aç</a>"
            "<span class='ov-detail-status' data-detail-status></span>"
            "</div>"
        )
    return (
        f"<div class='ov-d-top'>{site_avatar(offer.seller, offer.site)}<h3>{escape(offer.title)}{depo}</h3>{link_html}"
        "<button type='button' class='ov-x' data-close aria-label='Kapat'>×</button></div>"
        f"<div class='ov-d-price'><b>{price_parts(offer.price)}</b>{change_chip(offer)}{gap_chip}{average_chip(offer)}</div>"
        f"<div class='ov-meter'><div class='ov-meter-track'><div class='ov-meter-fill' style='width:{proximity}%'></div></div>"
        f"<p><span>Hedef {lira(offer.target)}</span><span>%{proximity} yakınlık</span></p></div>"
        f"<div class='ov-facts'>{cells}</div><div class='ov-chartbox'>{chart}</div>{pin_actions}"
    )


def card_attributes(offer: Offer) -> str:
    return f"data-open tabindex='0' role='button' aria-label='{escape(offer.title, quote=True)}'"


def render_deal(offer: Offer, *, base: str = ".", pin_unlocked: bool = False, csrf: str = "") -> str:
    share = float(-offer.gap_share * 100)
    off_text = "hedef fiyatta" if offer.price == offer.target else "hedefin altında"
    off_value = "0" if offer.price == offer.target else percent_text(share)
    off_prefix = "" if offer.price == offer.target else "−%"
    return (
        f"<article class='ov-deal {offer.site}{' ov-deal-depo' if offer.warehouse else ''}' {card_attributes(offer)}>"
        f"<div class='ov-deal-top'><span class='ov-deal-who'>{site_dot(offer)}</span>{ago_html(offer.checked_at)}</div>"
        f"<h3 title='{escape(offer.title, quote=True)}'>{escape(offer.title)}</h3>"
        f"<div class='ov-deal-foot'><div class='ov-price'>{price_parts(offer.price)}</div>"
        f"<div class='ov-deal-side'>{sparkline(offer.points, SPOT_SIZE)}"
        f"<div class='ov-off'>{off_prefix}{off_value}<small>{off_text}</small></div></div></div>"
        f"<div class='ov-detail' hidden>{detail_html(offer, base=base, pin_unlocked=pin_unlocked, csrf=csrf)}</div></article>"
    )


def render_tile(offer: Offer, tags: Optional[List[str]] = None, index: int = 0, key: str = "", hidden: bool = False,
                movement: Optional[Decimal] = None, *, base: str = ".", pin_unlocked: bool = False, csrf: str = "") -> str:
    """One watch card; a mover card (columns above the list) borrows the sheet of its list card instead of repeating it."""
    depo = "<span class='ov-depo'>DEPO</span>" if offer.warehouse else ""
    tag_html = f"<div class='ov-vars'>{depo}{''.join(f'<em>{escape(tag)}</em>' for tag in tags or [])}</div>" if tags or depo else ""
    mover = ("fall" if movement < 0 else "rise") if movement is not None else ""
    classes = f"ov-tile {offer.site}{' ov-tile-depo' if offer.warehouse else ''}{' ov-mv' if mover else ''}"
    first_price = offer.points[0][1] if offer.points else float(offer.price)
    drop_pct = ((first_price - float(offer.price)) / first_price * 100) if first_price > 0 else 0.0
    extra = (
        (f" data-k='{key}'" if key else "")
        + (f" data-mv='{mover}'" if mover else "")
        + f" data-gap='{float(offer.gap_share):.4f}' data-drop='{drop_pct:.2f}' data-order='{index}'"
        + (" hidden" if hidden else "")
    )
    return (
        f"<article class='{classes}' data-site='{offer.site}'{extra} style='--n:{index}' {card_attributes(offer)}>"
        f"{site_avatar(offer.seller, offer.site)}"
        f"<div class='ov-tx'><h4 title='{escape(offer.title, quote=True)}'>{escape(offer.title)}</h4>{tag_html}"
        f"<div class='ov-price'>{price_parts(offer.price)}</div></div>"
        f"<div class='ov-side'>{sparkline(offer.points)}{mover_change_chip(movement) if movement is not None else change_chip(offer)}{ago_html(offer.checked_at)}</div>"
        + ("" if mover else f"<div class='ov-detail' hidden>{detail_html(offer, base=base, pin_unlocked=pin_unlocked, csrf=csrf)}</div>") + "</article>"
    )


def group_offers(offers: List[Offer]):
    """Single results first (closest to target first); a watch with several results gets its own section."""
    grouped: Dict[str, Dict[str, Any]] = {}
    singles = []
    for offer in offers:
        key = str(offer.row.get("search_group") or "").strip()
        if not key:
            singles.append(offer)
            continue
        group = grouped.setdefault(key, {"label": str(offer.row.get("search_group_label") or "").strip(), "offers": []})
        group["offers"].append(offer)
    sections = []
    for group in grouped.values():
        if len(group["offers"]) < 2:
            singles.extend(group["offers"])
            continue
        group["offers"].sort(key=lambda item: item.gap_share)
        sections.append((group["label"] or "Arama sonuçları", group["offers"]))
    singles.sort(key=lambda item: item.gap_share)
    sections.sort(key=lambda item: item[1][0].gap_share)
    return singles, sections


def render_watch_pane(offers: List[Offer], *, base: str = ".", pin_unlocked: bool = False, csrf: str = "") -> str:
    seen_sites: Dict[str, str] = {}
    for offer in offers:
        seen_sites.setdefault(offer.site, offer.seller)
    sites = sorted(seen_sites.items(), key=lambda item: item[1].casefold())
    chips = ("<div class='ov-filters'><button type='button' class='ov-chip' data-filter='all' aria-pressed='true'>Tümü</button>"
             + "".join(f"<button type='button' class='ov-chip {site}' data-filter='{site}' aria-pressed='false'><i></i>{escape(name)}</button>"
                       for site, name in sites) + "</div>")
    tools = (
        "<div class='ov-tools-row'>"
        "<input type='search' class='ov-search' data-watch-search placeholder='Ürün ara...' aria-label='Takipteki üründe ara' autocomplete='off'>"
        "<div class='ov-sort-group' role='group' aria-label='Sıralama'>"
        "<button type='button' class='ov-sort-btn' data-watch-sort='closest' aria-pressed='true'>Hedefe en yakın</button>"
        "<button type='button' class='ov-sort-btn' data-watch-sort='drop' aria-pressed='false'>En çok düşen</button>"
        "</div></div>"
    )
    if not offers:
        return chips + "<p class='ov-empty'>Yok.</p>"
    keys = {id(offer): f"o{number}" for number, offer in enumerate(offers)}
    columns = mover_columns(offers)
    used = {id(offer) for _, members in columns for offer, _ in members[:MOVER_COUNT]}
    # The list opens with a row of the biggest falls and a row of the biggest rises; every candidate is kept
    # (hidden) so a site filter can pick its own without a reload. Those cards leave the list below.
    movers = ""
    for kind, members in columns:
        cards = "".join(render_tile(offer, None, number, keys[id(offer)], number >= MOVER_COUNT, movement=change,
                                    base=base, pin_unlocked=pin_unlocked, csrf=csrf)
                        for number, (offer, change) in enumerate(members))
        # The heading sits in the top edge of a thin frame around its row of cards.
        movers += (f"<fieldset class='ov-mv-box' data-mv-head='{kind}'{'' if members else ' hidden'}>"
                   f"<legend class='ov-sec'>{MOVER_TITLES[kind]}</legend><div class='ov-tiles ov-list'>{cards}</div></fieldset>")
    singles, sections = group_offers(offers)

    def tile(offer, tag, number):
        return render_tile(offer, tag, number, keys[id(offer)], id(offer) in used,
                           base=base, pin_unlocked=pin_unlocked, csrf=csrf)

    first = movers + "".join(tile(offer, None, number) for number, offer in enumerate(singles))
    body = f"<div class='ov-tiles ov-list'>{first}</div>" if first else ""
    for group_index, (label, members) in enumerate(sections):
        tags = variant_labels([member.title for member in members])
        hidden = "" if any(id(member) not in used for member in members) else " hidden"
        body += (f"<section class='ov-group'{hidden} data-group-order='{group_index}'><h3 class='ov-group-head {members[0].site}'><i></i><b title='{escape(label, quote=True)}'>{escape(label)}</b>"
                 f"<span>{len(members)} sonuç</span></h3><div class='ov-tiles ov-list'>"
                 f"{''.join(tile(member, tag, number) for number, (member, tag) in enumerate(zip(members, tags, strict=False)))}</div></section>")
    return chips + tools + body


def render_stock_pane(rows: List[Dict[str, Any]], state: Optional[Dict[str, Any]] = None,
                      options: Optional[Dict[str, Any]] = None) -> str:
    if not rows:
        return "<p class='ov-empty'>Yok.</p>"
    last_prices: Dict[str, Decimal] = {}
    if isinstance(state, dict):
        for key, entry in state.items():
            if key == "_meta" or not isinstance(entry, dict):
                continue
            url_key = str(entry.get("url") or "").strip()
            price_val = parse_turkish_money(entry.get("last_price"))
            if url_key and price_val is not None:
                last_prices[url_key] = price_val
    stock_alert_urls = set()
    if isinstance(options, dict):
        for card in options.get("takip_edilenler") or []:
            if isinstance(card, dict) and parse_bool(card.get("notify_on_stock"), default=False):
                for url_item in watch_urls(card):
                    stock_alert_urls.add(url_item)
    items = []
    for row in sorted(rows, key=lambda item: (repair_mojibake(str(item.get("seller") or "")).casefold(),
                                              repair_mojibake(str(item.get("product_title") or "")).casefold())):
        seller = repair_mojibake(row.get("seller") or "-")
        title = repair_mojibake(row.get("product_title") or "-").strip() or "-"
        raw_url = str(row.get("product_url") or "").strip()
        url = safe_http_url(raw_url)
        name = (f"<a href='{escape(url, quote=True)}' target='_blank' rel='noopener noreferrer'>{escape(title)}</a>" if url else escape(title))
        last_known = last_prices.get(raw_url)
        last_html = f" · son {escape(lira(last_known))}" if last_known is not None else ""
        bell_html = " <span class='ov-stock-bell'>🔔 Stok alarmı</span>" if raw_url in stock_alert_urls else ""
        items.append(
            f"<li class='ov-row {site_theme_class(seller)}'>{site_avatar(seller)}"
            f"<div class='ov-tx'><h4>{name}</h4><span>{escape(seller)} · {escape(repair_mojibake(row.get('reason') or 'Stokta yok'))} · hedef "
            f"{escape(display_tl(row.get('target', '-')))}{last_html}{bell_html}</span></div>{ago_html(row.get('checked_at'))}</li>")
    return f"<ul class='ov-rows'>{''.join(items)}</ul>"


def render_telegram_pane(status: Dict[str, Any], options: Optional[Dict[str, Any]] = None) -> str:
    items = status.get("recent_notifications") if isinstance(status.get("recent_notifications"), list) else []
    status_line = ""
    if isinstance(options, dict) and options:
        enabled = parse_bool(options.get("telegram_enabled"), default=False)
        ch_count = len(options.get("channels") or []) if isinstance(options.get("channels"), list) else 0
        kw_count = len(options.get("keywords") or []) if isinstance(options.get("keywords"), list) else 0
        state_text = f"Aktif · {ch_count} kanal · {kw_count} kelime" if enabled else "Kapalı"
        status_line = f"<div class='ov-tg-status'><span>Telegram bağlantısı: <b>{escape(state_text)}</b></span><span>Son {min(15, len(items))} eşleşme</span></div>"
    rows = []
    for item in items[:15]:
        if not isinstance(item, dict):
            continue
        keyword = escape(str(item.get("keyword") or "-"))
        url = safe_http_url(item.get("url"))
        title = (f"<a href='{escape(url, quote=True)}' target='_blank' rel='noopener noreferrer'>{keyword}</a>" if url else keyword)
        rows.append(f"<li class='ov-row'><div class='ov-tx'><h4>{title}</h4>"
                    f"<span>{escape(str(item.get('channel') or '-'))} · {escape(str(item.get('created_at') or '-'))}</span>"
                    f"<p>{escape(str(item.get('message') or ''))}</p></div></li>")
    return status_line + (f"<ul class='ov-rows'>{''.join(rows)}</ul>" if rows else "<p class='ov-empty'>Yok.</p>")


def short_product_name(title, variant="") -> str:
    text = repair_mojibake(title or "Ürün adı alınamadı").strip()
    text = re.sub(r"^(?:Amazon|Hepsiburada|Network|Ürün kontrolü):\s*", "", text, flags=re.I)
    text = re.split(r"[:;]|, (?=[A-ZÇĞİÖŞÜ])", text, maxsplit=1)[0]
    text = re.sub(r"^Apple\s+(?=iPhone)", "", text)
    for part in re.split(r"[,/;]", str(variant)):
        if part.strip():
            text = re.sub(re.escape(part.strip()), "", text, flags=re.I)
    text = re.sub(r"\bRengi\b", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ,/-")
    return text[:44].rsplit(" ", 1)[0] + "…" if len(text) > 44 else text


def short_error_reason(message) -> str:
    text = str(message).casefold()
    if "captcha" in text:
        return "Bot koruması"
    http = re.search(r"(?:http[ _:]*)?(50[0-9]|429)\b", text)
    if http:
        return "HTTP " + http.group(1)
    if "fiyat" in text and any(word in text for word in ("belirsiz", "okunamad", "bulunamad", "yok")):
        return "Fiyat belirsiz"
    if "stok" in text and any(word in text for word in ("belirsiz", "doğrulanamad")):
        return "Stok belirsiz"
    if "timeout" in text or "zaman aş" in text or "timed out" in text:
        return "Zaman aşımı"
    if any(word in text for word in ("bağlantı", "connection", "dns", "networkerror")):
        return "Bağlantı hatası"
    return "Okuma hatası"


def compact_error_row(detail) -> str:
    variant = str(detail.get("variant") or "")
    if not variant and str(detail.get("meta") or "").startswith("Varyant: "):
        variant = detail["meta"][9:].split(" · ")[0]
    variant = variant.replace(" Rengi", "")
    name = short_product_name(detail.get("title"), variant)
    url = str(detail.get("url") or "")
    open_link = (f"<a href='{escape(url, quote=True)}' target='_blank' rel='noopener noreferrer' aria-label='Ürün linki'>↗</a>"
                 if url.startswith(("https://", "http://")) else "")
    variant_html = f"<span class='problem-variant'>{escape(variant)}</span>" if variant else ""
    return (f"<li class='problem-row'><strong>{escape(name)}</strong>{variant_html}"
            f"<em>{escape(short_error_reason(detail.get('message')))}</em>{open_link}</li>")


def render_errors(errors: List[Dict[str, Any]]) -> str:
    if not errors:
        return "<div class='ov-ok'>✓ Şu anda açık sorun yok</div>"
    return (f"<section class='ov-errors'><h2 class='ov-sec'>Açık sorunlar <small>{len(errors)}</small></h2>"
            f"<ul>{''.join(compact_error_row(detail) for detail in errors)}</ul></section>")


def render_summary(payload: Dict[str, Any], state: Dict[str, Any], telegram_status: Dict[str, Any], errors: List[Dict[str, Any]],
                   history: Tuple[int, str] = (0, "<p class='ov-empty'>Yok.</p>"), *,
                   options: Optional[Dict[str, Any]] = None, base: str = ".", pin_unlocked: bool = False, csrf: str = "") -> str:
    rows = [row for row in payload.get("rows", []) if isinstance(row, dict)] if isinstance(payload.get("rows"), list) else []
    stock_rows = [row for row in payload.get("stock_rows", []) if isinstance(row, dict)] if isinstance(payload.get("stock_rows"), list) else []
    if not rows and not stock_rows and not history[0]:
        recent = render_telegram_pane(telegram_status, options=options) if telegram_status.get("recent_notifications") else ""
        return ("<section class='ov-hero'><p>İlk kontrol döngüsü tamamlandığında son fiyat tablosu burada görünecek.</p></section>"
                + (f"<h2 class='ov-sec'>Telegram</h2>{recent}" if recent else "") + render_errors(errors))
    offers = build_offers(rows, state)
    if isinstance(options, dict):
        smart_pcts = {
            str(card.get("id") or ""): int(card["smart_drop_percent"])
            for card in (options.get("takip_edilenler") or [])
            if isinstance(card, dict) and card.get("id") and card.get("smart_drop_percent")
        }
        if smart_pcts:
            now_dt = datetime.now().astimezone()
            for offer in offers:
                pct = smart_pcts.get(str(offer.row.get("tracking_id") or ""))
                if pct and offer.points:
                    st30 = window_stats(offer.points, now_dt, days=30)
                    if st30 and st30.days >= MIN_HISTORY_DAYS and st30.average > 0:
                        offer.smart_threshold = st30.average * (100 - pct) / 100
    deals = sorted((offer for offer in offers if offer.hit), key=lambda offer: offer.gap_share)
    watching = [offer for offer in offers if not offer.hit]
    cycle = escape(duration_text(payload.get("cycle_duration_seconds"), payload.get("cycle_duration_minutes") or "-"))
    status = (f"<div class='ov-status'><span class='ov-pulse'></span><p>Çevrim <b>{cycle}</b><br>Son güncelleme "
              f"{live_ago_html(payload.get('checked_at'))}</p></div>")
    numbers = (f"<div class='ov-nums'><div class='ov-num'><b>{len(offers)}</b><span>takipte</span></div>"
               f"<div class='ov-num'><b>{len(stock_rows)}</b><span>stokta yok</span></div>"
               f"<div class='ov-num deal'><b>{len(deals)}</b><span>fırsat</span></div></div>")
    spot = (f"<h2 class='ov-sec'>Fırsatlar</h2><div class='ov-spot'>{''.join(render_deal(offer, base=base, pin_unlocked=pin_unlocked, csrf=csrf) for offer in deals)}</div>"
            if deals else "")
    telegram_count = min(15, len(telegram_status.get("recent_notifications") or [])) if isinstance(telegram_status.get("recent_notifications"), list) else 0
    tabs = (
        "<div class='ov-tabs' role='tablist'>"
        f"<button type='button' class='ov-tab' role='tab' data-tab='watch' aria-selected='true'>Takipte <small>{len(watching)}</small></button>"
        f"<button type='button' class='ov-tab' role='tab' data-tab='stock' aria-selected='false'>Stokta yok <small>{len(stock_rows)}</small></button>"
        f"<button type='button' class='ov-tab' role='tab' data-tab='tg' aria-selected='false'>Telegram <small>{telegram_count}</small></button>"
        f"<button type='button' class='ov-tab' role='tab' data-tab='history' aria-selected='false'>Fırsat Geçmişi <small>{history[0]}</small></button></div>"
    )
    panes = (f"<div class='ov-pane' data-pane='watch'>{render_watch_pane(watching, base=base, pin_unlocked=pin_unlocked, csrf=csrf)}</div>"
             f"<div class='ov-pane' data-pane='stock' hidden>{render_stock_pane(stock_rows, state=state, options=options)}</div>"
             f"<div class='ov-pane' data-pane='tg' hidden>{render_telegram_pane(telegram_status, options=options)}</div>"
             f"<div class='ov-pane' data-pane='history' hidden>{history[1]}</div>")
    return (f"<div class='ov-bar'>{status}{numbers}</div>{spot}{tabs}<div class='ov-panes'>{panes}</div>{render_errors(errors)}")

# -- errors -------------------------------------------------------------------------


def clean_error_message(error_text) -> str:
    text = repair_mojibake(error_text or "").strip()
    if not text:
        return "Hata ayrıntısı kaydedilmemiş."
    parts = [part.strip() for part in text.split("|") if part.strip()]
    non_url_parts = [part for part in parts if not part.startswith(("http://", "https://"))]
    if non_url_parts:
        text = " | ".join(non_url_parts)
    text = re.sub(r"\s+", " ", re.sub(r"https?://\S+", "[link]", text)).strip()
    return text or "Hata ayrıntısı kaydedilmemiş."


def _first_url(text) -> str:
    match = re.search(r"https?://\S+", str(text or ""))
    return match.group(0).rstrip(".,;)]}") if match else ""


def error_link_details(error_text) -> List[Dict[str, str]]:
    """Variant errors name their own failing link ("url | reason; url | reason")."""
    details, seen = [], set()
    for segment in [item.strip() for item in repair_mojibake(error_text or "").split(";") if item.strip()]:
        url = _first_url(segment)
        if url and (url, clean_error_message(segment)) not in seen:
            seen.add((url, clean_error_message(segment)))
            details.append({"url": url, "message": clean_error_message(segment)})
    return details


def collect_errors(state: Dict[str, Any], hours: int = 24) -> List[Dict[str, Any]]:
    """Watches whose last read failed within the last day and since Hermes started.

    A failure from before a restart is not shown: it is history, and the watch is
    read again when its turn comes (low-priority watches only once an hour or less).
    """
    cutoff = max(datetime.now().astimezone() - timedelta(hours=hours), PROCESS_STARTED_AT)
    errors, seen = [], set()
    for key, entry in state.items() if isinstance(state, dict) else []:
        if key == "_meta" or not isinstance(entry, dict) or not entry.get("last_error"):
            continue
        if str(entry.get("last_error")) in {"Ürün son okumada bulunamadı.", "Ürün stokta yok."}:
            continue
        checked_at = parse_iso_datetime(entry.get("last_checked_at"))
        if not checked_at or checked_at.astimezone() < cutoff:
            continue
        name = str(entry.get("watch_name") or "").strip()
        url = str(entry.get("configured_url") or entry.get("url") or "").strip()
        display_name = str(entry.get("title") or name or "Ürün adı alınamadı")
        site = str(entry.get("site") or "").strip()
        meta = f"Takip edilen: {display_name}"
        if name and is_search_url(url):
            meta += f" · Aranan keyword: {name}"
        detail = {
            "component": key,
            "title": f"{site_label(site) if site else 'Ürün kontrolü'}: {display_name}",
            "meta": meta,
            "message": clean_error_message(entry.get("last_error")),
            "url": url or _first_url(entry.get("last_error")),
            "failed_links": error_link_details(entry.get("last_error"))[:4],
            "checked_at": checked_at,
        }
        identity = (detail["title"], detail["message"], detail["url"])
        if identity not in seen:
            seen.add(identity)
            errors.append(detail)
    return sorted(errors, key=lambda item: item["checked_at"], reverse=True)


def incident_errors(item: Dict[str, Any], state: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Display identities captured by the failing reader; never infer from sibling prices."""
    context = item.get("context") or {}
    entry = state.get(item["component"], {})
    if not isinstance(entry, dict):
        entry = {}
    site = str(context.get("site") or entry.get("site") or "")
    watch_name = str(context.get("watch_name") or entry.get("watch_name") or "")
    watch_url = str(context.get("watch_url") or entry.get("configured_url") or "")
    failures = [failure for failure in context.get("failures", []) if isinstance(failure, dict)]
    if not failures:
        fallback_title = watch_name or ("Ürün adı bu kayıtta alınmamış" if site else "Hermes çalışma uyarısı")
        failures = [{"product_title": fallback_title, "product_url": watch_url, "reason": item["detail"]}]
    errors = []
    for failure in failures:
        title = str(failure.get("product_title") or "Ürün adı bu okumada alınamadı")
        variant = str(failure.get("variant") or "")
        url = str(failure.get("product_url") or "")
        if not url.startswith(("https://", "http://")):
            url = ""
        read = context.get("read") or {}
        stage = failure.get("stage") or read.get("stage")
        stages = {"dns": "DNS", "tcp": "TCP bağlantısı", "tls": "TLS", "http": "HTTP",
                  "response_timeout": "Yanıt zaman aşımı", "timeout": "Zaman aşımı",
                  "transport": "Bağlantı", "price": "Fiyat okuma", "content": "Sayfa okuma"}
        meta = " · ".join(value for value in (f"Varyant: {variant}" if variant else "",
                                              stages.get(stage, ""), item["recovery"]) if value)
        errors.append({"component": item["component"],
            "title": f"{site_label(site)}: {title}" if site else title, "meta": meta, "variant": variant,
            "message": clean_error_message(failure.get("reason") or item["detail"]),
            "url": url, "failed_links": [],
            "checked_at": datetime.fromtimestamp(item["updated"]).astimezone()})
    return errors


# -- pages ----------------------------------------------------------------------------


# Seconds between in-place refreshes; the old full reload was 60 s.
LIVE_INTERVAL_SECONDS = {"live/dashboard": 15, "live/statistics": 60}

SHEET = ("<div class='ov-modal' id='ov-modal' hidden><div class='ov-sheet' id='ov-sheet' role='dialog' "
         "aria-modal='true' aria-label='Ürün ayrıntısı'></div></div>")


def live_region(base: str, endpoint: str, html: str) -> str:
    """A block whose contents the browser refreshes in place (see assets.LIVE_SCRIPT)."""
    return (f"<div id='live-region' data-live-url='{escape(link(base, endpoint), quote=True)}' "
            f"data-live-interval='{LIVE_INTERVAL_SECONDS[endpoint.split('?')[0]]}' "
            f"data-app-version='{escape(APP_VERSION, quote=True)}'>{html}</div>")


# The page and its first live refresh ask within moments; both get one build. Nothing older is shown.
_LIVE_FRESH_SECONDS = 3.0
_live_cache: Dict[str, Any] = {}
_live_lock = threading.Lock()


def clear_dashboard_cache() -> None:
    with _live_lock:
        _live_cache.clear()


_stage_tls = threading.local()


def _stage_map() -> Dict[str, List[float]]:
    stages = getattr(_stage_tls, "stages", None)
    if stages is None:
        stages = {}
        _stage_tls.stages = stages
    return stages


class _stage:
    """Wall and own-thread CPU time of one build step (for the slow-build log line)."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __enter__(self):
        self.wall, self.cpu = time.monotonic(), time.thread_time()

    def __exit__(self, *_exc):
        _stage_map()[self.name] = [time.monotonic() - self.wall, time.thread_time() - self.cpu]


def dashboard_live_html(base: str, *, pin_unlocked: bool = False, csrf: str = "") -> str:
    """The summary block, built from the current data (a copy at most a few seconds old is reused)."""
    cache_key = f"{base}:unlocked" if (pin_unlocked or csrf) else base
    with _live_lock:
        hit = _live_cache.get(cache_key)
        if hit and time.monotonic() - hit[0] <= _LIVE_FRESH_SECONDS:
            return hit[1]
    _stage_tls.stages = {}
    started = time.monotonic()
    html = (
        _build_dashboard_live_html(base, pin_unlocked=pin_unlocked, csrf=csrf)
        if pin_unlocked or csrf
        else _build_dashboard_live_html(base)
    )
    elapsed = time.monotonic() - started
    if elapsed > 1.5:
        parts = ", ".join(f"{name} {wall:.1f}/{cpu:.1f}" for name, (wall, cpu) in _stage_map().items())
        log(f"Panel özeti {elapsed:.1f} sn'de hazırlandı (adım duvar/işlemci sn: {parts})")
    with _live_lock:
        _live_cache[cache_key] = (time.monotonic(), html)
    return html


def _build_dashboard_live_html(base: str, *, pin_unlocked: bool = False, csrf: str = "") -> str:
    """Everything on the summary page that changes while it is open."""
    try:
        with _stage("veri"):
            payload = load_json(SUMMARY_PATH, {})
            state = load_json(STATE_PATH, {})
            options = read_options()
    except (RuntimeError, sqlite3.Error):
        error = {"title": "Takip hafızası okunamadı", "meta": "Mevcut kayıtlar korunuyor",
                 "message": "Takip hafızasının incelenmesi gerekiyor. Ayarlar sayfası açık.",
                 "url": "", "failed_links": [], "checked_at": datetime.now().astimezone()}
        return render_summary({}, {}, {}, [error])
    telegram_status = load_json(TELEGRAM_STATUS_PATH, {})
    state = state if isinstance(state, dict) else {}
    with _stage("tanı"):
        active = Diagnostics(DATABASE_PATH).active_since_reset()
    # One failing watch may exist both in state and in durable diagnostics.
    access_notice = "".join(render_notice("warn", item["detail"] + " · Son doğrulanmış fiyatlar gösteriliyor.")
                            for item in active if item["kind"] == "network")
    diagnosed = {item["component"] for item in active if item["kind"] in {"read", "partial"}}
    with _stage("hatalar"):
        errors = [error for error in collect_errors(state) if error["component"] not in diagnosed]
    for item in active:
        if item["kind"] != "network":
            errors.extend(incident_errors(item, state))
    unique = {}
    for error in errors:
        identity = (error["component"], error["title"], error["url"], error["message"])
        if identity not in unique or unique[identity]["checked_at"] < error["checked_at"]:
            unique[identity] = error
    errors = sorted(unique.values(), key=lambda error: error["checked_at"], reverse=True)
    with _stage("fırsat geçmişi"):
        history = history_pane()
    with _stage("çizim"):
        return access_notice + render_summary(
            payload if isinstance(payload, dict) else {},
            state,
            telegram_status if isinstance(telegram_status, dict) else {},
            errors,
            history,
            options=options if isinstance(options, dict) else None,
            base=base,
            pin_unlocked=pin_unlocked,
            csrf=csrf,
        )


def render_dashboard_page(base: str, params: Dict[str, List[str]], config_error: str = "", *,
                          pin_unlocked: bool = False, csrf: str = "") -> bytes:
    notice = ""
    for key in ("saved", "settings"):
        status = params.get(key, [""])[0]
        if status in {"ok", "fail"}:
            notice = render_notice(status, params.get("msg", [""])[0])
            break
    if config_error:
        notice += (f"<p class='notice notice-fail config-error'>Ayarlarda hata var, izleme durdu: {escape(config_error)} "
                   f"<a href='{escape(link(base, 'settings'), quote=True)}'>Ayarları düzelt</a></p>")
    body = notice + live_region(base, "live/dashboard", dashboard_live_html(base, pin_unlocked=pin_unlocked, csrf=csrf))
    return render_page(base, "dashboard", "Hermes", body, body_class="public ov ov-first", refresh_seconds=60,
                       scripts=live_script_tag(base) + overview_script_tag(base), after_main=SHEET)


def live_script_tag(base: str) -> str:
    return f"<script src='{escape(link(base, 'live.js'), quote=True)}?v={escape(APP_VERSION)}' defer></script>"


def overview_script_tag(base: str) -> str:
    return f"<script src='{escape(link(base, 'overview.js'), quote=True)}?v={escape(APP_VERSION)}' defer></script>"
