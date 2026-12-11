"""Settings page: tracking cards, Telegram and timing options, saved once with one restart."""

import re
import sqlite3
import threading
import time
import uuid
import urllib.parse
from datetime import timedelta
from decimal import Decimal
from html import escape
from typing import Any, Dict, List, Optional

import json
import math
import requests

from .. import traffic
from ..config import (
    DEFAULT_TELEGRAM_CHANNELS, WATCH_URL_FIELDS, format_variant_filter, options_with_defaults, parse_variant_filter, read_options, watch_urls,
)
from ..constants import (
    APP_VERSION, DEFAULT_PRIORITY, DEFAULT_REQUEST_TIMEOUT_SECONDS, PRIORITIES, PRIORITY_DESCRIPTIONS, PRIORITY_LABELS, PROCESS_BOOT_ID, STATE_PATH, SUMMARY_PATH, SITE_LABELS, normalize_priority, site_priorities, site_priority, CARD_PRIORITIES,
)
from ..errors import HermesError
from ..logging_utils import log
from ..monitor import state as state_ops
from ..providers.base import ReadContext
from ..providers.registry import PROVIDER_TYPES
from ..storage import load_json
from ..supervisor import OPTIONS_LOCK, save_options_and_restart, schedule_restart
from ..utils import (
    canonical_tracking_url,
    detect_site_from_url,
    format_tl,
    local_now,
    parse_bool,
    parse_decimal,
    site_label,
    utc_now,
    watch_name_required_for_url,
)
from .dashboard import parse_turkish_money, priority_dot
from .pages import link, render_notice, render_page, render_tool_actions, confirm_script_tag

OTHER_SITE = "Diğer"
TIME_PATTERN = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
# Card options each site shows besides the common ones.
SITE_OPTIONS = {
    provider.site: provider.card_options
    + (("smart_drop",) if provider.allows_smart_alerts else ())
    + (("silent",) if provider.allows_silent else ())
    for provider in PROVIDER_TYPES
}
MAX_WATCH_CARDS = 500
STALE_PAGE_MESSAGE = "Ayar sayfası eskimiş: takip listesi bu sayfa açıldıktan sonra değişti. Sayfayı yenile ve değişikliği tekrar yap."


def _as_list(value) -> list:
    return value if isinstance(value, list) else []


def _first(form: Dict[str, List[str]], key: str, default: str = "") -> str:
    values = form.get(key)
    return str(values[0]).strip() if values else default


# -- form controls --------------------------------------------------------------------


def _field(prefix, name, label, value="", field_type="text") -> str:
    numeric = " inputmode='numeric'" if name in {"target_price", "minimum_price"} else ""
    return (f"<label>{escape(label)}<input type='{field_type}'{numeric} name='{escape(prefix + name, quote=True)}' "
            f"value='{escape(str(value or ''), quote=True)}'></label>")


def _textarea(prefix, name, label, values=None, rows=5) -> str:
    value = "\n".join(str(item) for item in values) if isinstance(values, list) else str(values or "")
    return f"<label>{escape(label)}<textarea name='{escape(prefix + name, quote=True)}' rows='{int(rows)}'>{escape(value)}</textarea></label>"


def _checkbox(prefix, name, label, checked=True) -> str:
    return (f"<label class='checkbox-row'><input type='checkbox' name='{escape(prefix + name, quote=True)}' "
            f"value='1'{' checked' if parse_bool(checked, default=True) else ''}>{escape(label)}</label>")


def _price_input_value(value) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return format_tl(parse_decimal(text))
    except Exception:  # noqa: BLE001
        return text


# -- card titles ----------------------------------------------------------------------


def _url_keys(url) -> List[str]:
    raw_url = str(url or "").strip()
    if not raw_url:
        return []
    parsed = urllib.parse.urlparse(raw_url)
    canonical = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return [raw_url] if canonical == raw_url else [raw_url, canonical]


def _title_from_url(url) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    slug = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    slug = slug.split("-p", 1)[0].replace(".html", "").replace("-", " ").strip()
    if slug and not slug.startswith("productpage."):
        return " ".join(part.capitalize() for part in slug.split())
    try:
        return f"{site_label(detect_site_from_url(url))} ürünü"
    except Exception:  # noqa: BLE001
        host = parsed.netloc.removeprefix("www.").split(".", 1)[0]
        return f"{host.upper() or 'Ürün'} ürünü"


def stored_watch_titles() -> Dict[str, str]:
    """Titles already learned by price reads, for cards without a name."""
    titles: Dict[str, str] = {}

    def remember(url, title):
        title = str(title or "").strip()
        if title:
            for key in _url_keys(url):
                titles.setdefault(key, title)

    try:
        summary = load_json(SUMMARY_PATH, {})
        state = load_json(STATE_PATH, {})
    except (RuntimeError, sqlite3.Error):
        return titles
    for product_url, title in _learned_titles(summary, state):
        remember(product_url, title)
    return titles


def _learned_titles(summary, state):
    if isinstance(summary, dict):
        for row_set in (summary.get("rows"), summary.get("stock_rows")):
            for row in _as_list(row_set):
                if isinstance(row, dict):
                    yield row.get("product_url"), row.get("product_title")
    if isinstance(state, dict):
        for entry in state.values():
            if isinstance(entry, dict):
                yield entry.get("configured_url"), entry.get("title")


def watch_display_name(item, index: int, known_titles: Dict[str, str]) -> str:
    if isinstance(item, dict):
        name = str(item.get("name") or "").strip()
        if name:
            return name
        urls = watch_urls(item)
        for url in urls:
            for key in _url_keys(url):
                if str(known_titles.get(key) or "").strip():
                    return str(known_titles[key]).strip()
        if urls:
            return _title_from_url(urls[0])
    return f"Takip {index + 1}"


# -- rendering ------------------------------------------------------------------------


def _card_priority(item: Dict[str, Any], is_new: bool) -> str:
    """New cards start at one minute; stored choices use the shared migration."""
    return DEFAULT_PRIORITY if is_new else normalize_priority(item.get("priority"))


def _watch_site(item) -> str:
    for url in watch_urls(item):
        try:
            return detect_site_from_url(url)
        except HermesError:
            continue
    return ""


# Fields only a search link shows; a product link takes them from the page.
SEARCH_ONLY = ("name", "minimum_price")
SELLER_LABELS = {"amazon": "Amazon.com.tr satıcısı", "hepsiburada": "Hepsiburada satıcısı"}


def _active_switch(prefix, checked) -> str:
    """Aktif as an on/off switch in the card's top-right corner."""
    return (f"<label class='active-switch' data-active-switch title='Aktif'><input type='checkbox' name='{escape(prefix + 'active', quote=True)}' "
            f"value='1'{' checked' if parse_bool(checked, default=True) else ''} aria-label='Aktif'><span></span></label>")


SPEAKER_SVG = ("<svg viewBox='0 0 24 24' aria-hidden='true'><path class='speaker-body' d='M4 9h4l5-4v14l-5-4H4z'/>"
               "<path class='speaker-waves' d='M16 9.5a3.5 3.5 0 0 1 0 5M18.5 7a7 7 0 0 1 0 10'/>"
               "<path class='speaker-cross' d='M16.5 9.5l5 5M21.5 9.5l-5 5'/></svg>")


def _sound_toggle(prefix, silent, label="") -> str:
    """A speaker icon; a click mutes it (the card's notifications then arrive without sound)."""
    return (f"<label class='sound-toggle' data-sound-toggle title='Bildirim sesi: açık / kapalı'>"
            f"<input type='checkbox' name='{escape(prefix + 'silent', quote=True)}' value='1'"
            f"{' checked' if parse_bool(silent, default=False) else ''} aria-label='Sessiz bildirim'>"
            f"{SPEAKER_SVG}{escape(label)}</label>")


def _test_mode(prefix, item) -> str:
    """Togg "Test modu": a failed read moves the card to its next longer interval; the note shows the step."""
    step = item.get("_test_step") or ""
    note = (f"<span class='test-step'>Şu an {escape(PRIORITY_LABELS[step])}</span>"
            if parse_bool(item.get("test_mode"), default=False) and step in PRIORITY_LABELS else "")
    return _checkbox(prefix, "test_mode", "Test modu", item.get("test_mode", False)).replace("</label>", note + "</label>", 1)


def test_steps() -> Dict[str, Dict[str, str]]:
    """Per card id, the interval test mode stepped to and the one it was taken from."""
    try:
        state = load_json(STATE_PATH, {})
    except (RuntimeError, sqlite3.Error):
        return {}
    return {str(entry["tracking_id"]): {"step": str(entry["test_priority"]), "base": str(entry.get("test_base_priority") or "")}
            for entry in (state.values() if isinstance(state, dict) else [])
            if isinstance(entry, dict) and entry.get("tracking_id") and entry.get("test_priority")}


def _site_options(prefix, item, site, search) -> tuple:
    """The site's own (text fields, checkboxes) of a saved card; the product name only on search pages."""
    parts, flags = [], []
    for option in SITE_OPTIONS.get(site, ()):
        if option in SEARCH_ONLY and not search:
            continue
        if option == "name":
            parts.append(_field(prefix, "name", "Ürün adı", item.get("name", "")))
        elif option == "model":
            parts.append(_field(prefix, "name", "Model", item.get("name", "")))
        elif option == "minimum_price":
            parts.append(_field(prefix, "minimum_price", "Hedef fiyat min", _price_input_value(item.get("minimum_price", ""))))
        elif option == "size":
            # The typed sizes until the page is read; then the same size boxes as a new card.
            parts.append(_field(prefix, "size", "Beden", item.get("size", "")).replace("<label>", "<label data-size-text>", 1)
                         .replace("<input ", "<input data-sizes ", 1) + "<div class='size-boxes' data-size-boxes hidden></div>")
        elif option == "exclude_terms":
            terms = item.get("exclude_terms", "")
            terms = ", ".join(str(term).strip() for term in terms if str(term).strip()) if isinstance(terms, list) else terms
            parts.append(_field(prefix, "exclude_terms", "Hariç tut", terms))
        elif option == "variant_filter":
            parts.append(f"<input type='hidden' name='{escape(prefix + 'variant_filter', quote=True)}' "
                         f"value='{escape(str(item.get('variant_filter') or ''), quote=True)}' data-variant-filter>")
        elif option == "official_seller_only":
            flags.append(_checkbox(prefix, option, SELLER_LABELS.get(site, "Platform satıcısı"), item.get(option, False)))
        elif option == "notify_on_stock":
            flags.append(_checkbox(prefix, option, "Stok geldi bildirimi", item.get(option, False)))
        elif option == "smart_drop":
            parts.append(
                f"<label>Akıllı düşüş (30g ort. %)<input type='number' inputmode='numeric' min='1' max='90' step='1' "
                f"placeholder='Kapalı' name='{escape(prefix + 'smart_drop_percent', quote=True)}' "
                f"value='{escape(str(item.get('smart_drop_percent') or ''), quote=True)}'></label>"
            )
            flags.append(_checkbox(prefix, "smart_low_90d", "90 günün yeni dibi", item.get("smart_low_90d", False)))
        elif option == "night_mode":
            flags.append(_night_mode(prefix, item))
        elif option == "silent":
            continue  # the speaker in the card's title row
        elif option == "test_mode":
            flags.append(_test_mode(prefix, item))
    return "".join(parts), "".join(flags)


def _variant_chips(item) -> str:
    """The saved variant choices as ticked boxes, the new card's look; the page read adds the other values."""
    groups = []
    for dimension, values in parse_variant_filter(item.get("variant_filter")).items():
        chips = "".join(f"<label class='variant-chip'><input type='checkbox' value='{escape(value, quote=True)}' checked>{escape(value)}</label>"
                        for value in values)
        groups.append(f"<div class='variant-dim' data-variant-dim='{escape(dimension, quote=True)}'><span>{escape(dimension)}</span>"
                      f"<div class='variant-chips'>{chips}</div></div>")
    return "".join(groups)


def _edit_variants(item, site, search) -> str:
    """A saved card reads its page when opened, then shows the new card's variant table and choice boxes."""
    options = SITE_OPTIONS.get(site, ())
    if not {"variant_filter", "size"} & set(options):
        return ""
    url = "" if search else (watch_urls(item) or [""])[0]
    chips = _variant_chips(item) if "variant_filter" in options else ""
    if not url and not chips:
        return ""
    return (f"<div class='edit-variants' data-edit-variants data-url='{escape(url, quote=True)}'>"
            "<p class='edit-status' data-edit-status hidden></p><div class='variant-table' data-variant-table hidden></div>"
            f"<div class='variant-choices' data-variant-dims{'' if chips else ' hidden'}>{chips}</div></div>")


def _time_field(prefix, name, label, value) -> str:
    """A 24-hour time as two selects (hour, minute in 5-minute steps) in one pill; a hidden field holds "HH:MM"."""
    raw = str(value or "00:00").strip()
    if TIME_PATTERN.fullmatch(raw):
        hour, minute = raw.split(":", 1)
    else:
        hour, minute = "00", "00"
    minutes = sorted({f"{step:02d}" for step in range(0, 60, 5)} | {minute})
    options = lambda values, chosen: "".join(  # noqa: E731
        f"<option value='{escape(item, quote=True)}'{' selected' if item == chosen else ''}>{escape(item)}</option>"
        for item in values)
    return (f"<label class='time-pick' data-time-pick>{escape(label)}<span class='time-pill'>"
            f"<select data-time-hour aria-label='{escape(label, quote=True)} saat'>{options([f'{h:02d}' for h in range(24)], hour)}</select>"
            f"<b>:</b><select data-time-minute aria-label='{escape(label, quote=True)} dakika'>{options(minutes, minute)}</select></span>"
            f"<input type='hidden' name='{escape(prefix + name, quote=True)}' value='{escape(hour + ':' + minute, quote=True)}'></label>")


def _night_mode(prefix, item) -> str:
    """"Gece modu" box; ticking it opens its two times, between which the card's reads pause."""
    on = parse_bool(item.get("night_mode"), default=False)
    return (
        "<div class='night-mode' data-night-mode>"
        + _checkbox(prefix, "night_mode", "Gece modu", on).replace("<input ", "<input data-night-toggle ", 1)
        + f"<div class='night-times' data-night-times{'' if on else ' hidden'}>"
        + _time_field(prefix, "night_start", "Başlangıç", item.get("night_start") or "23:00")
        + _time_field(prefix, "night_end", "Bitiş", item.get("night_end") or "07:00")
        + "</div></div>"
    )


def _priority_options(choices, priority) -> str:
    return "".join(f"<option value='{value}' title='{escape(PRIORITY_DESCRIPTIONS[value], quote=True)}'"
                   f"{' selected' if priority == value else ''}>{escape(PRIORITY_LABELS[value])}</option>" for value in choices)


def _priority_field(prefix, item, is_new, site="") -> str:
    priority = site_priority(_card_priority(item, is_new), site)
    return (
        f"<label class='watch-priority'>Öncelik<select name='{escape(prefix + 'priority', quote=True)}' data-watch-priority>"
        + _priority_options(site_priorities(site), priority)
        + "</select></label>"
    )


def stored_watch_prices() -> Dict[str, Decimal]:
    """Latest known lowest price per card id (and URL) from the published summary."""
    prices: Dict[str, Decimal] = {}
    try:
        summary = load_json(SUMMARY_PATH, {})
    except (RuntimeError, sqlite3.Error):
        return prices
    for row in summary.get("rows", []) if isinstance(summary, dict) else []:
        if not isinstance(row, dict):
            continue
        price = parse_turkish_money(row.get("price"))
        if price is None or price <= 0:
            continue
        tid = str(row.get("tracking_id") or "").strip()
        if tid and (tid not in prices or price < prices[tid]):
            prices[tid] = price
        for key in _url_keys(row.get("product_url")):
            if key not in prices or price < prices[key]:
                prices[key] = price
    return prices


def _card_current_price(item: Dict[str, Any], known_prices: Dict[str, Decimal]) -> Optional[Decimal]:
    tid = str(item.get("id") or "").strip()
    if tid and tid in known_prices:
        return known_prices[tid]
    found = [known_prices[key] for url in watch_urls(item) for key in _url_keys(url) if key in known_prices]
    return min(found) if found else None


def _pct_buttons_html(base_price: Optional[Decimal] = None) -> str:
    base_attr = f" data-base-price='{int(base_price)}'" if base_price and base_price > 0 else ""
    buttons = "".join(f"<button type='button' class='pct-btn' data-target-pct='{pct}'>-%{pct}</button>" for pct in (5, 10, 15, 25))
    return f"<div class='pct-row' data-pct-row{base_attr}{' hidden' if not base_attr else ''}>{buttons}</div>"


def _common_fields(prefix, item, is_new, site="", current_price: Optional[Decimal] = None) -> str:
    return (
        f"{_field(prefix, 'target_price', 'Hedef fiyat', _price_input_value(item.get('target_price', ''))).replace('<label>', "<label class='target-price'>", 1)}"
        f"{_pct_buttons_html(current_price)}"
        f"{_priority_field(prefix, item, is_new, site)}"
    )


def _hidden_identity(prefix, item) -> str:
    return (f"<input type='hidden' name='{escape(prefix + 'id', quote=True)}' value='{escape(str(item.get('id') or ''), quote=True)}'>"
            f"<input type='hidden' name='{escape(prefix + 'delete', quote=True)}' value='0' data-delete-flag>")


def watch_form(item: Dict[str, Any], index: int, known_titles=None, steps=None, known_prices=None) -> str:
    """A saved card: its links, the common fields and only its site's own fields."""
    prefix = f"watches_{index}_"
    display_name = watch_display_name(item, index, known_titles or {})
    urls = watch_urls(item) or [""]
    search = any(watch_name_required_for_url(url) for url in urls if url)
    links = "".join(_field(prefix, field_name, "Link" if number == 1 else f"Link {number}", url, "url")
                    for number, (field_name, url) in enumerate(zip(WATCH_URL_FIELDS, urls), start=1))
    step = (steps or {}).get(str(item.get("id") or ""), {})
    if step.get("base") == _card_priority(item, False) and step.get("step") != step.get("base"):
        item = {**item, "_test_step": step.get("step")}
    site = _watch_site(item)
    site_fields, site_flags = _site_options(prefix, item, site, search)
    current_price = _card_current_price(item, known_prices or {})
    # The card's name is its own field on search pages and for a site that watches a named model.
    named = search or "model" in SITE_OPTIONS.get(site, ())
    name = "" if named else (f"<input type='hidden' name='{escape(prefix + 'name', quote=True)}' "
                              f"value='{escape(str(item.get('name') or ''), quote=True)}'>")
    if item.get("include_variations") and not item.get("variant_filter"):
        # Cards saved before variant choices read the whole family; saving keeps that.
        name += f"<input type='hidden' name='{escape(prefix + 'include_variations', quote=True)}' value='1'>"
    near_field = (
        f"<label>Hedefe yakın ön uyarı (%)<input type='number' inputmode='numeric' min='1' max='20' step='1' "
        f"placeholder='Kapalı' name='{escape(prefix + 'near_target_percent', quote=True)}' "
        f"value='{escape(str(item.get('near_target_percent') or ''), quote=True)}'></label>"
    )
    archived = parse_bool(item.get("archived"), default=False)
    purchased = _price_input_value(item.get("purchased_price", ""))
    guard_until = str(item.get("return_guard_until") or "").strip()
    archive_box = (
        "<div class='archive-panel' data-archive-panel>"
        + _checkbox(prefix, "archived", "Satın aldım / Arşivle", archived)
        + f"<label>Aldığım fiyat (TL)<input type='text' inputmode='numeric' name='{escape(prefix + 'purchased_price', quote=True)}' value='{escape(purchased, quote=True)}'></label>"
        + _checkbox(prefix, "return_guard_14d", "14 gün iade koruması", bool(guard_until))
        + (f"<input type='hidden' name='{escape(prefix + 'return_guard_until', quote=True)}' value='{escape(guard_until, quote=True)}'>" if guard_until else "")
        + "</div>"
    )
    card_id = str(item.get("id") or "").strip()
    active = parse_bool(item.get("active"), default=True)
    silent = parse_bool(item.get("silent"), default=False)
    status = "archive" if archived else ("passive" if not active else ("silent" if silent else "active"))
    target_text = _price_input_value(item.get("target_price", ""))
    if current_price is not None and target_text:
        price_pill = f"<span class='watch-price-pill'><b>{escape(format_tl(current_price))}</b> → {escape(target_text)} TL</span>"
    elif target_text:
        price_pill = f"<span class='watch-price-pill'>Hedef {escape(target_text)} TL</span>"
    else:
        price_pill = ""
    inner = (
        _hidden_identity(prefix, item) + name
        + f"<div class='watch-links'>{links}</div>"
        + f"<div class='watch-fields'>{_common_fields(prefix, item, False, site, current_price=current_price)}{site_fields}{near_field}</div>"
        + _edit_variants(item, site, search)
        + (f"<div class='watch-site-options'>{site_flags}</div>" if site_flags else "")
        + archive_box
        + "<div class='watch-actions'>"
        + (
            f"<button class='button secondary' type='button' data-check-card-now='{escape(card_id, quote=True)}'"
            f"{' disabled' if not active else ''}>Şimdi kontrol et</button>"
            "<span class='check-now-status' data-check-now-status></span>"
            if card_id else ""
        )
        + "<button class='button danger' type='button' data-delete-watch>Sil</button></div>"
    )
    id_attr = f" id='card-{escape(card_id, quote=True)}'" if card_id else ""
    return (f"<details data-watch-card{id_attr} data-card-status='{status}' data-watch-search='{escape(display_name, quote=True)}'><summary>"
            "<span class='drag-handle' data-drag-handle title='Sürükleyerek sırala' aria-hidden='true'></span>"
            "<input type='checkbox' class='bulk-pick' data-bulk-pick aria-label='Toplu işlem için seç'>"
            f"{priority_dot(_card_priority(item, False))}<span class='watch-title'>{escape(display_name)}</span>"
            + price_pill
            + (_sound_toggle(prefix, silent) if "silent" in SITE_OPTIONS.get(site, ()) else "")
            + f"{_active_switch(prefix, item.get('active', True))}</summary><div class='form-grid'>{inner}</div></details>")


def new_watch_form(index: int, check_path: str) -> str:
    """Link first; the site's fields open after a successful check."""
    prefix = f"watches_{index}_"
    hidden = lambda option, html: f"<span class='site-option' data-site-option='{option}' hidden>{html}</span>"  # noqa: E731
    site_fields = (
        f"<label data-site-option='name' data-search-only hidden><span data-name-label>Ürün adı</span><input type='text' name='{escape(prefix + 'name', quote=True)}' data-product-name></label>"
        f"<label data-site-option='minimum_price' data-search-only hidden>Hedef fiyat min<input type='text' inputmode='numeric' name='{escape(prefix + 'minimum_price', quote=True)}'></label>"
        "<label data-site-option='model' hidden>Model<select data-model-select></select></label>"
        f"<div class='size-boxes' data-site-option='size' data-size-boxes hidden></div>"
        f"<input type='hidden' name='{escape(prefix + 'size', quote=True)}' data-sizes>"
        f"<label data-site-option='exclude_terms' hidden>Hariç tut<input type='text' name='{escape(prefix + 'exclude_terms', quote=True)}'></label>"
        f"<label data-site-option='smart_drop' hidden>Akıllı düşüş (30g ort. %)<input type='number' inputmode='numeric' min='1' max='90' step='1' placeholder='Kapalı' name='{escape(prefix + 'smart_drop_percent', quote=True)}'></label>"
    )
    site_flags = (
        hidden("night_mode", _night_mode(prefix, {}))
        + hidden("silent", _sound_toggle(prefix, False, "Bildirim sesi"))
        + hidden("test_mode", _checkbox(prefix, "test_mode", "Test modu", False))
        + hidden("notify_on_stock", _checkbox(prefix, "notify_on_stock", "Stok geldi bildirimi", False))
        + hidden("smart_drop", _checkbox(prefix, "smart_low_90d", "90 günün yeni dibi", False))
        + hidden("official_seller_only", _checkbox(prefix, "official_seller_only", "Platform satıcısı", False)
                 .replace(">Platform satıcısı</label>", "><span data-seller-label></span></label>"))
    )
    return (
        f"<div class='new-watch' data-new-watch data-check-path='{escape(check_path, quote=True)}'>"
        + _hidden_identity(prefix, {})
        + "<div class='link-row'>"
          f"<input type='url' name='{escape(prefix + 'url_1', quote=True)}' aria-label='Link' autocomplete='off' data-check-url>"
          "<button class='button primary' type='button' data-check-link>Kontrol et</button></div>"
        "<p class='check-error' data-check-error hidden></p>"
        "<div class='new-watch-body' data-new-body hidden>"
        "<div class='new-watch-product'><h3 data-product-title></h3><p class='product-sub' data-product-sub></p>"
        "<div class='variant-table' data-variant-table></div>"
        "<div class='watch-site-options' data-variant-dims data-site-option='variant_filter' hidden></div>"
        f"<input type='hidden' name='{escape(prefix + 'variant_filter', quote=True)}' data-variant-filter></div>"
        f"<div class='new-watch-fields'><input type='hidden' name='{escape(prefix + 'active', quote=True)}' value='1'>"
        f"<div class='watch-fields'>{_common_fields(prefix, {}, True)}{site_fields}</div>"
        f"<div class='watch-site-options'>{site_flags}</div>"
        "<div class='new-watch-actions'><button class='button add' type='button' data-queue-watch>Ekle</button><button class='button clear' type='button' data-clear-watch>Temizle</button></div></div></div></div>"
    )


def sites_in_order(watches) -> List[tuple]:
    """(site label, [(index, card)]) in the supported-site order, unknown links last; newest card first."""
    grouped: Dict[str, List[tuple]] = {}
    for index, item in reversed(list(enumerate(watches))):
        item = item if isinstance(item, dict) else {}
        site = _watch_site(item)
        grouped.setdefault(SITE_LABELS.get(site, OTHER_SITE), []).append((index, item))
    order = list(SITE_LABELS.values()) + [OTHER_SITE]
    return [(label, grouped[label]) for label in order if label in grouped]


def _list_from_text(raw_value: str) -> List[str]:
    values, seen = [], set()
    for line in str(raw_value or "").replace(",", "\n").splitlines():
        value = line.strip()
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            values.append(value)
    return values


def _telegram_section(options: Dict[str, Any]) -> str:
    channels = options.get("channels") if isinstance(options.get("channels"), list) else DEFAULT_TELEGRAM_CHANNELS
    inner = "".join([
        _checkbox("", "telegram_enabled", "Telegram takip aktif", options.get("telegram_enabled", False)),
        _checkbox("", "telegram_saved_messages_enabled", "Kayıtlı Mesajlar'dan hızlı takip ekleme aktif",
                  options.get("telegram_saved_messages_enabled", True)),
        _field("", "telegram_bot_token", "Hermes bot erişim anahtarı (boş bırakırsan mevcut anahtar korunur)", "", "password"),
        "<p>BotFather anahtarını buraya girip kaydet. Bot yalnız mevcut Telegram hesabından gelen özel mesajları kabul eder. "
        "Anahtar kaydedildikten sonra bot sohbetinde Başlat'a basıp ürün bağlantısını paylaşabilirsin.</p>",
        _field("", "api_id", "Telegram API ID", options.get("api_id", "")),
        _field("", "api_hash", "Telegram API Hash (boş bırakırsan mevcut değer korunur)", "", "password"),
        _field("", "phone_number", "Telefon numarası", options.get("phone_number", "")),
        _field("", "verification_code", "Telegram doğrulama kodu (boş bırakırsan mevcut değer korunur)", "", "password"),
        _field("", "session_name", "Session adı", options.get("session_name", "telegram_keyword_alert")),
        _textarea("", "channels", "Kanallar (her satıra bir kanal)", channels, rows=7),
        _textarea("", "keywords", "Keyword'ler (her satıra bir keyword)", _as_list(options.get("keywords")), rows=5),
        _textarea("", "exclude_keywords", "Hariç tutulacak keyword'ler", _as_list(options.get("exclude_keywords")), rows=4),
    ])
    return ("<section class='settings-section'><h2>Telegram takip</h2>"
            f"<details><summary>Telegram ayarları</summary><div class='form-grid'>{inner}</div></details></section>")


# Supervisor options shown at the bottom of Ayarlar: (key, label, lowest, highest).
TIMING_FIELDS = (
    ("interval_seconds", "Çevrim aralığı", 1, 86400),
    ("request_delay_min_seconds", "Bekleme süresi min", 0, 120),
    ("request_delay_max_seconds", "Bekleme süresi maks", 0, 120),
)


def _timing_section(options: Dict[str, Any]) -> str:
    fields = "".join(
        f"<label>{escape(label)}<input type='number' inputmode='numeric' name='{key}' min='{lowest}' max='{highest}' step='1' "
        f"value='{escape(str(options.get(key, '')), quote=True)}' required></label>"
        for key, label, lowest, highest in TIMING_FIELDS
    )
    quiet_on = parse_bool(options.get("quiet_hours_enabled"), default=False)
    quiet_html = (
        "<div class='night-mode' data-night-mode style='grid-column:1/-1'>"
        + _checkbox("", "quiet_hours_enabled", "Genel gece sessizliği (tarama sürer, Pushover sessiz)", quiet_on)
        .replace("<input ", "<input data-night-toggle ", 1)
        + f"<div class='night-times' data-night-times{'' if quiet_on else ' hidden'}>"
        + _time_field("", "quiet_hours_start", "Başlangıç", options.get("quiet_hours_start") or "00:00")
        + _time_field("", "quiet_hours_end", "Bitiş", options.get("quiet_hours_end") or "08:00")
        + "</div></div>"
    )
    return ("<section class='settings-section timing-settings'><h2>Zamanlama</h2>"
            f"<details><summary>Zamanlama ve gece sessizliği</summary><div class='form-grid'>{fields}{quiet_html}</div></details></section>")


def _update_timing_options(options: Dict[str, Any], form) -> None:
    """Same limits as the add-on schema; a page without these fields keeps the saved values."""
    values = {}
    for key, label, lowest, highest in TIMING_FIELDS:
        raw = _first(form, key)
        if not raw:
            continue
        try:
            value = int(raw)
        except ValueError as exc:
            raise ValueError(f"{label} tam sayı olmalı.") from exc
        if not lowest <= value <= highest:
            raise ValueError(f"{label} {lowest} ile {highest} saniye arasında olmalı.")
        values[key] = value
    low = values.get("request_delay_min_seconds", options.get("request_delay_min_seconds"))
    high = values.get("request_delay_max_seconds", options.get("request_delay_max_seconds"))
    if low is not None and high is not None and int(low) > int(high):
        raise ValueError("Bekleme süresi min, bekleme süresi maks değerinden büyük olamaz.")
    options.update(values)
    if any(key in form for key in ("interval_seconds", "quiet_hours_enabled", "quiet_hours_start", "quiet_hours_end")):
        quiet_on = "quiet_hours_enabled" in form
        options["quiet_hours_enabled"] = quiet_on
        if quiet_on:
            q_start = _first(form, "quiet_hours_start") or "00:00"
            q_end = _first(form, "quiet_hours_end") or "08:00"
            if not TIME_PATTERN.fullmatch(q_start) or not TIME_PATTERN.fullmatch(q_end) or q_start == q_end:
                raise ValueError("Genel gece sessizliği saatleri geçersiz.")
            options["quiet_hours_start"] = q_start
            options["quiet_hours_end"] = q_end


HTTP_WARNING = "HTTP (şifresiz bağlantı)"


def supported_sites_text() -> str:
    return ", ".join(SITE_LABELS.values())


def bulk_toolbar() -> str:
    """Selection controls that only fill the existing card fields; saving stays the single apply step."""
    priorities = "".join(f"<option value='{value}'>{escape(PRIORITY_LABELS[value])}</option>" for value in CARD_PRIORITIES)
    return (
        "<section class='settings-section bulk-tools' data-bulk-tools><h2>Toplu işlem</h2>"
        "<div class='bulk-row'><span class='bulk-count' data-bulk-count>0 seçili</span></div>"
        "<div class='bulk-row'><button class='button secondary' type='button' data-bulk-active='1'>Aktif yap</button>"
        "<button class='button secondary' type='button' data-bulk-active='0'>Pasif yap</button>"
        f"<select data-bulk-priority aria-label='Öncelik'>{priorities}</select>"
        "<button class='button secondary' type='button' data-bulk-set-priority>Önceliği uygula</button></div>"
        "</section>"
    )


def _site_groups(watches, known_titles, steps=None, known_prices=None) -> str:
    return "".join(
        f"<details class='site-group' data-site-group><summary>{escape(label)}<span class='site-count'>{len(cards)}</span></summary>"
        f"<div class='site-cards'>{''.join(watch_form(item, index, known_titles, steps, known_prices) for index, item in cards)}</div></details>"
        for label, cards in sites_in_order(watches)
    )


def render_settings_page(base: str, params: Dict[str, List[str]], *, lock_button: str = "", pin_change: str = "",
                         open_http: bool = False) -> bytes:
    options = read_options()
    known_titles = stored_watch_titles()
    known_prices = stored_watch_prices()
    watches = _as_list(options.get("takip_edilenler"))
    new_index = len(watches)
    notice = render_notice(params.get("saved", [""])[0], params.get("msg", [""])[0])
    http_notice = render_notice("warn", HTTP_WARNING) if open_http else ""
    body = (
        f"<h2 class='page-heading'>Ayarlar</h2>{http_notice}{notice}"
        f"<form id='settings-form' method='post' action='{escape(link(base, 'settings/save'), quote=True)}' "
        f"data-check-card-path='{escape(link(base, 'settings/check-card'), quote=True)}' data-settings-save>"
        "<input type='hidden' name='operation' value='update_existing'>"
        "<input type='hidden' name='watch_order' data-watch-order>"
        f"<input type='hidden' name='watches_count' id='watches-count' value='{new_index + 1}'>"
        "<section class='settings-section'><h2>Yeni takip</h2>"
        f"{new_watch_form(new_index, link(base, 'settings/check'))}<div class='queued-watches' data-queued-list></div></section>"
        "<section class='settings-section'><h2>Takip edilenler</h2>"
        "<input id='watch-search' type='search' placeholder='Ara' aria-label='Takip edilenlerde ara' autocomplete='off'>"
        "<div class='status-filter' data-status-filter>"
        "<button type='button' data-status='all' aria-pressed='true'>Tümü</button>"
        "<button type='button' data-status='active' aria-pressed='false'>Aktif</button>"
        "<button type='button' data-status='passive' aria-pressed='false'>Pasif</button>"
        "<button type='button' data-status='silent' aria-pressed='false'>Sessiz</button>"
        "<button type='button' data-status='archive' aria-pressed='false'>Arşiv</button>"
        "</div>"
        f"{_site_groups(watches, known_titles, test_steps(), known_prices)}</section>"
        + bulk_toolbar()
        + _telegram_section(options)
        + _timing_section(options)
        + "</form>"
        + _card_backup_section(base)
        + render_tool_actions(base, pin_change
                                 + "<span class='apply-group'><button class='button discard-button' type='button' data-discard>Vazgeç</button>"
                                 "<button class='button primary apply-button' type='submit' form='settings-form' data-apply>Değişiklikleri uygula</button></span>")
    )
    overlay = ("<div id='saving-overlay' class='saving-overlay' hidden><div class='saving-dialog'><div class='saving-spinner'></div>"
               "<h2 id='saving-title'>Ayarlar kaydediliyor</h2><p id='saving-message'>Kaydediliyor, Hermes yeniden başlıyor…</p></div></div>")
    script = f"<script src='{escape(link(base, 'settings.js'), quote=True)}?v={escape(APP_VERSION)}' defer></script>"
    return render_page(base, "settings", "Hermes Ayarlar", body, body_class="public ov settings-page", after_main=overlay,
                       scripts=confirm_script_tag(base) + script, topbar_extra=lock_button)


def render_restart_page(base: str, params: Dict[str, List[str]]) -> bytes:
    message = params.get("msg", ["Ayarlar kaydedildi. Hermes yeniden başlatılıyor."])[0]
    # After a save or restart the in-memory PIN session is gone, so returning to the settings page would only show
    # the lock screen. The home page is open to everyone; "return_to_main=0" still selects the settings page.
    return_to_main = params.get("return_to_main", ["1"])[0] != "0"
    destination = link(base, "") if return_to_main else link(base, "settings")
    body = (
        "<h2 class='page-heading'>Hermes yeniden başlatılıyor</h2>"
        f"<p class='notice notice-ok'>{escape(message)}</p>"
        "<p class='footer-note' id='restart-status'>Hazırlanıyor... Birkaç saniye içinde bağlantı kontrolü başlayacak.</p>"
        f"<div class='actions'><a class='button secondary' href='{escape(destination, quote=True)}'>"
        f"{'Ana ekrana dön' if return_to_main else 'Ayarlar ekranına dön'}</a></div>"
    )
    script = (f"<script id='hermes-restart-script' src='{escape(link(base, 'restart.js'), quote=True)}?v={escape(APP_VERSION)}' defer "
              f"data-boot-id='{escape(PROCESS_BOOT_ID, quote=True)}' "
              f"data-settings-path='{escape(link(base, 'settings'), quote=True)}' data-return-path='{escape(destination, quote=True)}' "
              f"data-health-path='{escape(link(base, 'health'), quote=True)}'></script>")
    return render_page(base, "settings", "Hermes yeniden başlatılıyor", body, body_class="public ov", scripts=script)


# -- saving ---------------------------------------------------------------------------


def _price_from_form(value, label: str = "Hedef fiyat") -> int:
    try:
        return int(parse_decimal(value))
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"{label} geçersiz: {value!r}") from exc


def _card_context(index: int, name: str, urls: List[str]) -> str:
    identity = name or (urls[0] if urls else "yeni kayıt")
    return f"Takip {index + 1} ({identity[:93] + '...' if len(identity) > 96 else identity})"


def _require_valid_card(context: str, name: str, target: str, urls: List[str]) -> None:
    for url in urls:
        try:
            detect_site_from_url(url)
        except HermesError as exc:
            raise ValueError(f"{context}: {exc}. Desteklenen siteler: {supported_sites_text()}.") from exc
    missing = [label for label, value in (("hedef fiyat", target), ("en az bir link", urls)) if not value]
    if missing:
        raise ValueError(f"{context}: {', '.join(missing)} alanı zorunlu.")
    if not name and any(watch_name_required_for_url(url) for url in urls):
        raise ValueError(f"{context}: bu bağlantı bir arama sayfası. Arama sonuçlarını doğru filtrelemek için "
                         "Ad alanı zorunlu; örneğin ürün modelini yazmalısın.")


def build_watch(form: Dict[str, List[str]], index: int) -> Optional[Dict[str, Any]]:
    prefix = f"watches_{index}_"
    name = _first(form, prefix + "name")
    target = _first(form, prefix + "target_price")
    minimum_price = _first(form, prefix + "minimum_price")
    size = _first(form, prefix + "size")
    variant_filter = format_variant_filter(parse_variant_filter(_first(form, prefix + "variant_filter")))
    exclude_terms = _first(form, prefix + "exclude_terms")
    urls = list(dict.fromkeys(url for field in WATCH_URL_FIELDS if (url := _first(form, prefix + field))))
    if not any([target, size, *urls]):
        return None
    priority = _first(form, prefix + "priority", DEFAULT_PRIORITY).casefold()
    if priority == "cycle":  # an already-open pre-update form can still save safely
        priority = normalize_priority(priority)
    if priority not in PRIORITIES or priority not in site_priorities(_watch_site(
            {field: _first(form, prefix + field) for field in WATCH_URL_FIELDS})):
        raise ValueError(f"{_card_context(index, name, [])}: öncelik geçersiz.")
    _require_valid_card(_card_context(index, name, urls), name, target, urls)
    target_int = _price_from_form(target)
    if target_int <= 0:
        raise ValueError(f"{_card_context(index, name, urls)}: hedef fiyat sıfırdan büyük olmalı.")
    item: Dict[str, Any] = {
        "id": _first(form, prefix + "id") or uuid.uuid4().hex,
        "name": name,
        "target_price": target_int,
        # Choosing variant values reads the variant family.
        "include_variations": prefix + "include_variations" in form or bool(variant_filter),
        "priority": priority,
        "official_seller_only": prefix + "official_seller_only" in form,
        "active": prefix + "active" in form,
    }
    if prefix + "silent" in form:
        item["silent"] = True
    if prefix + "test_mode" in form:
        item["test_mode"] = True
    if prefix + "notify_on_stock" in form:
        item["notify_on_stock"] = True
    smart_drop_raw = _first(form, prefix + "smart_drop_percent")
    if smart_drop_raw:
        try:
            smart_drop_val = int(smart_drop_raw)
        except ValueError as exc:
            raise ValueError(f"{_card_context(index, name, urls)}: akıllı düşüş yüzdesi 1 ile 90 arasında olmalı.") from exc
        if not 1 <= smart_drop_val <= 90:
            raise ValueError(f"{_card_context(index, name, urls)}: akıllı düşüş yüzdesi 1 ile 90 arasında olmalı.")
        item["smart_drop_percent"] = smart_drop_val
    if prefix + "smart_low_90d" in form:
        item["smart_low_90d"] = True
    near_raw = _first(form, prefix + "near_target_percent")
    if near_raw:
        try:
            near_val = int(near_raw)
        except ValueError as exc:
            raise ValueError(f"{_card_context(index, name, urls)}: hedefe yakın yüzdesi 1 ile 20 arasında olmalı.") from exc
        if not 1 <= near_val <= 20:
            raise ValueError(f"{_card_context(index, name, urls)}: hedefe yakın yüzdesi 1 ile 20 arasında olmalı.")
        item["near_target_percent"] = near_val
    if prefix + "archived" in form:
        item["archived"] = True
        purchased_raw = _first(form, prefix + "purchased_price")
        if purchased_raw:
            item["purchased_price"] = _price_from_form(purchased_raw, "Aldığım fiyat")
        if prefix + "return_guard_14d" in form:
            guard_until = _first(form, prefix + "return_guard_until")
            item["return_guard_until"] = guard_until or (local_now().date() + timedelta(days=14)).isoformat()
    if minimum_price:
        min_int = _price_from_form(minimum_price, "Minimum fiyat")
        if min_int < 0 or min_int > target_int:
            raise ValueError(f"{_card_context(index, name, urls)}: minimum fiyat 0 ile hedef fiyat arasında olmalı.")
        item["minimum_price"] = min_int
    if exclude_terms:
        item["exclude_terms"] = exclude_terms
    if prefix + "night_mode" in form:
        night_start = _first(form, prefix + "night_start") or "23:00"
        night_end = _first(form, prefix + "night_end") or "07:00"
        if not TIME_PATTERN.fullmatch(night_start) or not TIME_PATTERN.fullmatch(night_end) or night_start == night_end:
            raise ValueError(f"{_card_context(index, name, urls)}: gece modu saatleri geçersiz.")
        item.update(night_mode=True, night_start=night_start, night_end=night_end)
    if size:
        item["size"] = size
    if variant_filter:
        item["variant_filter"] = variant_filter
    for number, url in enumerate(urls, start=1):
        item[f"url_{number}"] = url
    return item


def _watch_count(form: Dict[str, List[str]]) -> int:
    """Posted card count, bounded so a forged value cannot spin the loop."""
    try:
        count = int(_first(form, "watches_count", "0") or 0)
    except ValueError as exc:
        raise ValueError("Takip sayısı geçersiz.") from exc
    if not 0 <= count <= MAX_WATCH_CARDS:
        raise ValueError(f"Takip sayısı geçersiz (en fazla {MAX_WATCH_CARDS}).")
    return count


def _require_matching_id(form: Dict[str, List[str]], index: int, existing_watches: List[Dict[str, Any]]) -> None:
    """The card the page names must still be the one stored at that position."""
    posted = _first(form, f"watches_{index}_id") or _first(form, "watch_id")
    if posted and (index >= len(existing_watches) or str(existing_watches[index].get("id") or "") != posted):
        raise ValueError(STALE_PAGE_MESSAGE)


def _require_current_list(form: Dict[str, List[str]], count: int, existing_watches: List[Dict[str, Any]]) -> None:
    """A whole-page save is refused when the stored list is no longer the one the page showed."""
    posted_ids = [_first(form, f"watches_{index}_id") for index in range(count)]
    if not any(posted_ids):
        return  # an older page or a bare API call without card ids
    for index, posted in enumerate(posted_ids):
        if posted:
            _require_matching_id(form, index, existing_watches)
    known = {posted for posted in posted_ids if posted}
    if any(str(item.get("id") or "") not in known for item in existing_watches):
        raise ValueError(STALE_PAGE_MESSAGE)


def build_watches(form: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    watches = []
    for index in range(_watch_count(form)):
        if _first(form, f"watches_{index}_delete") in {"1", "true", "on", "yes"}:
            continue
        item = build_watch(form, index)
        if item:
            watches.append(item)
    return watches


def _posted_watch_index(form) -> str:
    """The one watch card present in a standalone update form."""
    indices = {match.group(1) for field_name in form if (match := re.match(r"^watches_(\d+)_", str(field_name)))}
    return indices.pop() if len(indices) == 1 else ""


def _update_telegram_options(options: Dict[str, Any], form) -> None:
    options["telegram_enabled"] = "telegram_enabled" in form
    # An unchecked box is simply absent from the posted form.
    options["telegram_saved_messages_enabled"] = "telegram_saved_messages_enabled" in form
    token = _first(form, "telegram_bot_token")
    if token:
        if not re.fullmatch(r"\d+:[A-Za-z0-9_-]{20,}", token):
            raise ValueError("Bot erişim anahtarı geçersiz. BotFather'ın verdiği anahtarı eksiksiz gir.")
        options["telegram_bot_token"] = token
    for key in ("api_id", "phone_number"):
        options[key] = _first(form, key)
    for secret_key in ("api_hash", "verification_code"):
        submitted = _first(form, secret_key)
        if submitted:
            options[secret_key] = submitted
    options["session_name"] = _first(form, "session_name", "telegram_keyword_alert") or "telegram_keyword_alert"
    options["channels"] = _list_from_text(_first(form, "channels")) or list(DEFAULT_TELEGRAM_CHANNELS)
    options["keywords"] = _list_from_text(_first(form, "keywords"))
    options["exclude_keywords"] = _list_from_text(_first(form, "exclude_keywords"))


def apply_settings_operation(existing_options: Dict[str, Any], form: Dict[str, List[str]]):
    """Return the complete new option set and a message for the user."""
    source = options_with_defaults(existing_options if isinstance(existing_options, dict) else {})
    existing_watches = [dict(item) for item in _as_list(source.get("takip_edilenler")) if isinstance(item, dict)]
    options = options_with_defaults(source)
    operation = _first(form, "operation", "update_existing")
    delete_index = _first(form, "delete_watch_index")
    update_index = _first(form, "update_watch_index", _first(form, "watch_index"))
    # A cached older page could submit a new-watch form as an update without an
    # index. Treat it as the addition it was meant to be.
    if operation == "update_watch" and update_index == "" and _first(form, "watch_index") == "":
        operation = "add_watch"
    if operation == "delete_watch" and delete_index == "":
        delete_index = _first(form, "watch_index")
    if update_index == "" and operation == "update_watch":
        update_index = _posted_watch_index(form)

    if delete_index != "":
        return _delete_watch(options, form, existing_watches, delete_index)
    if update_index != "":
        return _update_watch(options, form, existing_watches, update_index)
    if operation == "update_existing":
        return _update_all_watches(options, form, existing_watches)
    if operation == "add_watch":
        return _add_watch(options, form, existing_watches)
    if operation == "update_telegram":
        _update_telegram_options(options, form)
        return options, "Telegram ayarları güncellendi."
    raise ValueError("Bilinmeyen ayar kaydetme işlemi.")


def _watch_position(raw_index: str, existing_watches, invalid: str, missing: str) -> int:
    try:
        index = int(raw_index)
    except ValueError as exc:
        raise ValueError(invalid) from exc
    if not 0 <= index < len(existing_watches):
        raise ValueError(missing)
    return index


def _delete_watch(options, form, existing_watches, delete_index):
    index = _watch_position(delete_index, existing_watches, "Silinecek takip kaydı geçersiz.",
                            "Silinecek takip kaydı bulunamadı.")
    _require_matching_id(form, index, existing_watches)
    removed = existing_watches.pop(index)
    options["takip_edilenler"] = existing_watches
    return options, f"{str(removed.get('name') or '').strip() or f'Takip {index + 1}'} takip kaydı silindi."


def _update_watch(options, form, existing_watches, update_index):
    index = _watch_position(update_index, existing_watches, "Güncellenecek takip kaydı geçersiz.",
                            "Güncellenecek takip kaydı bulunamadı.")
    _require_matching_id(form, index, existing_watches)
    updated = build_watch(form, index)
    if not updated:
        raise ValueError(f"Takip {index + 1}: hedef fiyat ve en az bir link alanı zorunlu.")
    updated["id"] = existing_watches[index]["id"]
    updated["check_now_token"] = utc_now()
    existing_watches[index] = updated
    options["takip_edilenler"] = existing_watches
    return options, f"{watch_display_name(updated, index, {})} takip kaydı güncellendi."


def _update_all_watches(options, form, existing_watches):
    built = []
    count = _watch_count(form)
    _require_current_list(form, count, existing_watches)
    for index in range(count):
        if _first(form, f"watches_{index}_delete") in {"1", "true", "on", "yes"}:
            continue
        item = build_watch(form, index)
        if item:
            if index < len(existing_watches):
                item["id"] = existing_watches[index]["id"]
            built.append(item)
    # The page lists the newest card first; a dragged order is saved oldest first (new cards stay newest).
    shown = [card_id for card_id in _first(form, "watch_order").split(",") if card_id]
    if shown:
        rank = {card_id: position for position, card_id in enumerate(reversed(shown))}
        built.sort(key=lambda item: rank.get(str(item.get("id") or ""), len(rank)))
    options["takip_edilenler"] = built
    _update_telegram_options(options, form)
    _update_timing_options(options, form)
    return options, "Ayarlar kaydedildi."


def _add_watch(options, form, existing_watches):
    new_watches = build_watches(form)
    if len(new_watches) != 1:
        raise ValueError("Yeni takip eklemek için hedef fiyat ve en az bir link alanı zorunlu."
                         if not new_watches else "Yeni takip ekleme formunda yalnızca bir kayıt bulunmalı.")
    new_watches[0]["check_now_token"] = utc_now()
    options["takip_edilenler"] = existing_watches + new_watches
    return options, "Yeni takip kaydı eklendi."


def _card_backup_section(base: str) -> str:
    return (
        "<section class='settings-section card-backup'><h2>Kart listesi yedeği</h2>"
        "<details><summary>Kart yedekleme ve geri yükleme</summary><div class='form-grid'>"
        "<p class='backup-note' style='grid-column:1/-1'>Yalnızca takip kartlarını indirir; şifre, PIN ve Telegram anahtarları dosyaya konmaz.</p>"
        "<div class='backup-row' style='grid-column:1/-1'>"
        f"<a class='button secondary' href='{escape(link(base, 'settings/export-cards'), quote=True)}' download>Kart listesini indir (JSON)</a>"
        f"<form class='card-import-form' method='post' action='{escape(link(base, 'settings/import-cards'), quote=True)}' data-import-form>"
        "<input type='file' accept='.json,application/json' data-import-file aria-label='Kart yedek dosyası'>"
        "<select name='mode' data-import-mode aria-label='Yükleme modu'>"
        "<option value='merge'>Sadece eksikleri ekle (birleştir)</option>"
        "<option value='replace'>Mevcut listeyi değiştir</option>"
        "</select>"
        "<input type='hidden' name='cards_json' data-import-json>"
        "<button class='button secondary' type='submit' data-import-submit>Yedekten yükle</button>"
        "</form></div></div></details></section>"
    )


EXPORTABLE_CARD_KEYS = (
    "id", "name", "target_price", "minimum_price", "exclude_terms", "size", "variant_filter",
    "night_mode", "night_start", "night_end", "include_variations", "priority",
    "official_seller_only", "url_1", "url_2", "url_3", "url_4", "url_5",
    "active", "silent", "test_mode", "notify_on_stock", "smart_drop_percent", "smart_low_90d",
    "near_target_percent", "archived", "purchased_price", "return_guard_until",
)


def export_cards_payload(options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Export only sanitized tracking cards; never include credentials or tokens."""
    source = options_with_defaults(read_options() if options is None else options)
    cards = [
        {key: item[key] for key in EXPORTABLE_CARD_KEYS if key in item}
        for item in _as_list(source.get("takip_edilenler"))
        if isinstance(item, dict)
    ]
    return {
        "format": "hermes-cards-v1",
        "exported_at": utc_now(),
        "app_version": APP_VERSION,
        "card_count": len(cards),
        "takip_edilenler": cards,
    }


def _sanitize_imported_card(raw: Any, index: int) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"Yedekteki {index + 1}. kart geçersiz.")
    urls = list(dict.fromkeys(str(raw.get(field) or "").strip() for field in WATCH_URL_FIELDS if str(raw.get(field) or "").strip()))
    name = str(raw.get("name") or "").strip()
    target_raw = raw.get("target_price")
    context = _card_context(index, name, urls)
    _require_valid_card(context, name, "" if target_raw is None else str(target_raw), urls)
    target_int = _price_from_form(str(target_raw))
    if target_int <= 0:
        raise ValueError(f"{context}: hedef fiyat sıfırdan büyük olmalı.")
    site = _watch_site({f"url_{i}": u for i, u in enumerate(urls, start=1)})
    priority = site_priority(raw.get("priority"), site)
    variant_filter = format_variant_filter(parse_variant_filter(raw.get("variant_filter")))
    card: Dict[str, Any] = {
        "id": str(raw.get("id") or "").strip() or uuid.uuid4().hex,
        "name": name,
        "target_price": target_int,
        "include_variations": parse_bool(raw.get("include_variations"), default=False) or bool(variant_filter),
        "priority": priority,
        "official_seller_only": parse_bool(raw.get("official_seller_only"), default=False),
        "active": parse_bool(raw.get("active"), default=True),
    }
    if parse_bool(raw.get("silent"), default=False):
        card["silent"] = True
    if parse_bool(raw.get("test_mode"), default=False):
        card["test_mode"] = True
    if parse_bool(raw.get("notify_on_stock"), default=False):
        card["notify_on_stock"] = True
    if raw.get("minimum_price") not in (None, ""):
        min_int = _price_from_form(str(raw.get("minimum_price")), "Minimum fiyat")
        if min_int < 0 or min_int > target_int:
            raise ValueError(f"{context}: minimum fiyat 0 ile hedef fiyat arasında olmalı.")
        card["minimum_price"] = min_int
    if raw.get("exclude_terms"):
        terms = raw.get("exclude_terms")
        card["exclude_terms"] = ", ".join(str(t).strip() for t in terms if str(t).strip()) if isinstance(terms, list) else str(terms).strip()
    if parse_bool(raw.get("night_mode"), default=False):
        night_start = str(raw.get("night_start") or "23:00").strip()
        night_end = str(raw.get("night_end") or "07:00").strip()
        if not TIME_PATTERN.fullmatch(night_start) or not TIME_PATTERN.fullmatch(night_end) or night_start == night_end:
            raise ValueError(f"{context}: gece modu saatleri geçersiz.")
        card.update(night_mode=True, night_start=night_start, night_end=night_end)
    if raw.get("size"):
        card["size"] = str(raw.get("size")).strip()
    if variant_filter:
        card["variant_filter"] = variant_filter
    if raw.get("smart_drop_percent") not in (None, ""):
        try:
            pct = int(raw.get("smart_drop_percent"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{context}: akıllı düşüş yüzdesi 1 ile 90 arasında olmalı.") from exc
        if not 1 <= pct <= 90:
            raise ValueError(f"{context}: akıllı düşüş yüzdesi 1 ile 90 arasında olmalı.")
        card["smart_drop_percent"] = pct
    if parse_bool(raw.get("smart_low_90d"), default=False):
        card["smart_low_90d"] = True
    for number, url in enumerate(urls, start=1):
        card[f"url_{number}"] = url
    return card


def _card_signature(card: Dict[str, Any]) -> tuple:
    urls = tuple(sorted(canonical_tracking_url(u) for u in watch_urls(card)))
    return (urls, str(card.get("size") or "").strip(), str(card.get("variant_filter") or "").strip())


def import_cards_operation(existing_options: Dict[str, Any], raw_json: str, mode: str = "merge"):
    if mode not in {"merge", "replace"}:
        raise ValueError("Geçersiz yükleme modu.")
    try:
        parsed = json.loads(raw_json or "")
    except json.JSONDecodeError as exc:
        raise ValueError("Yedek dosyası okunamadı (geçersiz JSON).") from exc
    raw_cards = parsed.get("takip_edilenler") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_cards, list) or not raw_cards:
        raise ValueError("Yedek dosyasında geçerli bir takip kartı listesi bulunamadı.")
    if len(raw_cards) > MAX_WATCH_CARDS:
        raise ValueError(f"Yedek dosyasında en fazla {MAX_WATCH_CARDS} kart bulunabilir.")
    validated = [_sanitize_imported_card(raw, index) for index, raw in enumerate(raw_cards)]
    options = options_with_defaults(existing_options if isinstance(existing_options, dict) else {})
    existing = [dict(item) for item in _as_list(options.get("takip_edilenler")) if isinstance(item, dict)]
    if mode == "replace":
        options["takip_edilenler"] = validated
        return options, f"{len(validated)} kart yedekten geri yüklendi."
    existing_ids = {str(item.get("id") or "").strip() for item in existing if item.get("id")}
    existing_sigs = {_card_signature(item) for item in existing}
    added = 0
    skipped = 0
    for card in validated:
        sig = _card_signature(card)
        if card["id"] in existing_ids or sig in existing_sigs:
            skipped += 1
            continue
        existing.append(card)
        existing_ids.add(card["id"])
        existing_sigs.add(sig)
        added += 1
    options["takip_edilenler"] = existing
    return options, f"{added} yeni kart eklendi ({skipped} mevcut kart atlandı)."


def handle_cards_import(body: bytes):
    try:
        form = urllib.parse.parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True)
        raw_json = _first(form, "cards_json")
        mode = _first(form, "mode", "merge") or "merge"
        with OPTIONS_LOCK:
            options, change_message = import_cards_operation(read_options(), raw_json, mode)
            save_options_and_restart(options)
        log(f"Kart listesi yedekten yüklendi: {change_message}")
        return True, f"{change_message} Hermes yeniden başlatılıyor."
    except Exception as exc:  # noqa: BLE001
        return False, f"Kartlar yüklenemedi: {exc}"


def handle_settings_save(body: bytes):
    try:
        form = urllib.parse.parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True)
        with OPTIONS_LOCK:  # read, change and save as one step so two saves cannot overwrite each other
            options, change_message = apply_settings_operation(read_options(), form)
            save_options_and_restart(options)
        log("Ayarlar Home Assistant config'e kaydedildi; Hermes yeniden başlatılacak.")
        return True, f"{change_message} Hermes yeniden başlatılıyor; 10-20 saniye sonra sayfayı yenileyebilirsin."
    except Exception as exc:  # noqa: BLE001
        return False, f"Ayarlar kaydedilemedi: {exc}"


def handle_restart():
    """"Hermes'i yeniden başlat": the add-on restarts through Home Assistant, settings unchanged."""
    try:
        schedule_restart()
        log("Panelden yeniden başlatma istendi; Hermes Home Assistant üzerinden yeniden başlatılacak.")
        return True, "Hermes yeniden başlatılıyor; ayarlar değişmedi."
    except Exception as exc:  # noqa: BLE001
        return False, f"Hermes yeniden başlatılamadı: {exc}"


def _distinct_parts(text: str) -> str:
    """"Ürün / Ürün / Siyah" -> "Ürün / Siyah": some sites repeat the name in their variant titles."""
    return " / ".join(dict.fromkeys(part.strip() for part in str(text or "").split(" / ") if part.strip()))


def check_link(url: str, providers) -> Dict[str, Any]:
    """The new-card link check: the site and its live product, variants and choice boxes."""
    url = str(url or "").strip()
    try:
        site = detect_site_from_url(url)
    except HermesError:
        return {"ok": False, "error": "Bu site desteklenmiyor."}
    provider = providers[site]
    result: Dict[str, Any] = {"site": site, "options": list(SITE_OPTIONS[site]),
                              "priorities": [[value, PRIORITY_LABELS[value]] for value in site_priorities(site)], "seller_label": SELLER_LABELS.get(site, ""),
                              "search": watch_name_required_for_url(url)}
    if result["search"]:
        return {**result, "ok": True, "title": "", "variants": [], "dimensions": {}, "defaults": {}}
    if getattr(provider, "backs_off_on_protection", False):
        state = load_json(STATE_PATH, {})
        remaining = state_ops.guard_remaining_seconds(state if isinstance(state, dict) else {}, state_ops.site_guard_key(site))
        if remaining > 0:
            minutes = max(1, math.ceil(remaining / 60))
            log(f"Link kontrolü mola nedeniyle atlandı: {site_label(site)} | kalan={minutes} dk")
            return {**result, "ok": False, "error": f"{site_label(site)} şu an erişim molasında ({minutes} dk kaldı); mola bitince tekrar dene."}
    try:
        with traffic.bind(site), requests.Session() as session:
            preview = provider.inspect(url, ReadContext(timeout=DEFAULT_REQUEST_TIMEOUT_SECONDS, session=session))
    except Exception as exc:  # noqa: BLE001
        log(f"Link kontrolü okunamadı: {site_label(site)} | {exc}")
        return {**result, "ok": False, "error": f"Sayfa okunamadı: {exc}"}
    return {
        **result,
        "ok": True,
        "title": _distinct_parts(preview.title),
        "variants": [{"label": _distinct_parts(variant.label), "price": format_tl(variant.price, with_currency=True) if variant.price is not None else "",
                      "in_stock": variant.in_stock, "attributes": variant.attributes} for variant in preview.variants],
        "variant_prices": [{"price": str(variant.price) if variant.price is not None else "",
                            "in_stock": variant.in_stock, "attributes": variant.attributes} for variant in preview.variants],
        "dimensions": preview.dimensions,
        "defaults": preview.defaults,
    }


# A link check can take minutes (a Hepsiburada family reads every variant page), longer than Home
# Assistant's ingress waits for one answer. It runs in the background; the page asks for the result.
_CHECKS: Dict[str, Dict[str, Any]] = {}
_CHECKS_LOCK = threading.Lock()
CHECK_KEEP_SECONDS = 600


def start_link_check(url: str, providers) -> str:
    job = uuid.uuid4().hex
    now = time.monotonic()
    with _CHECKS_LOCK:
        for old in [key for key, entry in _CHECKS.items() if now - entry["started"] > CHECK_KEEP_SECONDS]:
            _CHECKS.pop(old)
        _CHECKS[job] = {"started": now, "result": None}

    def run():
        result = check_link(url, providers)
        with _CHECKS_LOCK:
            if job in _CHECKS:
                _CHECKS[job]["result"] = result

    threading.Thread(target=run, name="hermes-link-check", daemon=True).start()
    return job


def link_check_result(job: str) -> Dict[str, Any]:
    with _CHECKS_LOCK:
        entry = _CHECKS.get(job)
        if entry is None:
            return {"ok": False, "error": "Kontrol bulunamadı; tekrar dene."}
        if entry["result"] is None:
            return {"pending": True, "seconds": int(time.monotonic() - entry["started"])}
        return _CHECKS.pop(job)["result"]
