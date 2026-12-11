"""Owner-only bot conversations; provider inspection and watch persistence are shared."""

import asyncio
import hashlib
import uuid
from decimal import Decimal, InvalidOperation, ROUND_CEILING

from telethon import Button, TelegramClient, events
from telethon.sessions import MemorySession

from ..config import format_variant_filter, options_with_defaults, parse_variant_filter, read_options, watch_urls
from ..constants import DATA_DIR, PRIORITY_LABELS, SITE_TOGG, SUMMARY_PATH, normalize_priority
from ..storage import load_json, save_json
from ..utils import (
    canonical_tracking_url,
    detect_site_from_url,
    format_tl,
    local_now,
    parse_bool,
    parse_decimal,
    site_label,
)
from . import listener as shared

STATE_PATH = DATA_DIR / "telegram_bot_quick_add.json"
PAGE_SIZE = 12
LIST_PAGE_SIZE = 8
DISCOUNTS = (5, 10, 15, 25, 40)


def _price_step(base: Decimal) -> Decimal:
    if base >= 500:
        return Decimal(50)
    if base >= 100:
        return Decimal(10)
    if base >= 20:
        return Decimal(5)
    return Decimal(1)


def target_prices(price) -> list[str]:
    """Round each discounted price up to a price-appropriate step, retaining unique lower targets."""
    try:
        base = Decimal(str(price))
    except Exception:
        return []
    if not base.is_finite() or base <= 0:
        return []
    step = _price_step(base)
    targets = []
    for discount in DISCOUNTS:
        value = (base * (100 - discount) / 100 / step).to_integral_value(rounding=ROUND_CEILING) * step
        if 0 < value < base and str(value) not in targets:
            targets.append(str(value))
    return targets


def selected_price(pending):
    """Use only in-stock prices matching every chosen dimension, never an unselected sibling."""
    chosen = pending.get("choices") or {}
    filters = {}
    for key, values in chosen.items():
        if key == "size":
            filters["Beden"] = values
        elif key == "model":
            filters["Model"] = values
        elif key.startswith("variant:"):
            filters[key.split(":", 1)[1]] = values
    prices = []
    for row in pending.get("prices") or []:
        attributes = row.get("attributes") or {}
        if not row.get("in_stock") or any(attributes.get(key) not in values for key, values in filters.items()):
            continue
        try:
            price = Decimal(str(row.get("price") or ""))
        except InvalidOperation:
            continue
        if price.is_finite() and price > 0:
            prices.append(price)
    return min(prices) if prices else None


def authorized(event, owner_id):
    return bool(event.is_private and event.sender_id == owner_id and event.chat_id == owner_id)


def _card_token(card_id: str) -> str:
    return hashlib.sha256(str(card_id).encode()).hexdigest()[:10]


def _load_cards() -> list[dict]:
    options = options_with_defaults(read_options())
    return [dict(item) for item in options.get("takip_edilenler", []) if isinstance(item, dict) and item.get("id")]


def _load_summary() -> dict:
    payload = load_json(SUMMARY_PATH, {})
    return payload if isinstance(payload, dict) else {}


def _card_site(card: dict) -> str:
    for url in watch_urls(card):
        try:
            return detect_site_from_url(url)
        except Exception:  # noqa: BLE001
            continue
    return ""


def _card_price_info(card: dict, summary_payload: dict) -> tuple[Decimal | None, str, str]:
    card_id = str(card.get("id") or "")
    urls = {canonical_tracking_url(url) for url in watch_urls(card)}
    prices: list[Decimal] = []
    fallback_title = ""
    for row in summary_payload.get("rows") or []:
        if not isinstance(row, dict):
            continue
        row_id = str(row.get("tracking_id") or "")
        row_url = canonical_tracking_url(str(row.get("product_url") or ""))
        if (card_id and row_id == card_id) or (row_url and row_url in urls):
            if not fallback_title:
                fallback_title = str(row.get("product_title") or "").strip()
            try:
                value = parse_decimal(str(row.get("price") or ""))
            except Exception:  # noqa: BLE001
                continue
            if value.is_finite() and value > 0:
                prices.append(value)
    if prices:
        lowest = min(prices)
        return lowest, format_tl(lowest, with_currency=True), fallback_title
    for row in summary_payload.get("stock_rows") or []:
        if not isinstance(row, dict):
            continue
        row_url = canonical_tracking_url(str(row.get("product_url") or ""))
        if row_url and row_url in urls:
            if not fallback_title:
                fallback_title = str(row.get("product_title") or "").strip()
            return None, "Stokta yok", fallback_title
    return None, "Henüz okunmadı", fallback_title


def _card_display_name(card: dict, fallback_title: str = "") -> str:
    site = _card_site(card)
    return str(card.get("name") or "").strip() or fallback_title or (site_label(site) if site else "") or "Kart"


def _shorten(text: str, limit: int = 28) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _list_view(cards: list[dict], summary_payload: dict, page: int) -> tuple[str, list]:
    if not cards:
        return "Hermes: Henüz takip edilen kart yok. Ürün bağlantısı paylaşarak ekleyebilirsin.", []
    last_page = max(0, (len(cards) - 1) // LIST_PAGE_SIZE)
    page = max(0, min(last_page, page))
    total_pages = last_page + 1
    header = f"Hermes · Takip kartların ({len(cards)} kart · Sayfa {page + 1}/{total_pages})\nYönetmek istediğin karta dokun:"
    rows = []
    for card in cards[page * LIST_PAGE_SIZE:(page + 1) * LIST_PAGE_SIZE]:
        token = _card_token(card["id"])
        active = parse_bool(card.get("active"), default=True)
        silent = parse_bool(card.get("silent"), default=False)
        _, _, fallback_title = _card_price_info(card, summary_payload)
        name = _shorten(_card_display_name(card, fallback_title), 26)
        target_text = format_tl(card.get("target_price") or 0, with_currency=True)
        icon = ("🟢" if active else "⏸️") + ("🔇" if silent else "")
        rows.append([Button.inline(f"{icon} {name} · {target_text}", f"m:c:{token}:{page}".encode())])
    nav = []
    if page > 0:
        nav.append(Button.inline("← Önceki", f"m:l:{page - 1}".encode()))
    if page < last_page:
        nav.append(Button.inline("Sonraki →", f"m:l:{page + 1}".encode()))
    if nav:
        rows.append(nav)
    return header, rows


def _card_detail_view(card: dict, summary_payload: dict, page: int, note: str = "") -> tuple[str, list]:
    site = _card_site(card)
    site_name = site_label(site) if site else "Mağaza"
    active = parse_bool(card.get("active"), default=True)
    silent = parse_bool(card.get("silent"), default=False)
    priority = PRIORITY_LABELS.get(normalize_priority(card.get("priority")), str(card.get("priority") or ""))
    _, current_text, fallback_title = _card_price_info(card, summary_payload)
    name = _card_display_name(card, fallback_title)
    target_text = format_tl(card.get("target_price") or 0, with_currency=True)
    lines = [
        f"Hermes · {site_name}",
        f"{name}",
        f"Durum: {'🟢 Aktif' if active else '⏸️ Duraklatıldı'} · {'🔇 Sessiz' if silent else '🔔 Sesli'} · {priority}",
        f"Hedef fiyat: {target_text} | Güncel: {current_text}",
    ]
    details = []
    if str(card.get("size") or "").strip():
        details.append(f"Beden: {card['size']}")
    if str(card.get("variant_filter") or "").strip():
        details.append(str(card["variant_filter"]))
    if details:
        lines.append("Seçim: " + "; ".join(details))
    if note:
        lines.append("")
        lines.append(note)
    token = _card_token(card["id"])
    second_row = [Button.inline("⏸️ Duraklat" if active else "▶️ Devam ettir", f"m:t:{token}:{page}".encode())]
    if site != SITE_TOGG:
        second_row.append(Button.inline("🔇 Sessize al" if not silent else "🔊 Sesi aç", f"m:s:{token}:{page}".encode()))
    buttons = []
    if active:
        buttons.append([Button.inline("⚡ Şimdi kontrol et", f"m:r:{token}:{page}".encode())])
    buttons.extend([
        [Button.inline("🎯 Hedef fiyat değiştir", f"m:p:{token}:{page}".encode())],
        second_row,
        [Button.inline("← Listeye dön", f"m:l:{page}".encode())],
    ])
    return "\n".join(lines), buttons


def _recent_deals_text(days: int = 7, limit: int = 10) -> str:
    from datetime import timedelta
    from ..web.opportunities import KIND_LABELS, read_sent
    cutoff = local_now() - timedelta(days=days)
    items = [item for item in read_sent(limit=limit * 2) if item.sent_at >= cutoff][:limit]
    if not items:
        return "Hermes: Son 7 günde gönderilmiş fırsat bildirimi yok."
    lines = [f"Hermes · Son {days} günün fırsatları ({len(items)}):"]
    for item in items:
        price_str = format_tl(item.price, with_currency=True) if item.price is not None else "-"
        kind_str = KIND_LABELS.get(item.kind, "Fırsat")
        lines.append(f"• {item.sent_at.strftime('%d.%m %H:%M')} · {item.site or '-'}: {_shorten(item.product, 34)} — {price_str} ({kind_str})")
    return "\n".join(lines)


def _top_drops_text(limit: int = 5) -> str:
    summary_payload = _load_summary()
    rows = summary_payload.get("rows") if isinstance(summary_payload, dict) else []
    if not isinstance(rows, list) or not rows:
        return "Hermes: Şu an özet fiyat tablosu boş."
    from ..constants import STATE_PATH
    from ..web.dashboard import build_offers, mover_columns
    state = load_json(STATE_PATH, {})
    offers = build_offers([r for r in rows if isinstance(r, dict)], state if isinstance(state, dict) else {})
    falls = dict(mover_columns(offers)).get("fall", [])[:limit]
    if not falls:
        return "Hermes: Şu an belirgin düşüşte ürün yok."
    lines = [f"Hermes · Şu an düşüşteki ürünler ({len(falls)}):"]
    for offer, pct in falls:
        pct_text = f"{abs(pct):.1f}".replace(".", ",")
        lines.append(f"• {offer.seller}: {_shorten(offer.title, 34)} — {format_tl(offer.price, with_currency=True)} (▼ %{pct_text})")
    return "\n".join(lines)


class Conversation:
    def __init__(self, client, owner_id, providers=None, state_path=STATE_PATH, check_card_now=None):
        self.client, self.owner_id, self.providers, self.state_path = client, owner_id, providers, state_path
        self.check_card_now = check_card_now
        self.lock = asyncio.Lock()
        self._inspect_seq = 0

    def load(self):
        payload = load_json(self.state_path, {})
        pending = payload.get("pending") if isinstance(payload, dict) else None
        if isinstance(pending, dict) and shared._prune_pending_quick_adds([pending]):
            return pending
        return None

    def save(self, pending):
        save_json(self.state_path, {"pending": pending})

    def keyboard(self, pending):
        def button(label, action):
            return Button.inline(label, f"h:{pending['flow']}:{pending['step']}:{action}".encode())

        if pending["stage"] == "target_price":
            rows = [[button(format_tl(value, with_currency=True), f"price{index}")]
                    for index, value in enumerate(pending["targets"])]
            rows.append([button("✍️ Kendim fiyat gireceğim", "manual")])
            return rows
        groups = pending.get("groups") or []
        group = groups[pending["step"]]
        page = pending.get("page", 0)
        values = group["values"]
        selected = pending.get("selected") or []
        rows = []
        for index in range(page * PAGE_SIZE, min((page + 1) * PAGE_SIZE, len(values))):
            value = values[index]
            label = ("✓ " if value in selected else "") + value + (" (tükendi)" if value in group["out"] else "")
            rows.append([button(label, f"pick{index}")])
        navigation = []
        if page:
            navigation.append(button("← Önceki", "prev"))
        if (page + 1) * PAGE_SIZE < len(values):
            navigation.append(button("Sonraki →", "next"))
        if navigation:
            rows.append(navigation)
        if group["key"] not in shared.SINGLE_CHOICE_KEYS:
            rows.append([button("🌐 Tümü (filtreleme)", "all")])
            rows.append([button(f"Seçimi tamamla ({len(selected)})", "done")])
        return rows

    def question(self, pending):
        if pending["stage"] == "target_price":
            price = pending.get("base_price")
            basis = f"\nSeçili ürünlerin en düşük güncel fiyatı: {format_tl(price, with_currency=True)}." if price else ""
            return ("Hermes: Hangi fiyata düşünce haber vereyim?" + basis
                    + "\nTek bir hedef seç veya kendi fiyatını mesaj olarak yaz.")
        groups = pending.get("groups") or []
        group = groups[pending["step"]]
        text = "Tek seçenek seç." if group["key"] in shared.SINGLE_CHOICE_KEYS else "Bir veya birden fazla seçenek işaretle, sonra Seçimi tamamla'ya bas."
        return f"Hermes: {group['title']}\n{text}"

    async def ask(self, pending):
        pending["page"] = 0
        pending["selected"] = []
        groups = pending.get("groups") or []
        if pending["step"] < len(groups):
            pending["stage"] = "choices"
        else:
            pending["stage"] = "target_price"
            price = selected_price(pending)
            pending["base_price"] = str(price) if price is not None else ""
            pending["targets"] = target_prices(price)
        # Persist before sending: a failed send must never leave the old question actionable.
        pending["message_id"] = None
        self.save(pending)
        message = await self.client.send_message(self.owner_id, self.question(pending), buttons=self.keyboard(pending))
        pending["message_id"] = message.id
        self.save(pending)

    async def finish(self, pending, price):
        if not price.is_finite() or price <= 0:
            await self.client.send_message(self.owner_id, "Hermes: Hedef fiyatı sıfırdan büyük bir sayı olarak yaz.")
            return
        card = shared._apply_poll_choices(pending, pending["choices"])
        if pending.get("watch_all_variants"):
            result = await asyncio.to_thread(shared._quick_add_watch, pending["url"], price, card["name"], card["size"],
                                             card["variant_filter"], card["priority"], include_variations=True)
        else:
            result = await asyncio.to_thread(shared._quick_add_watch, pending["url"], price, card["name"], card["size"],
                                             card["variant_filter"], card["priority"])
        # Persistence succeeded (or duplicate was rejected). Old callbacks cannot create another card.
        self.save(None)
        if pending.get("message_id") is not None:
            try:
                await self.client.edit_message(self.owner_id, pending["message_id"], buttons=None)
            except Exception:
                shared.log("Telegram bot eski hedef düğmeleri temizlenemedi; kayıt sonucu korunuyor.")
        if result == shared.QUICK_ADD_DONE:
            text = (f"Hermes: ✅ {result}: {card['name'] or 'ürün'}. Hedef fiyat: {format_tl(price, with_currency=True)}."
                    f"\nSeçim: {shared._choice_text(card) or 'Varyant seçimi yok'}."
                    f" Tarama: {PRIORITY_LABELS.get(card['priority'], card['priority'])}.")
            shared.log("Telegram bot hızlı ekleme tamamlandı.")
        else:
            text = f"Hermes: Takip eklenmedi. {result}"
        await self.client.send_message(self.owner_id, text)

    async def apply_price_edit(self, pending, price):
        if not price.is_finite() or price <= 0:
            await self.client.send_message(self.owner_id, "Hermes: Hedef fiyatı sıfırdan büyük bir sayı olarak yaz.")
            return
        ok, msg, _ = await asyncio.to_thread(shared._update_watch_card, pending["card_id"], target_price=price)
        self.save(None)
        if pending.get("message_id") is not None:
            try:
                await self.client.edit_message(self.owner_id, pending["message_id"], buttons=None)
            except Exception:
                pass
        if ok:
            old_text = format_tl(pending.get("old_target") or 0, with_currency=True)
            new_text = format_tl(price, with_currency=True)
            await self.client.send_message(
                self.owner_id,
                f"Hermes: ✅ Hedef fiyat güncellendi: {pending.get('card_name') or 'Kart'}\n"
                f"Yeni hedef: {new_text} (önceki: {old_text}). Hermes kısa süre içinde güncellenecek.",
            )
        else:
            await self.client.send_message(self.owner_id, f"Hermes: ❌ Hedef fiyat güncellenemedi. {msg}")

    async def message(self, event):
        if not authorized(event, self.owner_id):
            return
        text = (event.raw_text or "").strip()
        command = text.split()[0].split("@")[0].casefold() if text else ""
        if command in {"/start", "/help"}:
            await event.reply("Hermes: Ürün bağlantısını buraya paylaşarak yeni kart ekleyebilirsin. "
                              "Renk ve bedeni çoklu (veya Tümü), hedef fiyatı tekli seçebilirsin.\n"
                              "Komutlar: /list (kartları yönet), /firsatlar (son 7 gün), /dusenler (düşüşteki ürünler).")
            return
        if command in {"/firsatlar", "/deals"}:
            await event.reply(await asyncio.to_thread(_recent_deals_text))
            return
        if command in {"/dusenler", "/drops"}:
            await event.reply(await asyncio.to_thread(_top_drops_text))
            return
        if command in {"/list", "/kartlar"}:
            cards, summary_payload = await asyncio.gather(
                asyncio.to_thread(_load_cards),
                asyncio.to_thread(_load_summary),
            )
            body, buttons = _list_view(cards, summary_payload, page=0)
            await event.reply(body, buttons=buttons or None)
            return
        if shared.URL_PATTERN.search(text):
            self._inspect_seq += 1
            my_seq = self._inspect_seq
            # Reuse the exact Pi provider path used by Saved Messages and the settings page.
            prompt = await event.reply("Hermes: bağlantı çözülüyor, ürün ve seçenekler kontrol ediliyor…")
            url = await asyncio.to_thread(shared._extract_supported_url, text)
            if not url:
                url = await shared._preview_url(event)
            if not url:
                await prompt.edit("Hermes: Desteklenen bir ürün bağlantısına ulaşılamadı; takip eklenmedi.")
                return
            card = await asyncio.to_thread(shared._quick_add_card, url, self.providers)
            if card.get("error"):
                await prompt.edit(f"Hermes: {card['error']}. Takip eklenmedi.")
                return
            async with self.lock:
                if my_seq != self._inspect_seq:
                    await prompt.edit("Hermes: Yeni bağlantı paylaşıldığı için bu kontrol iptal edildi.")
                    return
                old_pending = self.load()
                if old_pending and old_pending.get("message_id") is not None:
                    try:
                        await self.client.edit_message(self.owner_id, old_pending["message_id"], buttons=None)
                    except Exception:
                        pass
                pending = {**card, "flow": uuid.uuid4().hex[:12], "step": 0, "choices": {}, "url": url,
                           "created_at": local_now().isoformat()}
                await prompt.edit(f"Hermes: {card.get('title') or 'Ürün'}")
                await self.ask(pending)
                return
        async with self.lock:
            pending = self.load()
            if pending and pending.get("stage") == "edit_price":
                price = shared._parse_target_price(text)
                if price is None:
                    await event.reply("Hermes: Bir hedef fiyat düğmesine bas veya yeni hedef fiyatı sayı olarak yaz.")
                else:
                    await self.apply_price_edit(pending, price)
            elif pending and pending["stage"] == "target_price":
                price = shared._parse_target_price(text)
                if price is None:
                    await event.reply("Hermes: Bir hedef fiyat düğmesine bas veya fiyatı sayı olarak yaz.")
                else:
                    await self.finish(pending, price)
            elif pending:
                await event.reply("Hermes: Önce renk, beden ve tarama aralığı seçimlerini tamamla.")
            else:
                await event.reply("Hermes: Takip eklemek için ürün bağlantısı paylaş, kartlarını yönetmek için /list yaz.")

    async def _edit_management_message(self, event, body: str, buttons) -> None:
        try:
            await self.client.edit_message(self.owner_id, event.message_id, body, buttons=buttons or None)
        except Exception as exc:
            if type(exc).__name__ != "MessageNotModifiedError":
                raise

    async def _handle_manage_callback(self, event, parts: list[str]) -> None:
        action = parts[1] if len(parts) > 1 else ""
        if action == "l" and len(parts) == 3 and parts[2].lstrip("-").isdigit():
            cards, summary_payload = await asyncio.gather(
                asyncio.to_thread(_load_cards),
                asyncio.to_thread(_load_summary),
            )
            body, buttons = _list_view(cards, summary_payload, int(parts[2]))
            await event.answer()
            await self._edit_management_message(event, body, buttons)
            return
        if action == "pv" and len(parts) == 4 and parts[3].isdigit():
            pending = self.load()
            index = int(parts[3])
            if (not pending or pending.get("stage") != "edit_price" or pending.get("flow") != parts[2]
                    or event.message_id != pending.get("message_id") or index >= len(pending.get("targets") or [])):
                await event.answer("Bu seçim artık geçerli değil. /list ile yeniden aç.")
                return
            await event.answer()
            await self.apply_price_edit(pending, Decimal(pending["targets"][index]))
            return
        if len(parts) != 4 or not parts[3].lstrip("-").isdigit():
            await event.answer("Geçersiz seçim.")
            return
        token, page = parts[2], int(parts[3])
        cards, summary_payload = await asyncio.gather(
            asyncio.to_thread(_load_cards),
            asyncio.to_thread(_load_summary),
        )
        card = next((item for item in cards if _card_token(item["id"]) == token), None)
        if card is None:
            await event.answer("Bu kart artık bulunamadı.")
            body, buttons = _list_view(cards, summary_payload, page)
            await self._edit_management_message(event, body, buttons)
            return
        if action == "x":
            pending = self.load()
            if pending and pending.get("stage") == "edit_price" and pending.get("card_token") == token:
                self.save(None)
            body, buttons = _card_detail_view(card, summary_payload, page)
            await event.answer()
            await self._edit_management_message(event, body, buttons)
            return
        if action == "c":
            body, buttons = _card_detail_view(card, summary_payload, page)
            await event.answer()
            await self._edit_management_message(event, body, buttons)
            return
        if action == "r":
            if not callable(self.check_card_now):
                await event.answer("Anlık kontrol şu an kullanılamıyor.", alert=True)
                return
            ok, msg = await asyncio.to_thread(self.check_card_now, card["id"])
            body, buttons = _card_detail_view(card, summary_payload, page, ("⚡ " if ok else "❌ ") + msg)
            await event.answer(msg[:180], alert=not ok)
            await self._edit_management_message(event, body, buttons)
            return
        if action == "t":
            active = parse_bool(card.get("active"), default=True)
            ok, msg, updated = await asyncio.to_thread(shared._update_watch_card, card["id"], active=not active)
            if not ok or updated is None:
                await event.answer(msg, alert=True)
                return
            body, buttons = _card_detail_view(updated, summary_payload, page,
                                              "✅ Durum güncellendi; Hermes kısa süre içinde yeniden başlayacak.")
            await event.answer("Durum güncellendi.")
            await self._edit_management_message(event, body, buttons)
            return
        if action == "s":
            silent = parse_bool(card.get("silent"), default=False)
            ok, msg, updated = await asyncio.to_thread(shared._update_watch_card, card["id"], silent=not silent)
            if not ok or updated is None:
                await event.answer(msg, alert=True)
                return
            body, buttons = _card_detail_view(updated, summary_payload, page,
                                              "✅ Bildirim sesi güncellendi; Hermes kısa süre içinde yeniden başlayacak.")
            await event.answer("Ses tercihi güncellendi.")
            await self._edit_management_message(event, body, buttons)
            return
        if action == "p":
            latest_price, current_text, fallback_title = _card_price_info(card, summary_payload)
            display_name = _card_display_name(card, fallback_title)
            targets = target_prices(latest_price) if latest_price is not None else []
            flow = uuid.uuid4().hex[:12]
            pending = {
                "flow": flow,
                "stage": "edit_price",
                "card_id": card["id"],
                "card_token": token,
                "card_name": display_name,
                "old_target": str(card.get("target_price") or ""),
                "base_price": str(latest_price or ""),
                "targets": targets,
                "page": page,
                "message_id": event.message_id,
                "created_at": local_now().isoformat(),
            }
            self.save(pending)
            rows = [[Button.inline(format_tl(value, with_currency=True), f"m:pv:{flow}:{index}".encode())]
                    for index, value in enumerate(targets)]
            rows.append([Button.inline("✖️ İptal", f"m:x:{token}:{page}".encode())])
            basis = f"\nGüncel fiyat: {current_text}" if latest_price is not None else ""
            old_target_text = format_tl(card.get("target_price") or 0, with_currency=True)
            body = (f"Hermes · {display_name}\nMevcut hedef: {old_target_text}{basis}\n"
                    "Yeni hedef fiyat için bir düğmeye dokun veya sayıyı mesaj olarak yaz.")
            await event.answer()
            await self._edit_management_message(event, body, rows)
            return
        await event.answer("Geçersiz seçim.")

    async def callback(self, event):
        if not authorized(event, self.owner_id):
            await event.answer("Bu bot yalnız sahibine açıktır.", alert=True)
            return
        async with self.lock:
            parts = event.data.decode(errors="replace").split(":")
            if parts and parts[0] == "m":
                await self._handle_manage_callback(event, parts)
                return
            pending = self.load()
            if (not pending or pending.get("stage") == "edit_price" or len(parts) != 4
                    or parts[:3] != ["h", pending["flow"], str(pending["step"])]
                    or event.message_id != pending.get("message_id")):
                await event.answer("Bu seçim artık geçerli değil. Son soruyu kullan.")
                return
            action = parts[3]
            if pending["stage"] == "target_price":
                if action == "manual":
                    await event.answer()
                    await self.client.send_message(self.owner_id, "Hermes: Hedef fiyatını sayı olarak yaz. Örneğin: 2450")
                elif action.startswith("price") and action[5:].isdigit() and int(action[5:]) < len(pending["targets"]):
                    await event.answer()
                    await self.finish(pending, Decimal(pending["targets"][int(action[5:])]))
                else:
                    await event.answer("Geçersiz seçim.")
                return
            groups = pending.get("groups") or []
            if pending["step"] >= len(groups):
                await event.answer("Bu seçim artık geçerli değil. Son soruyu kullan.")
                return
            group = groups[pending["step"]]
            if action.startswith("pick") and action[4:].isdigit() and int(action[4:]) < len(group["values"]):
                value = group["values"][int(action[4:])]
                if group["key"] in shared.SINGLE_CHOICE_KEYS:
                    pending["selected"] = [value]
                    action = "done"
                elif value in pending["selected"]:
                    pending["selected"].remove(value)
                else:
                    pending["selected"].append(value)
            elif action in {"prev", "next"}:
                last_page = max(0, (len(group["values"]) - 1) // PAGE_SIZE)
                current_page = pending.get("page", 0)
                new_page = max(0, min(last_page, current_page + (1 if action == "next" else -1)))
                if new_page == current_page:
                    await event.answer()
                    return
                pending["page"] = new_page
            elif action == "all":
                if group["key"] in shared.SINGLE_CHOICE_KEYS:
                    await event.answer("Geçersiz seçim.")
                    return
                pending["choices"].pop(group["key"], None)
                if group["key"] == "size":
                    pending["size"] = ""
                elif group["key"].startswith("variant:"):
                    dimension = group["key"].split(":", 1)[1]
                    variants = parse_variant_filter(pending.get("variant_filter") or "")
                    variants.pop(dimension, None)
                    pending["variant_filter"] = format_variant_filter(variants)
                    pending["watch_all_variants"] = True
                await event.answer()
                try:
                    await self.client.edit_message(self.owner_id, pending["message_id"],
                                                   f"Hermes: {group['title']}: Tümü (filtreleme yok)", buttons=None)
                except Exception:
                    shared.log("Telegram bot önceki adım özeti güncellenemedi; sonraki adıma geçiliyor.")
                pending["step"] += 1
                await self.ask(pending)
                return
            elif action != "done":
                await event.answer("Geçersiz seçim.")
                return
            if action == "done":
                if not pending["selected"]:
                    await event.answer("En az bir seçenek işaretle.")
                    return
                pending["choices"][group["key"]] = pending["selected"]
                await event.answer()
                try:
                    await self.client.edit_message(self.owner_id, pending["message_id"],
                                                   f"Hermes: {group['title']}: {', '.join(pending['selected'])}", buttons=None)
                except Exception:
                    shared.log("Telegram bot önceki adım özeti güncellenemedi; sonraki adıma geçiliyor.")
                pending["step"] += 1
                await self.ask(pending)
                return
            self.save(pending)
            await event.answer()
            try:
                await self.client.edit_message(self.owner_id, pending["message_id"], buttons=self.keyboard(pending))
            except Exception as exc:
                if type(exc).__name__ != "MessageNotModifiedError":
                    raise


async def run_bot(config, owner_id, providers=None, check_card_now=None):
    """Use an independent bot session; owner identity comes from the existing user login."""
    while True:
        client = TelegramClient(MemorySession(), config.api_id, config.api_hash)
        try:
            await client.start(bot_token=config.bot_token)
            me = await client.get_me()
            conversation = Conversation(client, owner_id, providers, check_card_now=check_card_now)

            async def on_message(event):
                try:
                    await conversation.message(event)
                except Exception as exc:
                    shared.record_telegram_error(f"Bot mesajı işlenemedi: {type(exc).__name__}", "Telegram bot")
                    if authorized(event, owner_id):
                        try:
                            await event.reply("Hermes: İşlem tamamlanamadı. Son soruyu yeniden dene veya bağlantıyı tekrar paylaş.")
                        except Exception:
                            pass

            async def on_callback(event):
                try:
                    await conversation.callback(event)
                except Exception as exc:
                    shared.record_telegram_error(f"Bot seçimi işlenemedi: {type(exc).__name__}", "Telegram bot")
                    try:
                        await event.answer("İşlem tamamlanamadı. Son soruyu yeniden dene.", alert=True)
                    except Exception:
                        pass

            client.add_event_handler(on_message, events.NewMessage(incoming=True))
            client.add_event_handler(on_callback, events.CallbackQuery())
            shared._update_status(telegram_bot_state="Dinleniyor", telegram_bot_username=me.username)
            shared.log(f"Telegram bot dinleme aktif: @{me.username}; yalnız hesap sahibi.")
            await client.run_until_disconnected()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Never include a transport exception's text: it may contain the token.
            shared._update_status(telegram_bot_state="Bağlanamadı")
            shared.record_telegram_error(f"Bot bağlantısı kurulamadı: {type(exc).__name__}. Bot anahtarını kontrol et.", "Telegram bot")
        finally:
            try:
                await client.disconnect()
            except Exception:
                pass
        await asyncio.sleep(shared.RECONNECT_DELAY_SECONDS)
