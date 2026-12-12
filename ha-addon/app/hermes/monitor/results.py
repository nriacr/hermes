"""Validated offer evaluation, notification decisions and incremental publication."""

import math
import time
import hashlib
import json
from typing import TYPE_CHECKING

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import chain
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field, asdict

from ..cart import CartQueue
from ..errors import HermesError, EmptySearchResultsHermesError, OutOfStockHermesError, error_status
from ..history import read_prices
from ..logging_utils import log
from ..models import OfferResult, PriceSummaryRow, WatchRule
from ..pricestats import MIN_HISTORY_DAYS, window_stats
from ..providers.base import Provider, WatchRead, excluded_term_in_title
from ..utils import (
    SystemLoad,
    canonical_tracking_url,
    format_tl,
    local_now,
    normalize_offer_text,
    parse_iso_datetime,
    site_label,
    utc_now,
)
from ..constants import PRIORITY_LABELS
from . import alerts, scheduling, state as state_ops, summary
from .state import offer_key as make_offer_key, watch_key as make_watch_key


if TYPE_CHECKING:
    from .cycle import CycleRun

NO_RESULTS_RECHECK_SECONDS = 5 * 60
# While nothing but its timestamps changed, the whole state is committed at most this often.
STATE_SNAPSHOT_EVERY_SECONDS = 60
TIMESTAMP_FIELDS = ("last_price_checked_at", "last_checked_at")
EXTREME_DROP_RATIO = Decimal("0.30")
EXTREME_DROP_CONFIRM_WINDOW_SECONDS = 15 * 60
EXTREME_DROP_RECHECK_DELAY_SECONDS = 5


def _without_times(entry: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in entry.items() if key not in TIMESTAMP_FIELDS}

def skipped_offer_reason(watch: WatchRule, offer: OfferResult, display_name: str) -> str:
    if watch.minimum_price is not None and offer.price < watch.minimum_price:
        return (f"minimum fiyat filtresi: {format_tl(offer.price, with_currency=True)} < "
                f"{format_tl(watch.minimum_price, with_currency=True)}")
    excluded_term = excluded_term_in_title(watch, display_name)
    return f"hariç tut filtresi: {excluded_term}" if excluded_term else ""


def is_normal_empty_result(exc: BaseException) -> bool:
    """A valid search or product page without a matching offer is not an error."""
    return isinstance(exc, EmptySearchResultsHermesError)


@dataclass
class RecordedOffers:
    """The watch entry (after a stock-return notice) and the offers read for it."""

    entry: Dict[str, Any]
    search_group: str = ""
    search_group_label: str = ""
    offer_keys: List[str] = field(default_factory=list)
    needs_extreme_recheck: bool = False
    alerted_offer_keys: set = field(default_factory=set)


class ResultRecorder:
    def __init__(self, monitor):
        self.monitor = monitor

        self.config = monitor.config
        self.files = monitor.files
        self.history = monitor.history
        self.notifier = monitor.delivery
        self._lock = monitor._lock
        self.save_state = monitor.save_state

    def _notify(self, title: str, message: str, url: str) -> bool:
        """Persist a warning; its delivery is independent of the price read."""
        try:
            self.notifier.send(title, message, url, quiet=True)
            return True
        except Exception as exc:  # noqa: BLE001
            log(f"Bildirim gönderilemedi, sonraki çevrimde yeniden denenecek: {title} | {exc}")
            return False


    @staticmethod
    def _begin_rows(run: "CycleRun", key: str) -> None:
        """Forget the rows this watch put on the table earlier in the cycle (it is read or planned again)."""
        mine = run.rows_of.pop(key, None)
        if mine:
            gone = {id(row) for row in mine[0] + mine[1]}
            run.summary_rows[:] = [row for row in run.summary_rows if id(row) not in gone]
            run.stock_rows[:] = [row for row in run.stock_rows if id(row) not in gone]


    @staticmethod
    def _add_rows(run: "CycleRun", key: str, summary_rows=(), stock_rows=()) -> None:
        mine = run.rows_of.setdefault(key, ([], []))
        mine[0].extend(summary_rows)
        mine[1].extend(stock_rows)
        run.summary_rows.extend(summary_rows)
        run.stock_rows.extend(stock_rows)


    def _guarded(self, run: "CycleRun", watch: WatchRule, key: str, entry: Dict[str, Any], seller: str) -> bool:
        """True while the site is paused after a protection page; the watch keeps its last result."""
        guard_key = state_ops.site_guard_key(watch.site)
        remaining = state_ops.guard_remaining_seconds(run.state, guard_key)
        if remaining <= 0:
            return False
        self._begin_rows(run, key)
        self._add_rows(run, key, summary.cached_summary_rows(watch, key, run.state, seller),
                       summary.cached_stock_rows(watch, entry, seller))
        self._log_pause(run, guard_key, seller, remaining)
        return True


    @staticmethod
    def _log_pause(run: "CycleRun", guard_key: str, seller: str, remaining: int) -> None:
        """One line a minute while a site is paused."""
        guard = state_ops.guard_store(run.state).get(guard_key, {})
        last_logged = parse_iso_datetime(guard.get("last_skip_logged_at"))
        if not last_logged or (local_now().astimezone(timezone.utc) - last_logged).total_seconds() >= 60:
            guard["last_skip_logged_at"] = utc_now()
            log(f"{seller} erişim molasında ({guard.get('kind', 'captcha')}): tüm {seller} kartları bekliyor | "
                f"kalan={max(1, math.ceil(remaining / 60))} dk")


    def _stock_return(self, provider: Provider, watch: WatchRule, entry: Dict[str, Any], seller: str, offers):
        """Notify once when a product that was out of stock is available again."""
        if not (provider.notifies_stock(watch) and entry.get("last_out_of_stock_at")):
            return offers, entry, False
        offers = list(offers)
        if not offers:
            return offers, entry, False

        return offers, entry, True

    def _global_quiet_active(self) -> bool:
        cfg = self.monitor.config
        if not getattr(cfg, "quiet_hours_enabled", False):
            return False
        start = str(getattr(cfg, "quiet_hours_start", "00:00") or "00:00").strip()
        end = str(getattr(cfg, "quiet_hours_end", "08:00") or "08:00").strip()
        if start == end:
            return False
        hhmm = local_now().strftime("%H:%M")
        return (start <= hhmm < end) if start < end else (hhmm >= start or hhmm < end)

    @staticmethod
    def _cooldown_24h_passed(offer_entry: Dict[str, Any], field: str) -> bool:
        prev = parse_iso_datetime(offer_entry.get(field))
        if not prev:
            return True
        return (datetime.now(timezone.utc) - prev.astimezone(timezone.utc)).total_seconds() >= 24 * 3600

    def _price_context_note(self, item_key: str, price: Decimal) -> str:
        """Short 90-day average / all-time-low context for Pushover target alerts."""
        raw_points = read_prices(self.files.database, item_key)
        if not raw_points:
            return ""
        points = [(dt, float(p)) for dt, p in raw_points]
        parts: List[str] = []
        stats90 = window_stats(points, local_now(), days=90)
        if stats90 is not None and stats90.days >= MIN_HISTORY_DAYS and stats90.average > 0 and float(price) < stats90.average:
            pct = round((1.0 - float(price) / stats90.average) * 100, 1)
            if pct >= 1:
                parts.append(f"90g ortalamasının %{str(pct).replace('.', ',')} altında")
        all_low = min(p for _, p in points)
        if float(price) <= all_low:
            parts.append("Tüm zamanların en düşüğü!")
        return " · ".join(parts)

    def _smart_drop_reason(self, provider: Provider, watch: WatchRule, item_key: str,
                           offer_entry: Dict[str, Any], offer: OfferResult) -> str:
        """Return Turkish alert reason when a non-target-hit price triggers 30d/90d smart drop."""
        if not provider.allows_smart_alerts or not (watch.smart_drop_percent or watch.smart_low_90d):
            return ""
        if offer.price <= watch.target_price or state_ops.is_absurd_price(offer_entry, offer.price, watch.target_price):
            return ""
        if not state_ops.should_smart_alert(offer_entry, offer.price, offer.is_warehouse):
            return ""
        raw_points = read_prices(self.files.database, item_key)
        if not raw_points:
            return ""
        points = [(dt, float(price)) for dt, price in raw_points]
        now = local_now()
        reasons: List[str] = []
        if watch.smart_drop_percent:
            stats30 = window_stats(points, now, days=30)
            if stats30 is not None and stats30.days >= MIN_HISTORY_DAYS and stats30.average > 0:
                avg_dec = Decimal(str(stats30.average))
                threshold = avg_dec * Decimal(100 - watch.smart_drop_percent) / Decimal(100)
                if offer.price <= threshold:
                    pct = round((1.0 - float(offer.price) / stats30.average) * 100, 1)
                    pct_text = str(pct).replace(".", ",")
                    reasons.append(f"Son 30 gün ortalamasının %{pct_text} altında (ort. {format_tl(avg_dec, with_currency=True)})")
        if watch.smart_low_90d:
            stats90 = window_stats(points, now, days=90)
            if stats90 is not None and stats90.days >= MIN_HISTORY_DAYS and stats90.low > 0:
                low_dec = Decimal(str(stats90.low))
                if offer.price < low_dec:
                    reasons.append(f"Son 90 günün en düşük fiyatı (önceki dip: {format_tl(low_dec, with_currency=True)})")
        return " · ".join(reasons)


    def _record_offers(self, run: "CycleRun", provider: Provider, watch: WatchRule, entry: Dict[str, Any],
                       seller: str, offers) -> "RecordedOffers":
        """Record streamed offers; network reads and notifications stay outside the lock."""
        state = run.state
        key = make_watch_key(watch)
        offers, entry, stock_return_sent = self._stock_return(provider, watch, entry, seller, offers)
        offer_iterator = iter(offers)
        first_offer = next(offer_iterator, None)
        group_fallback = str(first_offer.title or "").split(" / ", 1)[0].strip() if first_offer else ""
        recorded = RecordedOffers(entry, *summary.result_group_for_watch(watch, group_fallback))
        for offer in chain([first_offer], offer_iterator) if first_offer else ():
            if not offer.price.is_finite() or offer.price <= 0 or offer.currency != "TRY":
                raise HermesError("Ürün fiyatı veya para birimi doğrulanamadı.")
            display_name = provider.display_title(offer.title or watch.name or watch.url)
            if offer.stock_quantity is not None:
                display_name = f"{display_name} (Stok {offer.stock_quantity})"
            skip_reason = skipped_offer_reason(watch, offer, display_name)
            if skip_reason:
                log(f"Sonuç dikkate alınmadı: {seller} | {display_name} | {skip_reason}")
                continue
            matched_url = offer.url or watch.url
            context = f"{seller} | {display_name}"
            # An offer the provider replays from its own memory keeps the time it was read;
            # it is neither a new price point nor a new alert.
            replayed = offer.checked_at is not None
            price_checked_at = offer.checked_at or datetime.now(timezone.utc).isoformat()
            with self._lock:
                item_key = self._offer_key(state, watch, entry, matched_url, offer.is_warehouse)
                offer_entry = state.get(item_key, {})
                offer_entry = offer_entry if isinstance(offer_entry, dict) else {}
                recorded.offer_keys.append(item_key)
                min_price, max_price = state_ops.sanitized_price_bounds(offer_entry, offer.price, watch.target_price, context)
                price_statements = []
                if not replayed and not state_ops.is_absurd_price(offer_entry, offer.price, watch.target_price):
                    price_statements.append(self.history.price_statement(item_key, watch.site, display_name, offer.price))
                self._add_rows(run, key, [PriceSummaryRow(
                    seller=seller, product_title=display_name, product_url=matched_url, price=offer.price,
                    target_price=watch.target_price, min_price=min_price, max_price=max_price,
                    search_group=recorded.search_group, search_group_label=recorded.search_group_label,
                    is_warehouse=offer.is_warehouse, tracking_id=watch.tracking_id, priority=watch.priority,
                    price_checked_at=price_checked_at,
                )])
                if watch.archived:
                    wants_target_alert = False
                    smart_reason = ""
                    return_guard_alert = (
                        not replayed
                        and watch.purchased_price is not None
                        and watch.purchased_price > 0
                        and offer.price < watch.purchased_price
                        and not state_ops.is_absurd_price(offer_entry, offer.price, watch.purchased_price)
                        and self._cooldown_24h_passed(offer_entry, "last_return_guard_alert_at")
                    )
                    near_target_alert = False
                else:
                    return_guard_alert = False
                    wants_target_alert = not replayed and not stock_return_sent and state_ops.should_alert(
                        offer_entry, offer.price, watch.target_price, offer.is_warehouse)
                    smart_reason = "" if (replayed or stock_return_sent or wants_target_alert) else self._smart_drop_reason(
                        provider, watch, item_key, offer_entry, offer)
                    near_target_alert = (
                        not replayed
                        and not stock_return_sent
                        and not wants_target_alert
                        and not smart_reason
                        and bool(watch.near_target_percent)
                        and watch.target_price > 0
                        and watch.target_price < offer.price <= (watch.target_price * Decimal(100 + int(watch.near_target_percent)) / Decimal(100))
                        and self._cooldown_24h_passed(offer_entry, "last_near_alert_at")
                    )
                wants_alert = wants_target_alert or bool(smart_reason) or return_guard_alert or near_target_alert
                prev_price = state_ops.state_decimal(offer_entry.get("last_price"))
                is_extreme = (
                    wants_alert
                    and prev_price is not None
                    and prev_price > 0
                    and offer.price <= prev_price * EXTREME_DROP_RATIO
                )
                if is_extreme:
                    cand = offer_entry.get("extreme_drop_candidate")
                    cand_at = parse_iso_datetime(cand.get("at")) if isinstance(cand, dict) else None
                    cand_price = state_ops.state_decimal(cand.get("price")) if isinstance(cand, dict) else None
                    fresh_candidate = bool(
                        cand_at
                        and cand_price
                        and cand_price > 0
                        and 0 <= (datetime.now(timezone.utc) - cand_at).total_seconds() <= EXTREME_DROP_CONFIRM_WINDOW_SECONDS
                    )
                    if not fresh_candidate:
                        drop_pct = round((1 - float(offer.price / prev_price)) * 100)
                        log(f"Aşırı fiyat düşüşü doğrulama bekliyor (%{drop_pct}): {seller} | {display_name} | "
                            f"önceki={format_tl(prev_price, with_currency=True)} → "
                            f"okunan={format_tl(offer.price, with_currency=True)} | 1 kez daha kontrol edilecek.")
                        recorded.needs_extreme_recheck = True
                        pending_entry = dict(offer_entry)
                        pending_entry["extreme_drop_candidate"] = {"price": str(offer.price), "at": utc_now()}
                        state[item_key] = pending_entry
                        self.notifier.db.transaction([
                            ("INSERT OR REPLACE INTO snapshots VALUES (?,?)",
                             ("state.json", json.dumps(state, ensure_ascii=False))),
                        ])
                        self.save_state(state, committed=True)
                        # Keep the last verified price on the summary table until confirmation.
                        self._begin_rows(run, key)
                        self._add_rows(run, key, [PriceSummaryRow(
                            seller=seller, product_title=display_name, product_url=matched_url, price=prev_price,
                            target_price=watch.target_price, min_price=min_price, max_price=max_price,
                            search_group=recorded.search_group, search_group_label=recorded.search_group_label,
                            is_warehouse=offer.is_warehouse, tracking_id=watch.tracking_id, priority=watch.priority,
                            price_checked_at=str(offer_entry.get("last_price_checked_at") or price_checked_at),
                        )])
                        continue
                    log(f"Aşırı fiyat düşüşü doğrulandı: {seller} | {display_name} | "
                        f"önceki={format_tl(prev_price, with_currency=True)} → "
                        f"doğrulanan={format_tl(offer.price, with_currency=True)}")
            if replayed:
                with self._lock:
                    state[item_key] = {**offer_entry, "last_price_checked_at": price_checked_at, "last_error": None,
                                       "last_error_status": None, "site": watch.site, "is_warehouse": offer.is_warehouse,
                                       "title": display_name, "url": matched_url, "configured_url": watch.url,
                                       "watch_name": watch.name, "tracking_id": watch.tracking_id, "size": watch.size,
                                       "include_variations": watch.include_variations, "priority": watch.priority,
                                       "search_group": recorded.search_group, "search_group_label": recorded.search_group_label,
                                       "warehouse_evidence": bool(offer.is_warehouse)}
                continue
            price_note = f" | hesap: {offer.price_note}" if offer.price_note and wants_alert else ""
            log(f"Kontrol edildi: {seller} | {display_name} | fiyat={format_tl(offer.price, with_currency=True)} | "
                f"hedef={format_tl(watch.target_price, with_currency=True)}{price_note}")

            alert_queued = wants_alert
            seller_note = f" ({offer.seller})" if offer.seller and (provider.alert_shows_seller or offer.is_warehouse) else ""
            if return_guard_alert and watch.purchased_price is not None:
                diff = watch.purchased_price - offer.price
                title = f"{seller} İade koruması"
                message = (f"Site: {seller}\n{display_name}\n"
                           f"Güncel fiyat: {format_tl(offer.price, with_currency=True)}{seller_note}\n"
                           f"Aldığın fiyat: {format_tl(watch.purchased_price, with_currency=True)} (-{format_tl(diff, with_currency=True)} fark)\n"
                           f"İade koruması bitiş: {watch.return_guard_until}")
            elif near_target_alert:
                gap = offer.price - watch.target_price
                title = f"{seller} Hedefe yaklaştı"
                message = (f"Site: {seller}\n{display_name}\n"
                           f"Güncel fiyat: {format_tl(offer.price, with_currency=True)}{seller_note}\n"
                           f"Hedef fiyat: {format_tl(watch.target_price, with_currency=True)} (hedefe {format_tl(gap, with_currency=True)} kaldı)")
            elif smart_reason:
                title = f"{seller} Depo akıllı düşüş" if offer.is_warehouse else f"{seller} akıllı düşüş alarmı"
                message = (f"Site: {seller}\n{display_name}\n"
                           f"Güncel fiyat: {format_tl(offer.price, with_currency=True)}{seller_note}\n"
                           f"Hedef fiyat: {format_tl(watch.target_price, with_currency=True)}\n"
                           f"Akıllı alarm: {smart_reason}")
            else:
                context_note = self._price_context_note(item_key, offer.price) if alert_queued else ""
                context_line = f"\nFiyat bağlamı: {context_note}" if context_note else ""
                message = (f"Site: {seller}\n{display_name}\n"
                           f"Güncel fiyat: {format_tl(offer.price, with_currency=True)}{seller_note}\n"
                           f"Hedef fiyat: {format_tl(watch.target_price, with_currency=True)}{context_line}")
                title = f"{seller} Depo fırsatı" if offer.is_warehouse else f"{seller} fiyat alarmı"
            with self._lock:
                updated = state_ops.updated_offer_entry(state.get(item_key, offer_entry), offer.price, watch.target_price,
                                                        False, context)
                if not is_extreme and isinstance(offer_entry.get("extreme_drop_candidate"), dict):
                    cand_price = state_ops.state_decimal(offer_entry["extreme_drop_candidate"].get("price"))
                    log(f"Aşırı fiyat düşüşü doğrulanmadı (geçici sapma engellendi): {seller} | {display_name} | "
                        f"aday={format_tl(cand_price, with_currency=True) if cand_price else '?'} → "
                        f"güncel={format_tl(offer.price, with_currency=True)}")
                updated.pop("extreme_drop_candidate", None)
                updated.update({
                    "title": display_name, "url": matched_url, "configured_url": watch.url, "watch_name": watch.name,
                    "tracking_id": watch.tracking_id, "size": watch.size, "site": watch.site,
                    "include_variations": watch.include_variations, "priority": watch.priority,
                    "last_price_checked_at": price_checked_at, "search_group": recorded.search_group,
                    "search_group_label": recorded.search_group_label, "is_warehouse": offer.is_warehouse,
                    "warehouse_evidence": bool(offer.is_warehouse), "source": offer.source or provider.site,
                    "currency": offer.currency, "conditions": offer.conditions, "price_note": offer.price_note, "last_error": None, "last_error_status": None,
                })
                if alert_queued:
                    updated["pending_alert_price"] = str(offer.price)
                    if return_guard_alert:
                        updated["last_return_guard_alert_at"] = utc_now()
                    if near_target_alert:
                        updated["last_near_alert_at"] = utc_now()
                    recorded.alerted_offer_keys.add(item_key)
                state[item_key] = updated
                # The cart job commits with its notification, so it exists only when an alert is queued;
                # its own worker starts at once, in parallel with the Pushover delivery.
                if alert_queued and not smart_reason and not return_guard_alert and not near_target_alert and provider.adds_deals_to_cart:
                    cart_payload = provider.cart_payload(watch, offer, matched_url)
                    if cart_payload:
                        cart_payload['appearance'] = offer_entry.get('last_missing_at', '')
                        cart_payload['title'] = display_name
                        price_statements.append(CartQueue.statement(watch.site, watch.tracking_id, cart_payload))
                persistence_started = time.monotonic()
                try:
                    # Observation and delivery intent commit together before any network send.
                    if alert_queued:
                        quiet_alert = watch.silent or return_guard_alert or near_target_alert or self._global_quiet_active()
                        identity = hashlib.sha256(json.dumps([item_key, str(offer.price),
                            offer_entry.get("last_alerted_at"), offer_entry.get("last_missing_at"),
                            state.get("_meta", {}).get("notification_generation")]).encode()).hexdigest()
                        payload = {"title": title, "message": message, "url": matched_url,
                                   "offer_key": item_key, "price": str(offer.price), "target": str(watch.target_price),
                                   "generation": state.get("_meta", {}).get("notification_generation"),
                                   **({"smart_drop": True} if smart_reason else {}),
                                   **({"return_guard": True} if return_guard_alert else {}),
                                   **({"near_target": True} if near_target_alert else {}),
                                   **({"quiet": True} if quiet_alert else {}),
                                   "opportunity": json.loads(json.dumps([asdict(watch), asdict(offer), display_name, matched_url], default=str))}
                        self.notifier.enqueue(payload, identity, state, price_statements)
                        with self.notifier.db.lock:
                            status = self.notifier.db.connect().execute("SELECT state FROM outbox WHERE id=?", (identity,)).fetchone()[0]
                        if status != "pending":
                            updated.pop("pending_alert_price", None)
                    else:
                        # A read that only moved its timestamps does not rewrite the whole (large) state each time;
                        # any real change, and every cycle end, still commits it. The price row always commits.
                        quiet = _without_times(updated) == _without_times(offer_entry)
                        statements = list(price_statements)
                        if not quiet or self.notifier.db.state_snapshot_age() >= STATE_SNAPSHOT_EVERY_SECONDS:
                            statements.append(("INSERT OR REPLACE INTO snapshots VALUES (?,?)",
                                               ("state.json", json.dumps(state, ensure_ascii=False))))
                        if statements:
                            self.notifier.db.transaction(statements)
                except Exception:
                    state[item_key] = offer_entry
                    self.history._failed = True
                    self._begin_rows(run, key)
                    raise
                self.save_state(state, committed=True)
                summary.save_incremental_summary(self.files.summary, run.summary_rows, run.stock_rows)
                self.monitor._jobs.persist_ms = getattr(self.monitor._jobs, "persist_ms", 0) + round((time.monotonic()-persistence_started)*1000)

        return recorded


    @staticmethod
    def _offer_key(state: Dict[str, Any], watch: WatchRule, entry: Dict[str, Any], url: str, is_warehouse: bool) -> str:
        """Reuse the key of the same canonical offer so history and suppression survive URL changes."""
        canonical = canonical_tracking_url(url)
        for previous_key in entry.get("offer_keys", []) if isinstance(entry.get("offer_keys"), list) else []:
            previous = state.get(previous_key, {})
            if (isinstance(previous, dict) and bool(previous.get("is_warehouse")) == is_warehouse
                    and canonical_tracking_url(previous.get("url", "")) == canonical):
                return previous_key
        return make_offer_key(watch, url, is_warehouse)


    def _watch_fields(self, watch: WatchRule) -> Dict[str, Any]:
        return {
            "site": watch.site, "watch_name": watch.name, "tracking_id": watch.tracking_id,
            "configured_url": watch.url, "size": watch.size, "check_now_token": watch.check_now_token,
            "last_checked_at": utc_now(),
        }


    def _publish_completed(self, run: "CycleRun", watch: WatchRule, removed_price_ids=None) -> None:
        # Rebuild this site's stock from all active watch states. Other cards keep
        # their last positive evidence; obsolete summary-only variants cannot survive.
        stocks = summary.current_stock_rows(self.config.watches, run.state, watch.site)
        summary.save_incremental_summary(self.files.summary, run.summary_rows, stocks,
                                         removed_price_ids=removed_price_ids,
                                         replaced_stock_sellers={site_label(watch.site)})


    def _record_success(self, run: "CycleRun", provider: Provider, watch: WatchRule, key: str, seller: str,
                        recorded: "RecordedOffers", outcome: WatchRead) -> None:
        disappeared = set(recorded.entry.get("offer_keys") or []) - set(recorded.offer_keys)
        for stale_key in disappeared if not (outcome.blocked or outcome.errors) else []:
            stale = run.state.get(stale_key, {})
            if isinstance(stale, dict):
                stale["last_error"] = "Ürün son okumada bulunamadı."
                stale.pop("pending_alert_price", None)
        base = dict(recorded.entry)
        returned_at = base.pop("last_out_of_stock_at", None)
        prev_unavailable = list(base.get("unavailable_variants") or [])
        prev_unavail_at = str(base.get("unavailable_checked_at") or "")
        base.pop("amazon_variant_catalog", None)
        if recorded.needs_extreme_recheck:
            base["extreme_drop_recheck_at"] = (
                datetime.now(timezone.utc) + timedelta(seconds=EXTREME_DROP_RECHECK_DELAY_SECONDS)
            ).isoformat()
        else:
            base.pop("extreme_drop_recheck_at", None)
        run.state[key] = {
            **base,
            **self._watch_fields(watch),
            "include_variations": watch.include_variations,
            "search_group": recorded.search_group,
            "search_group_label": recorded.search_group_label,
            "offer_keys": recorded.offer_keys,
            "last_error": None,
            "last_error_status": None,
            "amazon_partial_result": False,
            "amazon_no_offer_retry_after": None,
            "unavailable_variants": list(outcome.unavailable),
            "unavailable_checked_at": utc_now(),
        }
        stale_ids = summary.cached_offer_ids(watch, key, {**run.state, key: recorded.entry}, seller)
        if returned_at and provider.notifies_stock(watch) and recorded.offer_keys:
            available = [run.state[item] for item in recorded.offer_keys]
            lowest = min(available, key=lambda item: Decimal(item["last_price"]))
            offer_key = next(item for item in recorded.offer_keys if run.state[item] is lowest)
            self.notifier.enqueue({"title": f"{seller} stok alarmı",
                "message": f"Site: {seller}\n{lowest['title']}\nStok yeniden geldi.\nGüncel fiyat: {format_tl(Decimal(lowest['last_price']), with_currency=True)}",
                "url": lowest["url"], "offer_key": offer_key, "price": lowest["last_price"],
                "target": str(watch.target_price), "stock_return": True,
                **({"quiet": True} if watch.silent else {}),
                "generation": run.state.get("_meta", {}).get("notification_generation")},
                hashlib.sha256(f"stock:{key}:{returned_at}".encode()).hexdigest(), run.state)
        elif not returned_at and provider.notifies_stock(watch) and prev_unavailable and recorded.offer_keys:
            unavail_urls = {canonical_tracking_url(str(u.get("product_url") or "")) for u in prev_unavailable if isinstance(u, dict) and u.get("product_url")}
            unavail_titles = {normalize_offer_text(str(u.get("product_title") or "")) for u in prev_unavailable if isinstance(u, dict) and u.get("product_title")}
            returned_keys = [
                item_key for item_key in recorded.offer_keys
                if item_key not in recorded.alerted_offer_keys
                and (
                    canonical_tracking_url(str(run.state[item_key].get("url") or "")) in unavail_urls
                    or normalize_offer_text(str(run.state[item_key].get("title") or "")) in unavail_titles
                )
            ]
            if returned_keys:
                lowest_key = min(returned_keys, key=lambda item_key: Decimal(run.state[item_key]["last_price"]))
                lowest = run.state[lowest_key]
                self.notifier.enqueue({"title": f"{seller} stok alarmı",
                    "message": f"Site: {seller}\n{lowest['title']}\nStok yeniden geldi.\nGüncel fiyat: {format_tl(Decimal(lowest['last_price']), with_currency=True)}",
                    "url": lowest["url"], "offer_key": lowest_key, "price": lowest["last_price"],
                    "target": str(watch.target_price), "stock_return": True,
                    **({"quiet": True} if watch.silent else {}),
                    "generation": run.state.get("_meta", {}).get("notification_generation")},
                    hashlib.sha256(f"stock-var:{key}:{lowest_key}:{prev_unavail_at}".encode()).hexdigest(), run.state)
        self._add_rows(run, key, (), summary.cached_stock_rows(watch, run.state[key], seller))
        self._publish_completed(run, watch, stale_ids)
        if not provider.backs_off_on_protection:
            return
        if outcome.blocked:
            # A block marks the visitor, not the page: the whole site pauses.
            state_ops.note_guard(run.state, state_ops.site_guard_key(watch.site), watch.name or watch.url,
                                 outcome.blocked, seller)
            run.state[key]["last_error"] = str(outcome.blocked)
            run.state[key]["amazon_partial_result"] = True
        else:
            state_ops.clear_guard(run.state, state_ops.site_guard_key(watch.site), seller)


    def _record_out_of_stock(self, run: "CycleRun", provider: Provider, watch: WatchRule, key: str, entry: Dict[str, Any],
                             seller: str, outcome: WatchRead, exc: OutOfStockHermesError) -> None:
        stale_ids = summary.cached_offer_ids(watch, key, run.state, seller)
        for offer_key in entry.get("offer_keys") or []:
            previous = run.state.get(offer_key, {})
            previous = state_ops.reset_alert_after_missing(previous, seller, watch.name or watch.url)
            previous.pop("pending_alert_price", None)
            previous["last_error"] = "Ürün stokta yok."
            run.state[offer_key] = previous
        stock_title = exc.product_title or watch.name or watch.url
        log(f"Stokta yok: {seller} | {stock_title} | {exc}")
        unavailable = list(outcome.unavailable) or [
            {"product_title": stock_title, "product_url": exc.product_url or watch.url, "reason": str(exc)}
        ]
        failed = state_ops.reset_alert_after_missing(dict(entry), seller, stock_title)
        failed.pop("extreme_drop_recheck_at", None)
        failed.update({
            **self._watch_fields(watch),
            "offer_keys": [],
            "last_error": None,
            "last_error_status": None,
            "last_out_of_stock_at": utc_now(),
            "unavailable_variants": unavailable,
            "unavailable_checked_at": utc_now(),
            "amazon_no_offer_retry_after": outcome.retry_after,
        })
        run.state[key] = failed
        stock_rows = summary.cached_stock_rows(watch, failed, seller)
        self._add_rows(run, key, (), stock_rows)
        if provider.backs_off_on_protection:
            state_ops.clear_guard(run.state, state_ops.site_guard_key(watch.site), seller)
        # A missing item must not keep its previous price visible until the cycle ends.
        self._publish_completed(run, watch, stale_ids)


    def _record_failure(self, run: "CycleRun", provider: Provider, watch: WatchRule, key: str, entry: Dict[str, Any],
                        seller: str, outcome: WatchRead, exc: BaseException, load: Optional[SystemLoad] = None) -> None:
        stale_ids = summary.cached_offer_ids(watch, key, run.state, seller)
        is_search = provider.is_search_url(watch.url)
        normal_empty = is_normal_empty_result(exc)
        if normal_empty:
            log(f"Arama sonucu boş: {seller} | {watch.name or watch.url}")
        else:
            log(f"Hata: {seller} | {watch.url} | {exc}" + (f" | {load.text}" if load and load.text else ""))
        for offer_key in entry.get("offer_keys") or []:
            previous = run.state.get(offer_key, {})
            previous["last_error"] = str(exc)
            previous.pop("pending_alert_price", None)
            if normal_empty or alerts.missing_price_resets_alert(exc):
                previous = state_ops.reset_alert_after_missing(previous, seller, watch.name or watch.url)
            run.state[offer_key] = previous
        access_error = outcome.blocked or exc
        # A protection page keeps the watch's last rows on the table; they carry their read time.
        kept_after_block = provider.backs_off_on_protection and bool(outcome.blocked or provider.is_protection_error(exc))
        if provider.backs_off_on_protection:
            if outcome.blocked or provider.is_protection_error(exc):
                state_ops.note_guard(run.state, state_ops.site_guard_key(watch.site), watch.name or watch.url,
                                     access_error, seller)
            elif normal_empty:
                # A recovery probe is consumed only when access genuinely succeeded
                # (normal empty search/missing offer), never on unreadable/transport errors.
                state_ops.clear_guard(run.state, state_ops.site_guard_key(watch.site), seller)
        silent = alerts.is_silent_access_error(access_error)
        reportable_search_error = is_search and not normal_empty and not silent
        if reportable_search_error:
            run.search_failures.append({"page": watch.name, "failed_links": 1})
        failed = dict(entry)
        failed.pop("extreme_drop_recheck_at", None)
        if alerts.missing_price_resets_alert(exc):
            failed = state_ops.reset_alert_after_missing(failed, seller, watch.name or watch.url)
        if reportable_search_error and alerts.search_error_notification_due(failed):
            message = (f"{seller} arama: {watch.name}\nAranan keyword: {watch.name}\nHata: {exc}\nLink: {watch.url}\n"
                       "Kontrol etmen gerekebilir: link geçersiz olabilir, site koruması olabilir veya sayfa yapısı değişmiş olabilir.")
            if self._notify(f"{seller} arama hatası", message[:900], watch.url):
                failed["last_error_notified_at"] = utc_now()
                log(f"Arama hata bildirimi gönderildi: {seller} | {watch.name}")
        if watch.test_mode and not normal_empty:
            stepped = scheduling.next_test_priority(watch, failed)
            if stepped != scheduling.effective_priority(watch, failed):
                log(f"Test modu: {seller} | {watch.name or watch.url} okuma hatası; tarama aralığı "
                    f"{PRIORITY_LABELS[scheduling.effective_priority(watch, failed)]} → {PRIORITY_LABELS[stepped]}, bağlantı yenileniyor.")
            failed.update({"test_priority": stepped, "test_base_priority": scheduling.watch_priority(watch)})
        failed.update({
            **self._watch_fields(watch),
            "offer_keys": list(entry.get("offer_keys") or []) if kept_after_block else [],
            "unavailable_variants": list(entry.get("unavailable_variants") or []) if kept_after_block else [],
            "amazon_no_offer_retry_after": outcome.retry_after,
            "last_error": None if normal_empty else str(exc),
            "last_error_status": None if normal_empty else error_status(access_error),
            "amazon_partial_result": False,
        })
        if is_search and getattr(exc, "no_results_notice", False):
            # Explicit marketplace absence: keep the query visible as a stock row
            # and do not request the same empty search every cycle.
            failed["unavailable_variants"] = [{"product_title": watch.name or watch.url, "product_url": watch.url, "reason": str(exc)}]
            failed["unavailable_checked_at"] = utc_now()
            failed["amazon_no_offer_retry_after"] = (
                datetime.now(timezone.utc) + timedelta(seconds=NO_RESULTS_RECHECK_SECONDS)
            ).isoformat()
        run.state[key] = failed
        stock_rows = summary.cached_stock_rows(watch, failed, seller)
        self._add_rows(run, key, (), stock_rows)
        if kept_after_block:
            self._add_rows(run, key, summary.cached_summary_rows(watch, key, run.state, seller))
            return
        # The dashboard may still show the last successful cycle; remove only this watch's stale rows now.
        self._publish_completed(run, watch, stale_ids)
