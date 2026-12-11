"""Bot transport, owner checks, multi-select and single target regression tests."""

import asyncio
import json
import threading
import unittest
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from hermes.config import prepare_telegram_config
from hermes.constants import TOGG_PRIORITIES, PRIORITY_LABELS
from hermes.telegram import bot, listener as telegram_listener
from hermes.web import settings


def group(key, values):
    return {"key": key, "title": key, "values": values, "out": [], "chosen": []}


class PriceTests(unittest.TestCase):
    def test_five_targets_round_up_to_fifty(self):
        self.assertEqual(bot.target_prices("3039"), ["2900", "2750", "2600", "2300", "1850"])
        self.assertEqual(bot.target_prices("3000")[1], "2700")

    def test_small_prices_have_no_duplicates_or_targets_at_or_above_price(self):
        self.assertEqual(bot.target_prices("100"), ["90", "80", "60"])
        self.assertEqual(bot.target_prices("151"), ["150", "140", "130", "120", "100"])
        self.assertEqual(bot.target_prices("80"), ["75", "70", "60", "50"])
        self.assertEqual(bot.target_prices("15"), ["14", "13", "12", "9"])
        self.assertEqual(bot.target_prices("1"), [])
        for value in ("", None, "NaN", "Infinity", "-10"):
            self.assertEqual(bot.target_prices(value), [])

    def test_only_selected_in_stock_variants_supply_target_basis_with_full_precision(self):
        pending = {"choices": {"variant:Renk": ["Siyah"], "size": ["M", "L"]}, "prices": [
            {"attributes": {"Renk": "Beyaz", "Beden": "M"}, "price": "10", "in_stock": True},
            {"attributes": {"Renk": "Siyah", "Beden": "S"}, "price": "20", "in_stock": True},
            {"attributes": {"Renk": "Siyah", "Beden": "M"}, "price": "3039.000", "in_stock": True},
            {"attributes": {"Renk": "Siyah", "Beden": "L"}, "price": "2000", "in_stock": False},
            {"attributes": {"Renk": "Siyah", "Beden": "M"}, "price": "NaN", "in_stock": True}]}
        self.assertEqual(bot.selected_price(pending), Decimal("3039"))
        pending["choices"]["size"] = ["XL"]
        self.assertIsNone(bot.selected_price(pending))


class ConversationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "bot.json"
        self.client = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(id=50)), edit_message=AsyncMock())
        self.conversation = bot.Conversation(self.client, 7, state_path=self.path)
        self.pending = {"flow": "test", "step": 0, "choices": {}, "name": "Ürün", "url": "https://www.trendyol.com/a-p-123",
                        "groups": [group("variant:Renk", ["Siyah", "Beyaz"]), group("size", ["M", "L"]),
                                   group("priority", ["15 dk", "3 saat"])],
                        "prices": [{"price": "3039", "in_stock": True, "attributes": {"Renk": "Siyah", "Beden": "M"}}],
                        "created_at": bot.local_now().isoformat()}

    def event(self, text="", owner=7, private=True, data=None, message_id=50):
        return SimpleNamespace(raw_text=text, sender_id=owner, chat_id=owner, is_private=private, message_id=message_id,
                               data=data, reply=AsyncMock(), answer=AsyncMock())

    async def click(self, action, **fields):
        pending = self.conversation.load()
        event = self.event(data=f"h:{pending['flow']}:{pending['step']}:{action}".encode(), **fields)
        await self.conversation.callback(event)
        return event

    async def test_multi_color_multi_size_single_interval_and_single_target(self):
        await self.conversation.ask(self.pending)
        await self.click("pick0")
        await self.click("pick1")
        self.assertEqual(self.conversation.load()["step"], 0)
        await self.click("done")
        await self.click("pick0")
        await self.click("pick1")
        await self.click("done")
        await self.click("pick1")  # single interval advances immediately
        pending = self.conversation.load()
        self.assertEqual(pending["stage"], "target_price")
        self.assertEqual(pending["targets"], ["2900", "2750", "2600", "2300", "1850"])
        with patch.object(bot.shared, "_quick_add_watch", return_value=bot.shared.QUICK_ADD_DONE) as add:
            event = await self.click("price1")
            await self.conversation.callback(event)  # duplicate delivery/stale click
        add.assert_called_once_with(self.pending["url"], Decimal("2750"), "Ürün", "M; L", "Renk=Siyah, Beyaz", "3h")
        self.assertIsNone(self.conversation.load())

    async def test_manual_price_without_button_is_accepted_only_at_price_stage(self):
        await self.conversation.ask(self.pending)
        with patch.object(bot.shared, "_quick_add_watch", return_value=bot.shared.QUICK_ADD_DONE) as add:
            await self.conversation.message(self.event("2450"))
            add.assert_not_called()
            self.pending["step"] = len(self.pending["groups"])
            await self.conversation.ask(self.pending)
            await self.conversation.message(self.event("2.450 TL"))
        self.assertEqual(add.call_args.args[1], Decimal("2450"))

    async def test_empty_multi_selection_does_not_advance_and_toggle_can_uncheck(self):
        await self.conversation.ask(self.pending)
        await self.click("pick0")
        await self.click("pick0")
        event = await self.click("done")
        self.assertEqual(self.conversation.load()["step"], 0)
        event.answer.assert_awaited_once_with("En az bir seçenek işaretle.")

    async def test_pagination_retains_all_selections_and_restart_resumes(self):
        self.pending["groups"] = [group("size", [str(n) for n in range(30)])]
        await self.conversation.ask(self.pending)
        await self.click("pick0")
        await self.click("next")
        self.conversation = bot.Conversation(self.client, 7, state_path=self.path)
        await self.click("pick13")
        await self.click("next")
        await self.click("pick29")
        await self.click("done")
        self.assertEqual(self.conversation.load()["choices"]["size"], ["0", "13", "29"])

    async def test_other_users_group_chats_and_stale_callbacks_cannot_change_state(self):
        await self.conversation.ask(self.pending)
        before = self.path.read_text()
        with patch.object(bot.shared, "_quick_add_card") as inspect:
            await self.conversation.message(self.event(self.pending["url"], owner=8))
            await self.conversation.message(self.event(self.pending["url"], private=False))
            inspect.assert_not_called()
        await self.click("pick0", owner=8)
        await self.click("pick0", private=False)
        await self.click("pick0", message_id=49)
        await self.conversation.callback(self.event(data=b"h:old:0:pick0"))
        self.assertEqual(self.path.read_text(), before)

    async def test_failed_send_keeps_old_callback_inactive(self):
        self.client.send_message.side_effect = RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            await self.conversation.ask(self.pending)
        await self.click("pick0")
        self.assertEqual(self.conversation.load()["selected"], [])

    async def test_manual_button_and_invalid_callbacks_do_not_save_a_watch(self):
        self.pending["step"] = len(self.pending["groups"])
        await self.conversation.ask(self.pending)
        with patch.object(bot.shared, "_quick_add_watch") as add:
            await self.click("manual")
            await self.click("price999")
            await self.conversation.message(self.event("-10"))
            await self.conversation.message(self.event("beden"))
        add.assert_not_called()
        self.assertEqual(self.conversation.load()["stage"], "target_price")

    async def test_shared_provider_inspection_starts_button_flow_without_polls(self):
        prompt = SimpleNamespace(id=10, edit=AsyncMock())
        event = self.event(self.pending["url"])
        event.reply.return_value = prompt
        card = {"title": "Ürün", "name": "Ürün", "groups": self.pending["groups"], "prices": self.pending["prices"]}
        with (patch.object(bot.shared, "_extract_supported_url", return_value=self.pending["url"]),
              patch.object(bot.shared, "_quick_add_card", return_value=card) as inspect):
            await self.conversation.message(event)
        inspect.assert_called_once_with(self.pending["url"], None)
        self.assertEqual(self.conversation.load()["stage"], "choices")
        self.assertTrue(self.client.send_message.call_args.kwargs["buttons"])

    async def test_search_url_starts_bot_flow_with_priority_and_saves_watch(self):
        prompt = SimpleNamespace(id=10, edit=AsyncMock())
        url = "https://www.amazon.com.tr/s?k=edifier+m60"
        event = self.event(url)
        event.reply.return_value = prompt
        check = {"ok": True, "site": "amazon", "search": True,
                 "priorities": [("1m", "1 dk"), ("15m", "15 dk")],
                 "title": "", "variants": [], "dimensions": {}, "defaults": {}}
        with (patch("hermes.web.settings.check_link", return_value=check),
              patch.object(bot.shared, "_quick_add_watch", return_value=bot.shared.QUICK_ADD_DONE) as add):
            await self.conversation.message(event)
            pending = self.conversation.load()
            self.assertEqual([group["key"] for group in pending["groups"]], ["priority"])
            await self.click("pick1")
            await self.conversation.message(self.event("1500"))
        add.assert_called_once_with(url, Decimal("1500"), "edifier m60", "", "", "15m")

    async def test_slow_url_inspection_does_not_block_callbacks_and_newer_url_wins(self):
        await self.conversation.ask(self.pending)
        loop = asyncio.get_running_loop()
        started = asyncio.Event()
        release = threading.Event()
        url1 = "https://www.trendyol.com/a-p-1"
        url2 = "https://www.trendyol.com/a-p-2"
        card1 = {"title": "İlk", "name": "İlk", "groups": [group("priority", ["15 dk"])], "prices": []}
        card2 = {"title": "İkinci", "name": "İkinci", "groups": [group("priority", ["15 dk"])], "prices": []}

        def slow_card(url, _providers=None):
            if url == url1:
                loop.call_soon_threadsafe(started.set)
                release.wait(timeout=5)
                return card1
            return card2

        prompt1 = SimpleNamespace(id=11, edit=AsyncMock())
        prompt2 = SimpleNamespace(id=12, edit=AsyncMock())
        ev1 = self.event(url1)
        ev1.reply.return_value = prompt1
        ev2 = self.event(url2)
        ev2.reply.return_value = prompt2

        with patch.object(bot.shared, "_quick_add_card", side_effect=slow_card):
            task1 = asyncio.create_task(self.conversation.message(ev1))
            await started.wait()
            # Existing callback completes immediately without waiting for slow inspection
            await self.click("pick0")
            self.assertEqual(self.conversation.load()["selected"], ["Siyah"])
            await self.conversation.message(ev2)
            release.set()
            await task1
        prompt1.edit.assert_awaited_with("Hermes: Yeni bağlantı paylaşıldığı için bu kontrol iptal edildi.")
        self.assertEqual(self.conversation.load()["url"], url2)

    async def test_callback_resilience_ignores_not_modified_and_advances_on_edit_error(self):
        class MessageNotModifiedError(Exception):
            pass

        await self.conversation.ask(self.pending)
        await self.click("prev")
        self.client.edit_message.assert_not_awaited()
        self.client.edit_message.side_effect = MessageNotModifiedError("same")
        await self.click("pick0")
        self.client.edit_message.side_effect = RuntimeError("network")
        await self.click("done")
        self.assertEqual(self.conversation.load()["step"], 1)

    async def test_all_option_skips_variant_filter_and_enables_include_variations(self):
        self.pending["variant_filter"] = "Renk=Siyah"
        self.pending["size"] = "M"
        await self.conversation.ask(self.pending)
        await self.click("all")  # variant:Renk -> Tümü
        await self.click("all")  # size -> Tümü
        await self.click("pick1")  # priority -> 3 saat
        pending = self.conversation.load()
        self.assertEqual(pending["stage"], "target_price")
        self.assertEqual(pending["base_price"], "3039")
        with patch.object(bot.shared, "_quick_add_watch", return_value=bot.shared.QUICK_ADD_DONE) as add:
            await self.click("price0")
        add.assert_called_once_with(self.pending["url"], Decimal("2900"), "Ürün", "", "", "3h", include_variations=True)


class CardManagementTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "bot.json"
        self.summary_path = Path(self.temp.name) / "summary.json"
        self.client = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(id=50)), edit_message=AsyncMock())
        self.conversation = bot.Conversation(self.client, 7, state_path=self.path)
        self.cards = [
            {"id": f"card-{i}", "name": f"Ürün {i}", "target_price": 1000.0 + i * 100,
             "priority": "15m", "active": i != 1, "silent": i == 2,
             "url_1": f"https://www.trendyol.com/p-{i}"}
            for i in range(9)
        ] + [
            {"id": "togg-1", "name": "T10X V2", "target_price": 1800000.0,
             "priority": "15s", "active": True, "url_1": "https://www.togg.com.tr/t10x"}
        ]
        self.summary_path.write_text(json.dumps({
            "rows": [
                {"tracking_id": "card-0", "product_title": "Ürün 0", "product_url": "https://www.trendyol.com/p-0",
                 "price": "1.250 TL"},
                {"tracking_id": "togg-1", "product_title": "T10X V2", "product_url": "https://www.togg.com.tr/t10x",
                 "price": "1.900.000 TL"},
            ],
            "stock_rows": [],
        }))

    def event(self, text="", data=None, message_id=60):
        return SimpleNamespace(raw_text=text, sender_id=7, chat_id=7, is_private=True, message_id=message_id,
                               data=data, reply=AsyncMock(), answer=AsyncMock())

    async def test_list_command_paginates_and_opens_card_detail(self):
        with (patch.object(bot, "read_options", return_value={"takip_edilenler": self.cards}),
              patch.object(bot, "SUMMARY_PATH", self.summary_path)):
            ev = self.event("/list")
            await self.conversation.message(ev)
            text, kwargs = ev.reply.call_args.args[0], ev.reply.call_args.kwargs
            self.assertIn("10 kart · Sayfa 1/2", text)
            self.assertEqual(len(kwargs["buttons"]), 9)  # 8 cards + pagination row
            await self.conversation.callback(self.event(data=b"m:l:1"))
            page2_text = self.client.edit_message.call_args.args[2]
            self.assertIn("Sayfa 2/2", page2_text)
            self.assertEqual(len(self.client.edit_message.call_args.kwargs["buttons"]), 3)  # 2 cards + prev
            togg_tok = bot._card_token("togg-1")
            await self.conversation.callback(self.event(data=f"m:c:{togg_tok}:1".encode()))
            detail_text = self.client.edit_message.call_args.args[2]
            detail_buttons = self.client.edit_message.call_args.kwargs["buttons"]
            self.assertIn("T10X V2", detail_text)
            self.assertIn("1.900.000 TL", detail_text)
            self.assertEqual(len(detail_buttons[1]), 1)  # Togg hides mute button

    async def test_card_toggle_active_and_silent_saves_options(self):
        options = {"takip_edilenler": [dict(c) for c in self.cards], "interval_seconds": 60}
        tok0 = bot._card_token("card-0")
        togg_tok = bot._card_token("togg-1")
        with (patch.object(bot, "read_options", return_value=options),
              patch.object(bot.shared, "read_options", return_value=options),
              patch.object(bot.shared, "save_options_and_restart") as save,
              patch.object(bot, "SUMMARY_PATH", self.summary_path)):
            await self.conversation.callback(self.event(data=f"m:t:{tok0}:0".encode()))
            self.assertFalse(save.call_args.args[0]["takip_edilenler"][0]["active"])
            self.assertEqual(save.call_args.args[0]["interval_seconds"], 60)
            await self.conversation.callback(self.event(data=f"m:s:{tok0}:0".encode()))
            self.assertTrue(save.call_args.args[0]["takip_edilenler"][0]["silent"])
            togg_ev = self.event(data=f"m:s:{togg_tok}:1".encode())
            await self.conversation.callback(togg_ev)
            togg_ev.answer.assert_awaited_once_with("Togg kartı sessize alınamaz.", alert=True)

    async def test_card_target_price_edit_via_button_and_manual_text_and_cancel(self):
        options = {"takip_edilenler": [dict(c) for c in self.cards]}
        tok0 = bot._card_token("card-0")
        with (patch.object(bot, "read_options", return_value=options),
              patch.object(bot.shared, "read_options", return_value=options),
              patch.object(bot.shared, "save_options_and_restart") as save,
              patch.object(bot, "SUMMARY_PATH", self.summary_path)):
            await self.conversation.callback(self.event(data=f"m:p:{tok0}:0".encode(), message_id=77))
            pending = self.conversation.load()
            self.assertEqual(pending["stage"], "edit_price")
            await self.conversation.callback(self.event(data=f"m:x:{tok0}:0".encode(), message_id=77))
            self.assertIsNone(self.conversation.load())
            await self.conversation.callback(self.event(data=f"m:p:{tok0}:0".encode(), message_id=77))
            flow = self.conversation.load()["flow"]
            await self.conversation.callback(self.event(data=f"m:pv:{flow}:0".encode(), message_id=77))
            self.assertEqual(save.call_args.args[0]["takip_edilenler"][0]["target_price"], 1200.0)
            self.assertIsNone(self.conversation.load())
            await self.conversation.callback(self.event(data=f"m:p:{tok0}:0".encode(), message_id=78))
            bad = self.event("abc")
            await self.conversation.message(bad)
            self.assertIn("sayı olarak yaz", bad.reply.call_args.args[0])
            await self.conversation.message(self.event("950 TL"))
            self.assertEqual(save.call_args.args[0]["takip_edilenler"][0]["target_price"], 950.0)
            self.assertIsNone(self.conversation.load())


class ListenerHardeningTests(unittest.TestCase):
    def test_togg_url_exposes_short_intervals_and_normalizes_priority(self):
        url = "https://www.togg.com.tr/t10x"
        check = {"ok": True, "site": "togg", "search": False, "options": ["model"],
                 "priorities": [[key, PRIORITY_LABELS[key]] for key in TOGG_PRIORITIES],
                 "title": "T10X", "dimensions": {"Model": ["V1", "V2"]}, "defaults": {"Model": ["V1"]}, "variants": []}
        with patch("hermes.web.settings.check_link", return_value=check):
            card = telegram_listener._quick_add_card(url, providers=object())
        self.assertEqual(card["groups"][-1]["values"], [PRIORITY_LABELS[k] for k in TOGG_PRIORITIES])
        with (patch.object(telegram_listener, "read_options", return_value={"takip_edilenler": []}),
              patch.object(telegram_listener, "save_options_and_restart") as save):
            telegram_listener._quick_add_watch(url, Decimal("1500000"), "V1", priority="10s")
            self.assertEqual(save.call_args.args[0]["takip_edilenler"][0]["priority"], "10s")
            telegram_listener._quick_add_watch(url + "#2", Decimal("1500000"), "V1", priority="15m")
            self.assertEqual(save.call_args.args[0]["takip_edilenler"][-1]["priority"], "5m")

    def test_expired_poll_is_pruned_from_disk_on_first_check(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "quick.json"
            old = (telegram_listener.local_now() - timedelta(hours=30)).isoformat()
            path.write_text(json.dumps({"pending": [{"chat_id": "7", "stage": "poll",
                                                      "current": {"message_id": 1}, "created_at": old}]}))
            client = SimpleNamespace(get_messages=AsyncMock())
            with patch.object(telegram_listener, "TELEGRAM_QUICK_ADD_PATH", path):
                self.assertFalse(asyncio.run(telegram_listener._check_open_polls(client)))
            client.get_messages.assert_not_awaited()
            self.assertEqual(json.loads(path.read_text())["pending"], [])

    def test_ssrf_blocks_ipv4_mapped_ipv6_and_non_standard_ports(self):
        for host in ("::ffff:127.0.0.1", "::ffff:192.168.1.143"):
            with self.subTest(host=host), patch.object(telegram_listener.socket, "getaddrinfo",
                                                       return_value=[(0, 0, 0, "", (host, 0))]):
                self.assertFalse(telegram_listener._is_public_address("kisa.example"))
        with patch.object(telegram_listener, "_is_public_address", return_value=True):
            self.assertFalse(telegram_listener._public_http_url("http://example.com:8123/"))
            self.assertTrue(telegram_listener._public_http_url("https://example.com/a"))

    def test_blank_keywords_ignored_and_errors_redacted(self):
        self.assertIsNone(telegram_listener._matching_keyword("deneme", ["", "   ", "..."]))
        self.assertFalse(telegram_listener._has_exclude_keyword("deneme", ["", "   ", "..."]))
        with TemporaryDirectory() as tmp:
            err_path = Path(tmp) / "errors.json"
            status_path = Path(tmp) / "status.json"
            with (patch.object(telegram_listener, "TELEGRAM_ERROR_EVENTS_PATH", err_path),
                  patch.object(telegram_listener, "TELEGRAM_STATUS_PATH", status_path)):
                telegram_listener.record_telegram_error("Hata bot123456:abcdefghijklmnopqrstuvwxyz")
            self.assertNotIn("abcdefghijklmnopqrstuvwxyz", err_path.read_text())
            self.assertNotIn("abcdefghijklmnopqrstuvwxyz", status_path.read_text())

    def test_empty_listened_chats_does_not_register_unfiltered_handler(self):
        cfg = prepare_telegram_config({"telegram_enabled": True, "api_id": "123", "api_hash": "hash",
                                       "telegram_bot_token": "123456:" + "x" * 32,
                                       "telegram_saved_messages_enabled": False})
        cfg.channels = []
        client = SimpleNamespace(
            connect=AsyncMock(), is_user_authorized=AsyncMock(return_value=True),
            get_me=AsyncMock(return_value=SimpleNamespace(id=7)),
            add_event_handler=Mock(), run_until_disconnected=AsyncMock(return_value=None),
            disconnect=AsyncMock(),
        )
        with TemporaryDirectory() as tmp:
            with (patch.object(telegram_listener, "TelegramClient", return_value=client),
                  patch.object(telegram_listener, "TELEGRAM_STATUS_PATH", Path(tmp) / "status.json"),
                  patch.object(telegram_listener, "TELEGRAM_SEEN_MESSAGES_PATH", Path(tmp) / "seen.json"),
                  patch.object(bot, "run_bot", AsyncMock(return_value=None))):
                with self.assertRaises(ConnectionError):
                    asyncio.run(telegram_listener._listen(SimpleNamespace(telegram=cfg), Mock()))
        client.add_event_handler.assert_not_called()


class BotSettingsTests(unittest.TestCase):
    def test_token_is_secret_not_echoed_and_blank_preserves_it(self):
        token = "123456:" + "x" * 32
        html = settings._telegram_section({"telegram_bot_token": token})
        self.assertNotIn(token, html)
        self.assertIn("type='password'", html)
        options = {"telegram_bot_token": token}
        settings._update_telegram_options(options, {"telegram_bot_token": [""]})
        self.assertEqual(options["telegram_bot_token"], token)
        self.assertNotIn(token, repr(prepare_telegram_config(options)))
        with self.assertRaisesRegex(ValueError, "Bot erişim anahtarı geçersiz"):
            settings._update_telegram_options(options, {"telegram_bot_token": ["wrong"]})

    def test_new_token_is_saved_without_changing_other_options(self):
        token = "123456:" + "x" * 32
        options = {"takip_edilenler": [{"id": "kept"}]}
        settings._update_telegram_options(options, {"telegram_bot_token": [token]})
        self.assertEqual(options["telegram_bot_token"], token)
        self.assertEqual(options["takip_edilenler"], [{"id": "kept"}])


class BotTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_login_uses_bot_token_and_memory_session_and_disconnects_on_shutdown(self):
        config = prepare_telegram_config({"api_id": "123", "api_hash": "hash", "telegram_bot_token": "secret-token"})
        client = SimpleNamespace(start=AsyncMock(), get_me=AsyncMock(return_value=SimpleNamespace(username="Hermes_takip_bot")),
                                 add_event_handler=Mock(), run_until_disconnected=AsyncMock(side_effect=asyncio.CancelledError),
                                 disconnect=AsyncMock())
        with (patch.object(bot, "TelegramClient", return_value=client) as factory,
              patch.object(bot.shared, "_update_status") as status):
            with self.assertRaises(asyncio.CancelledError):
                await bot.run_bot(config, 7)
        self.assertIsInstance(factory.call_args.args[0], bot.MemorySession)
        client.start.assert_awaited_once_with(bot_token="secret-token")
        client.disconnect.assert_awaited_once()
        self.assertEqual(client.add_event_handler.call_count, 2)
        status.assert_called_once_with(telegram_bot_state="Dinleniyor", telegram_bot_username="Hermes_takip_bot")

    async def test_failed_bot_login_never_logs_exception_text_or_token(self):
        config = prepare_telegram_config({"telegram_bot_token": "secret-token"})
        client = SimpleNamespace(start=AsyncMock(side_effect=RuntimeError("secret-token")), disconnect=AsyncMock())
        with (patch.object(bot, "TelegramClient", return_value=client), patch.object(bot.shared, "_update_status"),
              patch.object(bot.shared, "record_telegram_error") as error,
              patch.object(bot.asyncio, "sleep", side_effect=asyncio.CancelledError)):
            with self.assertRaises(asyncio.CancelledError):
                await bot.run_bot(config, 7)
        self.assertNotIn("secret-token", str(error.call_args))
        client.disconnect.assert_awaited_once()


class BotPaket4Tests(unittest.IsolatedAsyncioTestCase):
    async def test_check_now_button_and_firsatlar_dusenler_commands(self):
        cards = [{"id": "c1", "name": "Dyson", "target_price": 22000, "url_1": "https://www.hepsiburada.com/dyson-p-1", "active": True}]
        summary_payload = {"rows": [{"tracking_id": "c1", "product_url": "https://www.hepsiburada.com/dyson-p-1",
                                     "product_title": "Dyson", "price": "21.499 TL"}]}
        _text, buttons = bot._card_detail_view(cards[0], summary_payload, 0)
        flat = [btn.text for row in buttons for btn in row]
        self.assertIn("⚡ Şimdi kontrol et", flat)

        check_calls = []
        client = SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock())
        conv = bot.Conversation(client, owner_id=7, check_card_now=lambda cid: (check_calls.append(cid) or True, "Sıraya alındı"))
        token = bot._card_token("c1")
        cb_event = SimpleNamespace(sender_id=7, chat_id=7, is_private=True, data=f"m:r:{token}:0".encode(),
                                   message_id=99, answer=AsyncMock())
        with (patch.object(bot, "_load_cards", return_value=cards),
              patch.object(bot, "_load_summary", return_value=summary_payload)):
            await conv.callback(cb_event)
        self.assertEqual(check_calls, ["c1"])
        self.assertIn("Sıraya alındı", client.edit_message.call_args.args[2])

        msg_firsat = SimpleNamespace(sender_id=7, chat_id=7, is_private=True, raw_text="/firsatlar", reply=AsyncMock())
        msg_dusen = SimpleNamespace(sender_id=7, chat_id=7, is_private=True, raw_text="/dusenler", reply=AsyncMock())
        with (patch.object(bot, "_recent_deals_text", return_value="Hermes · Son 7 günün fırsatları (1):"),
              patch.object(bot, "_top_drops_text", return_value="Hermes · Şu an düşüşteki ürünler (1):")):
            await conv.message(msg_firsat)
            await conv.message(msg_dusen)
        self.assertIn("fırsatları", msg_firsat.reply.call_args.args[0])
        self.assertIn("düşüşteki", msg_dusen.reply.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
