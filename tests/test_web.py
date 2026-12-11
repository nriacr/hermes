"""Panel pages, settings forms and the shared ingress/public router."""

import gzip
import threading
import time
import json
import re
import unittest

from hermes.web.assets import APP_CSS
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

from support import TempData

from types import SimpleNamespace

from hermes.config import prepare_watches
from hermes.errors import HermesError
from hermes.models import ProductPreview, VariantPreview
from hermes import history as history_module
from hermes.history import History
from hermes.diagnostics import Diagnostics
from hermes.utils import SystemLoad, parse_decimal, utc_now
from hermes.web import assets, dashboard, server, settings
from hermes.web import statistics as statistics_page
from hermes.web.access import WebAccess

TOKEN = "t" * 32


class FakeRuntime:
    config_error = ""

    def __init__(self):
        self.resets = []

    def health(self):
        return True, "ok"

    def reset_notifications(self):
        self.resets.append("notifications")
        return True, "Bildirimler sıfırlandı."

    def reset_statistics(self):
        self.resets.append("statistics")
        return True, "İstatistik geçmişi silindi (3 okuma)."

    def reset_price_history(self):
        self.resets.append("history")
        return True, "Min/maks sıfırlandı."


class DataFilesMixin:
    """Points the panel at a private /data directory."""

    def setUp(self):
        self.data = TempData()
        server.refresh_public_options()
        dashboard.clear_dashboard_cache()
        root = self.data.root
        self.options_path = root / "options.json"
        self.options_path.write_text(json.dumps({"takip_edilenler": []}), encoding="utf-8")
        self.patches = [
            patch("hermes.web.access.ACCESS_PATH", root / "web_access.json"),
            patch("hermes.config.OPTIONS_PATH", self.options_path),
            patch.object(dashboard, "SUMMARY_PATH", self.data.files.summary),
            patch.object(dashboard, "STATE_PATH", self.data.files.state),
            patch.object(dashboard, "DATABASE_PATH", self.data.files.database),
            patch.object(statistics_page, "DATABASE_PATH", self.data.files.database),
            patch.object(dashboard, "TELEGRAM_STATUS_PATH", root / "status.json"),
            patch.object(settings, "SUMMARY_PATH", self.data.files.summary),
            patch.object(settings, "STATE_PATH", self.data.files.state),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.data.cleanup()

    def write_options(self, options):
        self.options_path.write_text(json.dumps(options), encoding="utf-8")
        server.refresh_public_options()

    def authorized_request(self, router, path, method="GET", body=b"", public_only=False):
        request = server.split_request(path, method, body, public_only)
        if not request:
            return server.NOT_FOUND
        sessions = getattr(router, "_test_sessions", {})
        if request.scope not in sessions:
            sessions[request.scope] = router.access.create_session(request.scope, authenticated=True)
            router._test_sessions = sessions
        token, session = sessions[request.scope]
        request.cookie = f"hermes_session={token}"
        if method == "POST":
            request.body = body + (b"&" if body else b"") + f"csrf_token={session.csrf}".encode()
        return router.handle(request)


def price_row(**fields):
    row = {"seller": "Amazon", "product_title": "Ürün", "product_url": "https://www.amazon.com.tr/dp/B000000001",
           "price": "12.999 TL", "target": "13.000 TL", "difference": "-1 TL", "min_price": "12.999 TL", "max_price": "12.999 TL"}
    row.update(fields)
    return row


class RouterTests(DataFilesMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.runtime = FakeRuntime()
        self.router = server.Router(self.runtime)

    def request(self, path, method="GET", body=b"", public_only=False):
        return self.authorized_request(self.router, path, method, body, public_only)

    def test_ingress_pages_and_assets_are_served(self):
        for path in ("/", "/statistics", "/settings", "/restarting"):
            with self.subTest(path=path):
                response = self.request(path)
                self.assertEqual(response.status, 200)
                self.assertIn(b"app.css?v=", response.payload)
        self.assertEqual(self.request("/app.css").content_type, "text/css; charset=utf-8")
        self.assertIn(b"waitForHermes", self.request("/restart.js").payload)
        self.assertEqual(self.request("/health").payload, b"ok\n")
        self.assertEqual(self.request("/unknown").status, 404)
        self.assertEqual(self.request("/link-test").status, 404)  # the link test was removed in 3.11
        self.assertEqual(self.request("/link-test", "POST").status, 404)

    def test_public_surface_needs_an_enabled_long_token(self):
        self.assertEqual(self.request(f"/public/{TOKEN}/", public_only=True).status, 404)
        self.write_options({"public_dashboard_enabled": True, "public_dashboard_token": TOKEN})
        self.assertEqual(self.request(f"/public/{TOKEN}/", public_only=True).status, 200)
        self.assertEqual(self.request("/public/" + "x" * 32 + "/", public_only=True).status, 404)
        self.write_options({"public_dashboard_enabled": True, "public_dashboard_token": "short"})
        self.assertEqual(self.request("/public/short/", public_only=True).status, 404)
        # The public port serves nothing but the token surface and health.
        self.assertEqual(self.request("/settings", public_only=True).status, 404)
        self.assertEqual(self.request("/health", public_only=True).status, 200)

    def test_top_bar_has_logo_and_gear_and_one_button_row_sits_under_settings(self):
        for path in ("/", "/statistics"):
            page = self.request(path).payload.decode()
            self.assertIn("<a class='badge' href='./'", page)
            self.assertIn("class='gear-button' href='./settings'", page)
            self.assertNotIn("page-links", page)
        settings_page = self.request("/settings").payload.decode()
        self.assertIn("<a class='badge' href='./'", settings_page)
        self.assertIn("aria-current='page'", settings_page)
        row = settings_page[settings_page.index("tool-actions"):]
        row = row[:row.index("</div>")]
        self.assertIn("href='./statistics'>İstatistik</a>", row)
        self.assertIn("action='./restart' data-confirm='Hermes yeniden başlatılacak, süren tarama yarıda kalır. Devam?", row)
        self.assertGreater(row.index("Hermes'i yeniden başlat"), row.index("İstatistik"))
        self.assertNotIn("link-test", settings_page)
        self.assertNotIn(">Test</a>", settings_page)
        self.assertNotIn("Özet Tablo</a>", settings_page)
        for label in ("Pushover testi", "Bildirim Sıfırla", "Min/Maks Sıfırla"):
            self.assertIn(label, row)
            self.assertNotIn(label, self.request("/").payload.decode())
        self.assertGreater(row.index("data-discard>Vazgeç"), row.index("Hermes'i yeniden başlat"))
        self.assertGreater(row.index("form='settings-form' data-apply>Değişiklikleri uygula"), row.index("data-discard>Vazgeç"))
        self.assertNotIn("Ayarlar açık", settings_page)
        topbar = settings_page[settings_page.index("class='topbar'"):settings_page.index("page-heading")]
        self.assertLess(topbar.index("aria-label='Kilitle'"), topbar.index("aria-label='Ayarlar'"))

    def test_settings_page_has_bulk_tools_and_one_picker_per_saved_card(self):
        page = self.request("/settings").payload.decode()
        self.assertIn("data-bulk-tools", page)
        self.assertIn("data-bulk-set-priority", page)
        self.assertNotIn("data-new-watch='true'><summary><input type='checkbox' class='bulk-pick'", page)
        self.assertNotIn("name='bulk", page)

    def test_unsupported_site_is_refused_with_the_supported_list(self):
        form = {"watches_count": ["1"], "watches_0_name": ["x"], "watches_0_target_price": ["100"],
                "watches_0_url_1": ["https://www.example.com/urun/1"]}
        with self.assertRaisesRegex(ValueError, "Desteklenmeyen site alan adı: www.example.com. Desteklenen siteler: Amazon, Hepsiburada"):
            settings.build_watches(form)

    def test_no_page_carries_an_inline_script_and_the_confirm_script_is_served(self):
        for path in ("/", "/statistics", "/settings"):
            page = self.request(path).payload.decode()
            self.assertNotRegex(page, r"<script(?![^>]*\ssrc=)[^>]*>", path)
        self.assertIn("form[data-confirm]", self.request("/confirm.js").payload.decode())
        self.assertIn("confirm.js", self.request("/settings").payload.decode())

    def test_restart_button_restarts_hermes_through_home_assistant_on_both_surfaces(self):
        self.write_options({"public_dashboard_enabled": True, "public_dashboard_token": TOKEN})
        with patch.object(settings, "schedule_restart") as restart:
            ingress = self.request("/restart", "POST")
            public = self.request(f"/public/{TOKEN}/restart", "POST", public_only=True)
        self.assertEqual(restart.call_count, 2)
        self.assertEqual(ingress.status, 303)
        self.assertTrue(ingress.headers["Location"].startswith("./restarting?msg="))
        self.assertTrue(public.headers["Location"].startswith(f"/public/{TOKEN}/restarting?msg="))
        page = self.request("/restarting?msg=Hermes+yeniden+ba%C5%9Flat%C4%B1l%C4%B1yor%3B+ayarlar+de%C4%9Fi%C5%9Fmedi.").payload.decode()
        self.assertIn("Hermes yeniden başlatılıyor; ayarlar değişmedi.", page)
        self.assertNotIn("kaydedildi", page)
        with patch.object(settings, "schedule_restart", side_effect=RuntimeError("Supervisor yok")):
            failed = self.request("/restart", "POST")
        self.assertIn("saved=fail", failed.headers["Location"])

    def test_public_pages_link_inside_the_token_surface(self):
        self.write_options({"public_dashboard_enabled": True, "public_dashboard_token": TOKEN})
        page = self.request(f"/public/{TOKEN}/statistics", public_only=True).payload.decode()
        self.assertIn(f"/public/{TOKEN}/settings", page)
        self.assertIn(f"/public/{TOKEN}/app.css", page)
        settings_page = self.request(f"/public/{TOKEN}/settings", public_only=True).payload.decode()
        self.assertIn(f"action='/public/{TOKEN}/settings/save'", settings_page)

    def test_ingress_relative_links_and_redirects_resolve_from_each_page(self):
        page = self.request("/settings").payload.decode()
        self.assertIn("action='./settings/save'", page)
        self.assertIn("href='./statistics'", page)
        with patch.object(server, "handle_settings_save", return_value=(True, "Kaydedildi.")):
            response = self.request("/settings/save", "POST", b"operation=update_existing")
        self.assertEqual(response.status, 303)
        self.assertTrue(response.headers["Location"].startswith("../restarting?"))
        response = self.request("/reset-notifications", "POST")
        self.assertTrue(response.headers["Location"].startswith("./settings?saved=ok"))
        self.assertEqual(self.runtime.resets, ["notifications"])

    def test_public_actions_redirect_inside_the_token_surface(self):
        self.write_options({"public_dashboard_enabled": True, "public_dashboard_token": TOKEN})
        response = self.request(f"/public/{TOKEN}/reset-price-history", "POST", public_only=True)
        self.assertTrue(response.headers["Location"].startswith(f"/public/{TOKEN}/settings?saved=ok"))
        with patch.object(server, "handle_settings_save", return_value=(False, "Hata")):
            response = self.request(f"/public/{TOKEN}/settings/save", "POST", b"x=1", public_only=True)
        self.assertTrue(response.headers["Location"].startswith(f"/public/{TOKEN}/settings?saved=fail"))

    def test_restart_page_polls_health_on_its_own_surface(self):
        self.write_options({"public_dashboard_enabled": True, "public_dashboard_token": TOKEN})
        page = self.request(f"/public/{TOKEN}/restarting?msg=Kaydedildi", public_only=True).payload.decode()
        self.assertIn(f"data-health-path='/public/{TOKEN}/health'", page)
        self.assertIn(f"data-settings-path='/public/{TOKEN}/settings'", page)
        ingress = self.request("/restarting?return_to_main=1").payload.decode()
        self.assertIn("data-health-path='./health'", ingress)
        self.assertIn("data-return-path='./'", ingress)
        # Saving or restarting returns to the open home page by default: the PIN session ends with the restart.
        self.assertIn(f"data-return-path='/public/{TOKEN}/'", page)
        self.assertIn("data-return-path='./'", self.request("/restarting").payload.decode())
        self.assertIn("data-return-path='./settings'", self.request("/restarting?return_to_main=0").payload.decode())

    def test_save_and_restart_redirect_to_the_page_that_returns_home(self):
        with patch.object(server, "handle_settings_save", return_value=(True, "Kaydedildi")):
            response = self.request("/settings/save", "POST", b"x=1")
        self.assertIn("return_to_main=1", response.headers["Location"])
        with patch.object(server, "handle_restart", return_value=(True, "Yeniden")):
            self.assertIn("return_to_main=1", self.request("/restart", "POST").headers["Location"])

    def test_live_data_refreshes_in_place_on_both_surfaces(self):
        self.data.write_summary({"rows": [price_row(product_title="Canlı ürün")], "checked_at": "2026-10-03 20:00:00"})
        page = self.request("/").payload.decode()
        self.assertIn("data-live-url='./live/dashboard' data-live-interval='15'", page)
        self.assertIn("data-live-url='./live/statistics?p=24h' data-live-interval='60'", self.request("/statistics").payload.decode())
        self.assertIn("src='./live.js?v=", page)  # versioned, so a new release is never served from cache
        self.assertIn("<noscript><meta http-equiv='refresh' content='60'></noscript>", page)
        response = self.request("/live/dashboard")
        self.assertEqual(response.content_type, "application/json; charset=utf-8")
        live = json.loads(response.payload)["html"]
        self.assertIn("Canlı ürün", live)
        self.assertNotIn("Bildirim Sıfırla", live)  # actions stay outside the refreshed block
        self.assertIn("Kontrol sıklığı", json.loads(self.request("/live/statistics").payload)["html"])
        self.write_options({"public_dashboard_enabled": True, "public_dashboard_token": TOKEN})
        public_page = self.request(f"/public/{TOKEN}/", public_only=True).payload.decode()
        self.assertIn(f"data-live-url='/public/{TOKEN}/live/dashboard'", public_page)
        public_live = self.request(f"/public/{TOKEN}/live/dashboard", public_only=True)
        self.assertEqual(public_live.status, 200)
        self.assertIn("Canlı ürün", json.loads(public_live.payload)["html"])
        self.assertEqual(self.request("/public/" + "x" * 32 + "/live/dashboard", public_only=True).status, 404)

    def test_live_script_keeps_open_groups_and_scroll(self):
        script = self.request("/live.js").payload.decode()
        for text in ("details[data-key][open]", "window.scrollTo", "document.hidden", "data.same", "&v=", "liveInterval"):
            self.assertIn(text, script)

    def test_unchanged_live_block_is_not_sent_again(self):
        from hermes.constants import APP_VERSION
        first = json.loads(self.request("/live/statistics").payload)
        self.assertIn("html", first)
        again = json.loads(self.request(f"/live/statistics?v={first['v']}").payload)
        self.assertEqual(again, {"v": first["v"], "app": APP_VERSION, "same": True})
        self.assertIn("html", json.loads(self.request("/live/statistics?v=eski").payload))

    def test_unhealthy_monitor_answers_503(self):
        self.runtime.health = lambda: (False, "izleyici çalışmıyor")
        response = self.request("/health")
        self.assertEqual(response.status, 503)

    def test_config_error_is_shown_on_the_dashboard(self):
        self.runtime.config_error = "Pushover anahtarları zorunlu."
        page = self.request("/").payload.decode()
        self.assertIn("Ayarlarda hata var", page)
        self.assertIn("Pushover anahtarları zorunlu.", page)


class LiveServerTests(DataFilesMixin, unittest.TestCase):
    def test_real_http_server_serves_pages_actions_and_health(self):
        import urllib.request

        runtime = FakeRuntime()
        access = WebAccess(self.data.root / "web_access.json")
        token, session = access.create_session("/", authenticated=True)
        httpd = server.start_server(server.Router(runtime, access), 0, public_only=False)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            with urllib.request.urlopen(f"{base}/health", timeout=5) as response:
                self.assertEqual(response.read(), b"ok\n")
            with urllib.request.urlopen(f"{base}/", timeout=5) as response:
                self.assertIn("Özet Tablo", response.read().decode())
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertIsNone(response.headers["Content-Encoding"])
            request = urllib.request.Request(f"{base}/", headers={"Accept-Encoding": "gzip"})
            with urllib.request.urlopen(request, timeout=5) as response:
                self.assertEqual(response.headers["Content-Encoding"], "gzip")
                self.assertIn("Özet Tablo", gzip.decompress(response.read()).decode())

            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args, **kwargs):
                    return None

            opener = urllib.request.build_opener(NoRedirect)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                opener.open(urllib.request.Request(f"{base}/reset-notifications", data=f"csrf_token={session.csrf}".encode(),
                                                   headers={"Cookie": f"hermes_session={token}"}, method="POST"), timeout=5)
            caught.exception.close()
            self.assertEqual(caught.exception.code, 303)
            self.assertTrue(caught.exception.headers["Location"].startswith("./settings?saved=ok"))
            self.assertEqual(runtime.resets, ["notifications"])
        finally:
            httpd.shutdown()
            httpd.server_close()


class FramingTests(DataFilesMixin, unittest.TestCase):
    def _headers(self, public_only):
        import urllib.request

        httpd = server.start_server(server.Router(FakeRuntime(), WebAccess(self.data.root / "web_access.json")), 0,
                                    public_only=public_only)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}/health", timeout=5) as response:
                return response.headers
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_public_surface_cannot_be_embedded_but_ingress_stays_embeddable(self):
        public = self._headers(True)
        self.assertEqual(public["X-Frame-Options"], "DENY")
        self.assertEqual(public["Content-Security-Policy"], "frame-ancestors 'none'")
        ingress = self._headers(False)
        self.assertIsNone(ingress["X-Frame-Options"])
        self.assertIsNone(ingress["Content-Security-Policy"])


class DashboardTests(DataFilesMixin, unittest.TestCase):
    def test_failed_variants_show_exact_identity_link_time_and_no_duplicate_watch_error(self):
        self.data.write_state({"watch": {"site": "amazon", "watch_name": "Telefon", "last_error": "Fiyat yok",
                                        "last_checked_at": utc_now()}})
        context = {"site": "amazon", "watch_name": "Telefon", "watch_url": "https://example.test/root", "failures": [
            {"product_title": "iPhone Pro Max 512 GB / Gümüş Rengi", "variant": "512 GB / Gümüş Rengi",
             "product_url": "https://example.test/silver", "reason": "Fiyat yok"},
            {"product_title": "iPhone Pro 256 GB / Burgonya", "variant": "256 GB / Burgonya",
             "product_url": "https://example.test/burgundy", "reason": "Stok doğrulanamadı"}]}
        diagnostics = Diagnostics(self.data.files.database)
        for kind in ("partial", "read"):
            diagnostics.incident("watch", kind, "Fiyat yok", "Diğer varyantlar okunuyor", context=context)
        for base in (".", "/public/test-access"):
            html = dashboard._build_dashboard_live_html(base)
            self.assertIn("Açık sorunlar <small>2", html)
            self.assertIn("<strong>iPhone Pro Max</strong>", html)
            self.assertIn("512 GB / Gümüş", html)
            self.assertIn("<strong>iPhone Pro</strong>", html)
            self.assertIn("256 GB / Burgonya", html)
            self.assertIn("href='https://example.test/silver'", html)
            self.assertIn("href='https://example.test/burgundy'", html)
            self.assertEqual(html.count("class='problem-row'"), 2)
            self.assertNotIn("Son hata:", html)
            self.assertNotIn("href='https://example.test/root'", html)

    def test_unknown_error_identity_is_not_inferred_and_unsafe_links_are_not_rendered(self):
        diagnostic = Diagnostics(self.data.files.database)
        diagnostic.incident("watch", "partial", "Fiyat yok", context={"site": "amazon", "failures": [
            {"product_title": "", "variant": "Burgonya", "product_url": "javascript:alert(1)", "reason": "<script>"}]})
        html = self.live()
        self.assertIn("Ürün adı bu okumada alınamadı", html)
        self.assertIn("Burgonya</span>", html)
        self.assertIn("Okuma hatası", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("javascript:", html)

    def test_site_theme_classes_are_distinct(self):
        expected = {"Amazon": "site-amazon", "Hepsiburada": "site-hepsiburada", "Trendyol": "site-trendyol",
                    "Network": "site-network", "Beymen Club": "site-beymenclub",
                    "Zara": "site-zara", "H&M": "site-hm"}
        self.assertEqual({seller: dashboard.site_theme_class(seller) for seller in expected}, expected)

    def test_recent_errors_from_every_watch_are_listed_after_the_summary(self):
        self.data.write_state({
            "first": {"site": "amazon", "watch_name": "iPhone", "configured_url": "https://www.amazon.com.tr/dp/B000000001",
                      "last_checked_at": utc_now(), "last_error": "İlk hata"},
            "second": {"site": "hepsiburada", "configured_url": "https://www.hepsiburada.com/x-p-1",
                       "last_checked_at": utc_now(), "last_error": "İkinci hata"},
            "old": {"site": "zara", "last_checked_at": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(), "last_error": "Eski"},
        })
        self.data.write_summary({"rows": [price_row()]})
        html = dashboard.render_dashboard_page(".", {}).decode()
        self.assertIn("Açık sorunlar <small>2</small>", html)
        self.assertIn("<strong>iPhone</strong>", html)
        self.assertNotIn("Eski", html)
        self.assertGreater(html.index("Açık sorunlar <small>"), html.index("Özet Tablo"))
        self.data.write_state({})
        dashboard.clear_dashboard_cache()
        self.assertIn("Şu anda açık sorun yok", dashboard.render_dashboard_page(".", {}).decode())

    def test_error_links_of_variants_are_listed(self):
        details = dashboard.error_link_details("https://www.hepsiburada.com/a-p-1 | Fiyat yok; https://www.hepsiburada.com/b-p-2 | Erişim yok")
        self.assertEqual([item["url"] for item in details], ["https://www.hepsiburada.com/a-p-1", "https://www.hepsiburada.com/b-p-2"])
        self.assertEqual(dashboard.clean_error_message("https://x.test | Site 403"), "Site 403")

    def live(self):
        return dashboard._build_dashboard_live_html(".")

    def test_multi_result_watch_gets_its_own_section_with_variant_tags(self):
        rows = [price_row(product_title="Juo Q3, 256 GB / Yeşil", product_url="https://example.test/green", price="14.000 TL",
                          search_group="g", search_group_label="Juo Q3"),
                price_row(product_title="Juo Q3, 256 GB / Kırmızı", product_url="https://example.test/red", price="14.500 TL",
                          search_group="g", search_group_label="Juo Q3")]
        self.data.write_summary({"rows": rows})
        html = self.live()
        self.assertIn("<h3 class='ov-group-head site-amazon'>", html)
        self.assertIn("2 sonuç", html)
        self.assertIn("<em>Yeşil</em>", html)
        self.assertIn("<em>Kırmızı</em>", html)
        self.assertNotIn("<em>256 GB</em>", html)  # shared by every result, so it is not a difference

    def test_watching_tiles_are_ordered_by_distance_to_target_and_single_groups_stay_plain(self):
        rows = [price_row(product_title="Uzak", product_url="https://example.test/far", price="20.000 TL"),
                price_row(product_title="Yakın", product_url="https://example.test/near", price="13.100 TL"),
                price_row(product_title="Tek", product_url="https://example.test/one", price="16.000 TL",
                          search_group="g", search_group_label="Tek")]
        self.data.write_summary({"rows": rows})
        html = self.live()
        self.assertEqual([html.index(f"aria-label='{title}'") for title in ("Yakın", "Tek", "Uzak")],
                         sorted(html.index(f"aria-label='{title}'") for title in ("Yakın", "Tek", "Uzak")))
        self.assertNotIn("ov-group-head", html)

    def test_deals_come_first_with_the_biggest_discount_first_and_only_watching_rows_are_tiles(self):
        rows = [price_row(product_title="Az indirim", product_url="https://example.test/a", price="12.900 TL"),
                price_row(product_title="Çok indirim", product_url="https://example.test/b", price="10.000 TL"),
                price_row(product_title="Hedef üstü", product_url="https://example.test/c", price="14.000 TL")]
        self.data.write_summary({"rows": rows})
        html = self.live()
        self.assertEqual(html.count("class='ov-deal "), 2)
        self.assertEqual(html.count("class='ov-tile "), 1)
        self.assertLess(html.index("aria-label='Çok indirim'"), html.index("aria-label='Az indirim'"))
        self.assertIn("<div class='ov-num deal'><b>2</b><span>fırsat</span></div>", html)
        self.assertIn("−%23,1<small>hedefin altında</small>", html)

    def test_site_filter_chips_list_only_sellers_that_have_tiles(self):
        self.data.write_summary({"rows": [price_row(price="14.000 TL"), price_row(seller="Network", product_url="https://n.test/p", price="14.000 TL")]})
        html = self.live()
        self.assertIn("data-filter='site-amazon'", html)
        self.assertIn("data-filter='site-network'", html)
        self.assertNotIn("data-filter='site-zara'", html)

    def test_stock_rows_show_reason_target_link_and_when_they_were_last_checked(self):
        stamp = (datetime.now(timezone.utc) - timedelta(days=2, minutes=1)).isoformat()
        self.data.write_summary({"rows": [], "stock_rows": [
            {"seller": "Zara", "product_title": "Polo / M", "product_url": "https://zara.test/p", "target": "1.500 TL",
             "reason": "Zara beden stokta değil: M", "checked_at": stamp},
            {"seller": "H&M", "product_title": "Pantolon / L", "target": "1.200 TL"}]})
        html = self.live()
        self.assertIn("<li class='ov-row site-zara'>", html)
        self.assertIn("<a href='https://zara.test/p'", html)
        self.assertIn("Zara · Zara beden stokta değil: M · hedef 1.500 TL", html)
        self.assertIn("<span class='ov-ago'>2 gün önce</span>", html)
        self.assertIn("<span class='ov-ago'>-</span>", html)
        self.assertIn("Stokta yok <small>2</small>", html)
        self.assertIn("H&amp;M · Stokta yok · hedef 1.200 TL", html)

    def test_warehouse_offers_are_tagged_and_have_no_scan_interval(self):
        self.data.write_summary({"rows": [price_row(is_warehouse=True)]})
        html = self.live()
        self.assertIn("<span class='ov-depo'>DEPO</span>", html)
        self.assertNotIn("Tarama sıklığı", html)
        self.assertIn("<span class='ov-depo'>DEPO</span>", html.split("<div class='ov-detail'")[0])  # on the visible card
        self.data.write_summary({"rows": [price_row(is_warehouse=True), price_row(product_url="https://example.test/n")]})
        deals = self.live()
        self.assertEqual(deals.count("ov-deal-depo"), 1)  # only the Depo deal card turns yellow
        self.assertIn(".ov-deal-depo", APP_CSS)
        self.data.write_summary({"rows": [price_row(is_warehouse=True, price="14.000 TL"), price_row(product_url="https://example.test/n", price="14.000 TL")]})
        self.assertEqual(self.live().count("ov-tile-depo"), 1)  # a watching Depo tile is yellow too
        self.assertIn(".ov-tile-depo", APP_CSS)
        self.data.write_summary({"rows": [price_row(is_warehouse=True, price="14.000 TL")]})
        self.assertIn("<div class='ov-vars'><span class='ov-depo'>DEPO</span></div>", self.live().split("<div class='ov-detail'")[0])
        self.data.write_summary({"rows": [price_row(price="14.000 TL")]})
        self.assertNotIn("DEPO", self.live())

    def test_detail_shows_eight_interval_dots_and_migrates_legacy_rows(self):
        steps = (("1m", "1 dk"), ("5m", "5 dk"), ("15m", "15 dk"), ("30m", "30 dk"),
                 ("60m", "60 dk"), ("3h", "3 saat"), ("6h", "6 saat"), ("12h", "12 saat"),
                 ("cycle", "1 dk"), ("high", "6 saat"))
        for priority, short in steps:
            with self.subTest(priority=priority):
                self.data.write_summary({"rows": [price_row(priority=priority)]})
                html = self.live()
                expected = {"cycle": "1m", "high": "6h"}.get(priority, priority)
                self.assertIn(f"priority-{expected}", html)
                self.assertIn(f'title="{short} arayla taranır"', html)
                self.assertIn(f"</i>{short}</b>", html)
        colors = [APP_CSS.split(f".priority-{key} {{ --priority-color:")[1].split(";")[0]
                  for key, _label in steps[:8]]
        self.assertEqual(len(set(colors)), 8)
        self.assertEqual((colors[0], colors[-1]), ("#e30a17", "#3fbf6a"))
        ramp = [APP_CSS.split(f".ov .priority-{key} {{ --priority-color:")[1].split(";")[0] for key, _label in steps[:8]]
        self.assertEqual((len(set(ramp)), ramp[0], ramp[-1]), (8, "#ffffff", "#606078"))  # overview: one grey ramp
        self.assertIn("background:var(--priority-color)", APP_CSS)
        self.assertIn("color:var(--priority-color)", APP_CSS)

    def test_stock_count_leaves_the_title_and_the_full_detail_is_in_the_sheet(self):
        self.data.write_summary({"rows": [price_row(product_title="Edifier M60 (Stok 5)", price="14.000 TL", min_price="12.000 TL",
                                                    max_price="15.000 TL", price_checked_at=utc_now())]})
        html = self.live()
        self.assertIn("<h4 title='Edifier M60'>Edifier M60</h4>", html)
        self.assertIn("<span>Stok</span><b>5 adet</b>", html)
        for fact in ("En düşük</span><b>12.000 TL", "En yüksek</span><b>15.000 TL", "Satıcı</span><b>Amazon",
                     "Son güncelleme</span><b>az önce", "Hedef 13.000 TL", "hedefe 1.000 TL var", "Ürüne git"):
            self.assertIn(fact, html)

    def test_price_line_comes_from_the_price_history_database(self):
        url = "https://www.amazon.com.tr/dp/B000000001"
        self.data.write_state({"offer": {"url": url, "tracking_id": "card1", "is_warehouse": False}})
        store = History.at(self.data.files.database)
        store.record_price("offer", "amazon", "Ürün", Decimal("16000"), datetime.now(timezone.utc) - timedelta(days=9))
        store.record_price("offer", "amazon", "Ürün", Decimal("14000"), datetime.now(timezone.utc) - timedelta(days=2))
        store.close()
        self.data.write_summary({"rows": [price_row(price="14.000 TL", tracking_id="card1")]})
        html = self.live()
        self.assertIn("class='ov-chart'", html)
        self.assertIn("data-points='[[", html)  # [x, y, epoch, price] per stored change, for the hover bubble
        self.assertIn(", 16000]", html)
        self.assertIn("class='ov-cross'", html)
        self.assertIn("<span class='ov-chg down' title='İlk kayıtlı fiyata göre (", html)  # 16.000 -> 14.000
        self.assertIn("▼ %12,5</span>", html)
        self.assertIn("<span>İlk kayıtlı fiyat</span><b>16.000 TL</b>", html)
        self.assertIn("Takip başlangıcı", html)
        self.data.write_summary({"rows": [price_row(price="14.000 TL", tracking_id="other card")]})
        self.assertIn("class='ov-chart'", self.live())  # a new product gets a flat line from its first price
        self.assertIn("<span class='ov-chg flat'>yeni</span>", self.live())

    def test_depo_and_new_offer_of_one_product_share_a_chart_with_two_lines(self):
        url = "https://www.amazon.com.tr/dp/B000000001"
        self.data.write_state({"new": {"url": url, "tracking_id": "c1", "is_warehouse": False},
                               "depo": {"url": url, "tracking_id": "c1", "is_warehouse": True}})
        store = History.at(self.data.files.database)
        now = datetime.now(timezone.utc)
        for key, days, price in (("new", 9, "16000"), ("new", 2, "15000"), ("depo", 8, "12000"), ("depo", 1, "11000")):
            store.record_price(key, "amazon", "Ürün", Decimal(price), now - timedelta(days=days))
        store.close()
        self.data.write_summary({"rows": [price_row(price="15.000 TL", tracking_id="c1"),
                                          price_row(price="11.000 TL", tracking_id="c1", is_warehouse=True)]})
        html = self.live()
        self.assertGreaterEqual(html.count("data-points-b='"), 2)  # each sheet (and range pane) carries the other line
        self.assertIn("<span><i class='ov-sw' style='background:currentColor'></i>Yeni</span>", html)
        self.assertIn("<span><i class='ov-sw' style='background:#ffd35c'></i>Depo</span>", html)
        self.assertIn("stroke='#ffd35c'", html)
        # a product with only one offer keeps the single-line chart
        self.data.write_summary({"rows": [price_row(price="15.000 TL", tracking_id="c1")]})
        single = self.live()
        self.assertNotIn("data-points-b", single)
        self.assertNotIn("ov-legend'", single)

    def test_target_line_follows_recorded_target_changes(self):
        url = "https://www.amazon.com.tr/dp/B000000001"
        self.data.write_state({"offer": {"url": url, "tracking_id": "c1", "is_warehouse": False}})
        store = History.at(self.data.files.database)
        now = datetime.now(timezone.utc)
        store.record_price("offer", "amazon", "Ürün", Decimal("16000"), now - timedelta(days=9))
        store.record_price("offer", "amazon", "Ürün", Decimal("14000"), now - timedelta(days=2))
        store.record_targets({"c1": Decimal("15000")})
        store.record_targets({"c1": Decimal("15000")})  # unchanged: nothing new is stored
        store.record_targets({"c1": Decimal("13000")})
        store.close()
        self.assertEqual(len(history_module.read_targets_by_card(self.data.files.database, ["c1"])["c1"]), 2)
        self.data.write_summary({"rows": [price_row(price="14.000 TL", target="13.000 TL", tracking_id="c1")]})
        html = self.live()
        line = html.split("stroke='#f4f2ff'")[0].rsplit("<path d='", 1)[1]
        self.assertGreaterEqual(line.count(" L"), 2)  # the target moved (15.000 -> 13.000), so the line is not flat
        self.assertNotEqual(line.split(" L")[1].split()[1], line.split(" L")[-1].split()[1])
        # a card with no record keeps a flat line at the current target
        self.data.write_summary({"rows": [price_row(price="14.000 TL", target="13.000 TL", tracking_id="c2")]})
        self.data.write_state({"offer": {"url": url, "tracking_id": "c2", "is_warehouse": False}})
        flat = self.live().split("stroke='#f4f2ff'")[0].rsplit("<path d='", 1)[1]
        self.assertEqual(len({part.split()[1] for part in flat.split("'")[0].replace("M", "").split(" L") if part.strip()}), 1)

    def test_price_that_rose_since_the_first_record_is_marked_up(self):
        self.data.write_state({"offer": {"url": "https://www.amazon.com.tr/dp/B000000001", "tracking_id": "", "is_warehouse": False}})
        store = History.at(self.data.files.database)
        store.record_price("offer", "amazon", "Ürün", Decimal("10000"), datetime.now(timezone.utc) - timedelta(days=3))
        store.close()
        self.data.write_summary({"rows": [price_row(price="14.000 TL")]})
        self.assertIn("▲ %40,0", self.live())

    def _mover_rows(self):
        urls = {name: f"https://www.amazon.com.tr/dp/B00000000{n}" for n, name in enumerate("abcde", 1)}
        self.data.write_state({name: {"url": url, "tracking_id": "", "is_warehouse": False} for name, url in urls.items()})
        now = datetime.now(timezone.utc)
        store = History.at(self.data.files.database)
        for name, price, days in (("a", "10000", 12), ("a", "12000", 2), ("b", "16000", 12), ("b", "14000", 2),
                                  ("c", "9000", 9), ("d", "9000", 1),
                                  ("e", "20000", 9), ("e", "10000", 8)):
            store.record_price(name, "amazon", "Ürün", Decimal(price), now - timedelta(days=days))
        store.close()
        prices = {"a": "12.000 TL", "b": "14.000 TL", "c": "9.000 TL", "d": "9.000 TL", "e": "10.000 TL"}
        return [price_row(product_title=name.upper(), product_url=urls[name], price=prices[name], min_price=prices[name],
                          target="5.000 TL") for name in "abcde"]

    def test_list_opens_with_biggest_falls_then_rises_by_percent_and_shows_each_offer_once(self):
        self.data.write_summary({"rows": self._mover_rows()})
        html = self.live()
        grid = html[html.index("<div class='ov-tiles ov-list'>"):]
        self.assertTrue(grid.index("data-mv='fall'") < grid.index("aria-label='B'") < grid.index("data-mv='rise'")
                        < grid.index("aria-label='A'") < grid.index("aria-label='C'"))
        self.assertIn("▼ %12,5", grid)
        self.assertIn("▲ %20,0", grid)
        self.assertIn("Son 3 günün ortanca fiyatı, önceki 7 güne göre", grid)
        self.assertIn(">Düşüştekiler</legend>", grid)
        self.assertNotIn("En düşük fiyatta", html)
        # E fell 50% eight days ago: the baseline already reflects the lower price.
        movers = grid[:grid.rindex("</fieldset>")]
        self.assertNotIn("aria-label='E'", movers)
        list_tiles = [tile for tile in re.findall(r"<article class='ov-tile [^>]*>", html) if "ov-mv" not in tile]
        self.assertEqual(len([tile for tile in list_tiles if " hidden " in tile]), 2)

    def test_sustained_price_change_uses_two_windows_and_checks_current_price(self):
        now = datetime.now().astimezone()
        cases = (
            ("düşüş kalıcı", [(9, 1000), (5, 900)], "-10"),
            ("artış kalıcı", [(9, 1000), (2, 1200)], "20"),
            ("bugün düştü", [(9, 1000), (0, 900)], None),
            ("kampanya geri döndü", [(9, 1000), (2, 900), (0, 1000)], None),
            ("yön tersine döndü", [(9, 1000), (2, 900), (0, 1100)], None),
            ("yetersiz geçmiş", [(8, 1000), (2, 900)], None),
            ("fark küçük", [(9, 1000), (2, 996)], None),
            ("son fark küçük", [(9, 1000), (2, 900), (0, 996)], None),
            ("tam sınır", [(9, 1000), (2, 995)], "-0.5"),
        )
        for label, points, expected in cases:
            with self.subTest(label=label):
                offer = SimpleNamespace(price=Decimal(points[-1][1]),
                                        points=[(now - timedelta(days=days), price) for days, price in points])
                self.assertEqual(dashboard.sustained_price_change(offer, now), Decimal(expected) if expected else None)

    def test_movers_rank_by_percentage_instead_of_lira(self):
        now = datetime.now().astimezone()

        def offer(before, after):
            return SimpleNamespace(price=Decimal(after),
                                   points=[(now - timedelta(days=10), before), (now - timedelta(days=2), after)])

        big_lira_fall = offer(10000, 9500)
        big_percent_fall = offer(1000, 900)
        big_lira_rise = offer(10000, 10500)
        big_percent_rise = offer(1000, 1100)
        self.assertEqual(dashboard.mover_columns([big_lira_fall, big_lira_rise, big_percent_rise, big_percent_fall]), [
            ("fall", [(big_percent_fall, Decimal("-10")), (big_lira_fall, Decimal("-5"))]),
            ("rise", [(big_percent_rise, Decimal("10")), (big_lira_rise, Decimal("5"))]),
        ])

    def test_unchanged_price_says_new_only_for_three_days(self):
        self.data.write_summary({"rows": self._mover_rows()})
        html = self.live()

        def tile(title):
            return html[html.rindex(f"aria-label='{title}'"):][:3000]

        self.assertIn(">sabit</span>", tile("C"))
        self.assertIn(">yeni</span>", tile("D"))

    def test_deal_heading_shows_only_with_deals_and_the_top_row_stays_one_block(self):
        self.data.write_summary({"rows": [price_row(price="14.000 TL")]})
        page = self.live()
        self.assertIn("<div class='ov-bar'>", page)
        self.assertNotIn(">Fırsatlar</h2>", page)
        self.assertNotIn("<p class='ov-empty'>Yok.</p><div class='ov-tabs'", page)
        self.data.write_summary({"rows": [price_row()]})
        self.assertIn(">Fırsatlar</h2><div class='ov-spot'>", self.live())

    def test_deal_glow_is_not_cut_at_the_page_column_edge(self):
        self.assertNotIn("main { overflow-x:clip; }", self.router_get("/app.css"))

    def test_tab_row_stays_pinned_at_the_top_while_scrolling(self):
        css = self.router_get("/app.css")
        self.assertIn(".ov-tabs { position:sticky; top:calc(env(safe-area-inset-top,0px) + 8px); z-index:10;", css)
        # body must not become a scroll box, or the row would never pin
        self.assertIn("overflow-x:hidden; overflow-x:clip; }", css)
        # pinned, the row turns light and the selected pill dark
        self.assertIn(".ov-tabs.is-pinned { background:#e8e6f5; }", css)
        self.assertIn(".ov-tabs.is-pinned::before { background:#161424; }", css)
        # only colors change when pinned; both shapes keep their size
        self.assertNotIn(".ov-tabs.is-pinned { padding", css)
        self.assertIn(".ov-tabs { transition:background-color .45s ease; }", css)
        # the selected pill has equal half-circle ends on phones too
        self.assertIn(".ov-tabs::before { border-radius:99px; }", css)

    def test_warehouse_deal_glow_uses_the_card_yellow(self):
        self.assertIn(".ov .ov-deal-depo::before, .ov .ov-deal-depo::after { --c:#ffd35c; --hi:#ffe9a8; }", self.router_get("/app.css"))

    def test_settings_share_the_home_screen_skin_and_the_signature_logo(self):
        page = self.router_get("/settings")
        self.assertIn("<body class='public ov settings-page'>", page)
        css = self.router_get("/app.css")
        self.assertIn("class='ov-logo-shine'", page)
        for text in (".ov-logo-shine", "@keyframes ov-shine", ".settings-page .settings-section",
                     "body.ov .button.primary"):
            self.assertIn(text, css)

    def test_every_page_wears_the_same_skin(self):
        router = server.Router(FakeRuntime())
        for path in ("/", "/settings", "/statistics", "/restarting"):
            page = self.authorized_request(router, path).payload.decode()
            self.assertIn("<body class='public ov", page, path)
        for text in (".ov .stat-tile", ".ov .summary-panel", ".ov .site-health", ".ov .health-ok"):
            self.assertIn(text, self.router_get("/app.css"))

    def test_prices_are_whole_lira(self):
        self.assertEqual(parse_decimal("1.500"), Decimal("1500"))
        self.assertEqual(settings._price_input_value("3000,0"), "3.000")
        self.assertEqual(dashboard.display_tl("1.500,75"), "1.500 TL")
        self.assertEqual(dashboard.display_tl("+125,90", signed=True), "+125 TL")
        self.write_whole_lira_row()

    def write_whole_lira_row(self):
        self.data.write_summary({"rows": [price_row(price="14.000,75 TL", price_checked_at=utc_now())]})
        self.assertIn("<div class='ov-price'>14.000<small>TL</small></div>", self.live())

    def test_price_age_reads_in_minutes_hours_or_days(self):
        checked_at = (datetime.now(timezone.utc) - timedelta(minutes=125)).isoformat()
        self.data.write_summary({"rows": [price_row(price="14.000 TL", price_checked_at=checked_at)]})
        self.assertIn("<span class='ov-ago'>2 sa önce</span>", self.live())

    def test_the_home_screen_keeps_its_state_across_in_place_refreshes(self):
        script = self.router_get("/overview.js")
        for text in ("pointermove", "ov-tip", "ov-cross", "tr-TR", "hermes-live", "data-tab", "data-filter", "data-open", "ov-first", "Escape", "overflow"):
            self.assertIn(text, script)
        self.assertIn("hermes-live", self.router_get("/live.js"))

    def test_fonts_ship_with_the_panel(self):
        router = server.Router(FakeRuntime())
        for name in assets.FONT_FILES:
            response = router.handle(server.split_request(f"/fonts/{name}", "GET", b"", False))
            self.assertEqual((response.status, response.content_type), (200, "font/woff2"))
            self.assertTrue(response.payload.startswith(b"wOF2"))
            self.assertIn(f"fonts/{name}", APP_CSS)

    def router_get(self, path):
        response = self.authorized_request(server.Router(FakeRuntime()), path)
        return response.payload.decode()

    def test_telegram_notifications_are_listed(self):
        (self.data.root / "status.json").write_text(json.dumps({"recent_notifications": [
            {"keyword": "airpods", "channel": "@firsatz", "created_at": "2026-10-03 12:00:00", "message": "AirPods indirim",
             "url": "https://t.me/firsatz/1"}]}), encoding="utf-8")
        html = dashboard.render_dashboard_page(".", {}).decode()
        self.assertIn("https://t.me/firsatz/1", html)  # shown even before the first price table exists
        self.assertIn("AirPods indirim", html)
        self.data.write_summary({"rows": [price_row(price="14.000 TL")]})
        dashboard.clear_dashboard_cache()
        html = dashboard.render_dashboard_page(".", {}).decode()
        self.assertIn("data-pane='tg'", html)
        self.assertIn("AirPods indirim", html)
        self.assertIn("Telegram <small>1</small>", html)


class StatisticsPageTests(DataFilesMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.store = History.at(self.data.files.database)
        self.now = datetime.now().astimezone()
        self.runtime = FakeRuntime()
        router = server.Router(self.runtime)
        self.request = lambda path, public_only=False: self.fresh_request(router, path, public_only)
        self.request_post = lambda path: self.authorized_request(router, path, method="POST")

    def fresh_request(self, router, path, public_only):
        statistics_page.clear_statistics_cache()  # the page is served from memory; each test needs its own data
        return self.authorized_request(router, path, public_only=public_only)

    def read(self, minutes_ago, site="amazon", outcome="ok", key="w1", priority="cycle", ms=2000, detail="", load=None):
        moment = self.now - timedelta(minutes=minutes_ago)
        with patch.object(history_module, "_at", lambda value=None: moment.astimezone(timezone.utc).isoformat(timespec="seconds")):
            self.store.record_read(site, outcome, ms, key, priority, detail, load)

    def page(self, period="24h"):
        return self.request(f"/statistics?p={period}").payload.decode()

    def test_empty_database_explains_itself(self):
        html = self.page()
        self.assertIn("Henüz ölçüm yok.", html)
        self.assertIn("Bu dönemde okuma yok.", html)
        self.assertIn("Bu dönemde engel veya hata yok.", html)

    def test_check_frequency_comes_from_gaps_between_reads_of_one_high_priority_watch(self):
        for minutes in (30, 26, 22):  # every 4 minutes
            self.read(minutes, key="iphone")
        for minutes in (30, 10):  # a medium card does not count
            self.read(minutes, key="kahve", priority="60m")
        self.read(29, key="")  # rows from 3.3 and older have no watch
        self.read(500, key="iphone")  # a 7-hour pause is not the rhythm
        html = self.page()
        tile = html.split("Kontrol sıklığı</span><strong>")[1].split("<")[0]
        self.assertEqual(tile, "4 dk")
        self.assertIn("class='check-bar'", html)

    def test_sites_show_health_bar_and_error_types(self):
        self.read(50)
        self.read(40, outcome="captcha")
        self.read(30, outcome="http_503")
        self.read(20, outcome="timeout")
        self.read(10, site="hepsiburada", outcome="unreadable", key="zeytin")
        self.read(5, site="hepsiburada", key="zeytin", ms=30000)
        self.store.record_request("amazon", "curl", "ürün", "bot_korumasi", 300)
        html = self.page()
        self.assertIn("<span>Başarı</span><strong>%33,3</strong>", html)
        self.assertIn("<strong>4</strong><small>0 kısmi · 2 engel · 2 hata</small>", html)
        amazon = html.split("<strong>Amazon</strong>")[1].split("</article>")[0]
        self.assertIn("4 okuma · %25,0 başarılı", amazon)
        self.assertIn("class='health-ok' style='flex-grow:1'", amazon)
        self.assertIn("class='health-blocked' style='flex-grow:2'", amazon)
        self.assertIn("1 ağ isteği · 1 captcha", amazon)
        errors = html.split("Engel ve hata türleri")[1].split("</table>")[0]
        for label in ("Captcha (bot koruması)", "503 · site meşgul", "Zaman aşımı", "Sayfa okunamadı"):
            self.assertIn(f"<td>{label}</td>", errors)
        self.assertLess(errors.index("Captcha"), errors.index("Zaman aşımı"))
        self.assertIn("<th>Tür</th><th>Amazon</th><th>Hepsiburada</th><th>En son</th>", errors)

    def test_failures_close_together_are_one_spell_with_reason_and_pi_load(self):
        url = "https://www.amazon.com.tr/dp/B0D95R2PXM/"
        timeout = f"{url} | Amazon gerçek tarayıcı sayfası okunamadı (TimeoutException)."
        for minutes, load in ((100, SystemLoad(80, 900)), (95, SystemLoad(160, 400)), (85, None)):
            self.read(minutes, outcome="timeout", detail=timeout, load=load)
        self.read(90)  # successful reads in between do not end the spell
        self.read(88, outcome="unreadable", detail="Fiyat bulunamadı")
        self.read(50, outcome="captcha")  # 35 minutes later: a new spell
        self.read(40, site="togg", outcome="connection")
        html = self.page()
        spells = html.split("Hata dönemleri")[1].split("</ul>")[0]
        rows = spells.split("<li>")[1:]
        self.assertEqual(len(rows), 3)
        self.assertIn("Togg</strong><span>1 okuma · Bağlantı hatası</span>", rows[0])
        self.assertIn("Amazon</strong><span>1 okuma · Captcha (bot koruması)</span>", rows[1])
        start, end = self.now - timedelta(minutes=100), self.now - timedelta(minutes=85)
        end_text = f"{end:%H:%M}" if end.date() == start.date() else f"{end:%d.%m %H:%M}"
        self.assertIn(f"<strong>{start:%d.%m %H:%M}–{end_text} · Amazon</strong>", rows[2])
        self.assertIn("<span>4 okuma · Zaman aşımı 3, Sayfa okunamadı 1</span>", rows[2])
        self.assertIn("<small>Amazon gerçek tarayıcı sayfası okunamadı (TimeoutException). · Pi: sistem yükü %160 · "
                      "boş bellek 400 MB</small>", rows[2])
        self.assertNotIn(url, spells)

    def test_reset_button_asks_first_and_restarts_hermes(self):
        html = self.page("7d")
        form = html.split("statistics-reset")[1].split("</form>")[0]
        self.assertIn("action='./reset-statistics'", form)
        self.assertIn("data-confirm='Tüm okuma, süre ve sorun kayıtları hemen silinecek ve Hermes yeniden başlayacak", form)
        self.assertIn("confirm.js", html)  # the confirm script is on the page
        response = self.request_post("/reset-statistics")
        self.assertEqual(response.status, 303)
        self.assertTrue(response.headers["Location"].startswith("./restarting?msg="))
        self.assertEqual(self.runtime.resets, ["statistics"])
        notice = self.request("/statistics?saved=ok&msg=Hata+kay%C4%B1tlar%C4%B1+silindi+%283+kay%C4%B1t%29.").payload.decode()
        self.assertIn("<p class='notice notice-ok'>Hata kayıtları silindi (3 kayıt).</p>", notice)

    def test_statistics_reset_alias_and_public_button_share_the_action(self):
        self.write_options({"public_dashboard_enabled": True, "public_dashboard_token": TOKEN})
        html = self.request(f"/public/{TOKEN}/statistics", public_only=True).payload.decode()
        self.assertIn(f"action='/public/{TOKEN}/reset-statistics'", html)
        self.assertIn("İstatistik geçmişini sil", html)
        for path in ("/reset-errors", f"/public/{TOKEN}/reset-statistics"):
            self.assertEqual(self.request_post(path).status, 303)
        self.assertEqual(self.runtime.resets, ["statistics", "statistics"])

    def test_period_switch_drives_the_whole_page(self):
        self.read(3 * 24 * 60, outcome="captcha")
        day = self.page("24h")
        week = self.page("7d")
        self.assertIn("Bu dönemde engel veya hata yok.", day)
        self.assertIn("Captcha (bot koruması)", week)
        self.assertIn("href='./statistics?p=7d' aria-current='page'", week)
        self.assertIn("data-live-url='./live/statistics?p=7d'", week)
        self.assertEqual(week.count("<rect class='check-bar'"), 0)
        self.assertIn("Günlük geçmiş", day)
        self.assertEqual(self.page("bozuk"), day)  # unknown periods fall back to 24 hours
        self.write_options({"public_dashboard_enabled": True, "public_dashboard_token": TOKEN})
        public = self.request(f"/public/{TOKEN}/statistics?p=7d", public_only=True).payload.decode()
        self.assertIn(f"href='/public/{TOKEN}/statistics?p=24h'", public)
        self.assertIn(f"data-live-url='/public/{TOKEN}/live/statistics?p=7d'", public)

    def test_last_cycle_tile_uses_resettable_measurements_and_preserves_price_summary(self):
        self.data.write_summary({"checked_at": (self.now - timedelta(minutes=3)).strftime("%Y-%m-%d %H:%M:%S"),
                                 "cycle_duration_seconds": 270})
        self.store.record_cycle(270, self.now-timedelta(minutes=3))
        self.assertIn("<small>süresi 4 dk 30 sn</small>", self.page())
        self.store.clear_statistics()
        self.assertNotIn("süresi 4 dk 30 sn", self.page())
        self.assertEqual(self.data.summary()["cycle_duration_seconds"], 270)


class SettingsTests(DataFilesMixin, unittest.TestCase):
    def test_seller_filter_and_priority_are_saved_and_rendered(self):
        watches = settings.build_watches({"watches_count": ["1"], "watches_0_name": ["iPhone"], "watches_0_target_price": ["100000"],
                                          "watches_0_url_1": ["https://www.amazon.com.tr/dp/B000000001"],
                                          "watches_0_priority": ["3h"], "watches_0_official_seller_only": ["1"]})
        self.assertEqual(watches[0]["priority"], "3h")
        self.assertTrue(watches[0]["official_seller_only"])
        html = settings.watch_form(watches[0], 0)
        for text in ("Amazon.com.tr satıcısı", ">1 dk</option>", ">5 dk</option>", ">15 dk</option>", ">30 dk</option>", ">60 dk</option>",
                     "selected>3 saat</option>", ">6 saat</option>", ">12 saat</option>", "<i class=\"priority-dot priority-3h\""):
            self.assertIn(text, html)
        for old in ("Yüksek", "Orta", "Düşük"):
            self.assertNotIn(old, html)
        # A new card starts at one minute; pre-3.12 choices still show six hours.
        self.assertIn("value='1m' title='1 dk arayla taranır' selected>", settings.new_watch_form(0, "settings/check"))
        self.assertIn("selected>6 saat</option>", settings.watch_form({"name": "Eski", "priority": "high"}, 0))

    def test_updating_a_card_keeps_its_variation_setting(self):
        options, _ = settings.apply_settings_operation(
            {"takip_edilenler": [{"name": "Tablet", "target_price": 20000, "url_1": "https://www.amazon.com.tr/dp/B000000001?th=1"}]},
            {"operation": ["update_watch"], "watch_index": ["0"], "update_watch_index": ["0"], "watches_0_name": ["Tablet"],
             "watches_0_target_price": ["20000"], "watches_0_url_1": ["https://www.amazon.com.tr/dp/B000000001?th=1"],
             "watches_0_include_variations": ["on"], "watches_0_active": ["on"]})
        self.assertTrue(prepare_watches(options["takip_edilenler"])[0].include_variations)
        self.assertTrue(options["takip_edilenler"][0]["check_now_token"])

    def test_page_renders_new_card_first_with_one_save_form_and_overlay(self):
        self.write_options({"takip_edilenler": [{"name": "Mevcut", "target_price": 100, "url_1": "https://www.amazon.com.tr/dp/B000000001"}]})
        page = settings.render_settings_page(".", {}).decode()
        self.assertLess(page.index("Yeni takip"), page.index("Takip edilenler"))
        self.assertLess(page.index("data-queue-watch"), page.index("data-queued-list"))
        self.assertLess(page.index("data-queue-watch"), page.index("data-clear-watch"))
        self.assertIn(">Temizle</button>", page)
        self.assertEqual(page.count("data-settings-save"), 1)
        for text in ("id='saving-overlay'", "Değişiklikleri uygula", "Ayarlar kaydediliyor", "id='watch-search'",
                     "data-watch-search='Mevcut'", "class='button danger'", "data-delete-watch", "value='100'",
                     "src='./settings.js?v=", "data-check-path='./settings/check'", "data-site-group",
                     "Amazon<span class='site-count'>1</span>"):
            self.assertIn(text, page)
        for text in ("name='delete_watch_index'", "name='update_watch_index'", "name='watch_index'"):
            self.assertNotIn(text, page)

    def test_timing_options_sit_at_the_bottom_and_are_saved_with_the_page(self):
        self.write_options({"interval_seconds": 5, "request_delay_min_seconds": 1, "request_delay_max_seconds": 4, "takip_edilenler": []})
        page = settings.render_settings_page(".", {}).decode()
        timing = page[page.index("timing-settings"):page.index("tool-actions")]
        for label, name, value in (("Çevrim aralığı", "interval_seconds", 5), ("Bekleme süresi min", "request_delay_min_seconds", 1),
                                   ("Bekleme süresi maks", "request_delay_max_seconds", 4)):
            self.assertIn(f"{label}<input type='number' inputmode='numeric' name='{name}'", timing)
            self.assertIn(f"value='{value}' required>", timing)
        self.assertGreater(page.index("timing-settings"), page.index("Telegram takip"))
        source = {"interval_seconds": 5, "request_delay_min_seconds": 1, "request_delay_max_seconds": 4, "takip_edilenler": []}
        form = {"operation": ["update_existing"], "interval_seconds": ["30"], "request_delay_min_seconds": ["2"],
                "request_delay_max_seconds": ["6"]}
        options, _ = settings.apply_settings_operation(source, form)
        self.assertEqual((options["interval_seconds"], options["request_delay_min_seconds"], options["request_delay_max_seconds"]),
                         (30, 2, 6))
        # A card saved on its own (or an older page) carries no timing fields and keeps the saved values.
        options, _ = settings.apply_settings_operation(source, {"operation": ["update_existing"]})
        self.assertEqual(options["interval_seconds"], 5)
        for bad, message in (({"interval_seconds": ["0"]}, "Çevrim aralığı 1 ile 86400"),
                             ({"request_delay_max_seconds": ["abc"]}, "Bekleme süresi maks tam sayı"),
                             ({"request_delay_min_seconds": ["9"], "request_delay_max_seconds": ["3"]}, "min, bekleme süresi maks")):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, message):
                settings.apply_settings_operation(source, {"operation": ["update_existing"], **bad})

    def test_saved_cards_are_grouped_by_site_and_show_only_their_site_options(self):
        self.write_options({"gruplar": ["Moda"], "takip_edilenler": [
            {"name": "Polo", "group": "Moda", "target_price": 900, "url_1": "https://www.zara.com/tr/tr/polo-p01234567.html"},
            {"name": "Kulaklık", "target_price": 1500, "url_1": "https://www.amazon.com.tr/dp/B000000001"},
            {"name": "Fırın", "target_price": 5000, "url_1": "https://www.hepsiburada.com/firin-p-HBC1"}]})
        page = settings.render_settings_page(".", {}).decode()
        self.assertNotIn("Grup", page)
        self.assertLess(page.index("Amazon<span"), page.index("Hepsiburada<span"))
        self.assertLess(page.index("Hepsiburada<span"), page.index("Zara<span"))
        zara = settings.watch_form({"name": "Polo", "url_1": "https://www.zara.com/tr/tr/polo-p01234567.html"}, 0)
        self.assertIn(">Beden<", zara)
        self.assertNotIn(">Varyant<", zara)
        for removed in ("Bildirim zamanı", "24 saat sustur", "Hariç tut", ">Ürün adı<"):
            self.assertNotIn(removed, zara)
        self.assertIn("data-active-switch", zara)
        amazon = settings.watch_form({"name": "Kulaklık", "variant_filter": "Renk=Siyah", "url_1": "https://www.amazon.com.tr/dp/B000000001"}, 1)
        for text in ("Amazon.com.tr satıcısı", "Hariç tut", "value='Renk=Siyah' data-variant-filter",
                     "data-url='https://www.amazon.com.tr/dp/B000000001'", "data-variant-dim='Renk'",
                     "<input type='checkbox' value='Siyah' checked>Siyah"):
            self.assertIn(text, amazon)  # editing shows the new card's ticked boxes, not a text field
        self.assertNotIn("Varyant seçimi", amazon)
        self.assertIn("data-size-text", zara)
        self.assertIn("data-size-boxes", zara)
        self.assertNotIn("sepete ekle", amazon)  # Depo deals always go to the cart
        self.assertNotIn("Hedef fiyat min", amazon)  # a product link has no minimum
        self.assertNotIn(">Beden<", amazon)
        hepsiburada = settings.watch_form({"name": "Fırın", "url_1": "https://www.hepsiburada.com/firin-p-HBC1"}, 2)
        self.assertIn("Hepsiburada satıcısı", hepsiburada)
        self.assertNotIn(">Ürün adı<", hepsiburada)  # a product page takes its name from the page
        search = settings.watch_form({"name": "fırın", "url_1": "https://www.hepsiburada.com/ara?q=firin"}, 3)
        self.assertIn(">Ürün adı<", search)
        self.assertIn("Hedef fiyat min", search)
        self.assertIn("data-edit-variants data-url=''", settings.watch_form(
            {"name": "fırın", "variant_filter": "Renk=Beyaz", "url_1": "https://www.hepsiburada.com/ara?q=firin"}, 3))
        togg = settings.watch_form({"name": "T10X V2 RWD Uzun Menzil", "url_1": "https://configurator.togg.com.tr/"}, 5)
        self.assertIn(">Model<input type='text' name='watches_5_name' value='T10X V2 RWD Uzun Menzil'", togg)
        self.assertEqual(togg.count("name='watches_5_name'"), 1)
        trendyol = settings.watch_form({"name": "Çanta", "url_1": "https://www.trendyol.com/stark"}, 4)
        self.assertNotIn("official_seller_only", trendyol)
        self.assertIn("watches_4_silent", trendyol)
        self.assertNotIn("watches_5_silent", togg)
        self.assertIn(">Beden<", trendyol)

    def test_newest_card_is_listed_first_and_a_dragged_order_is_saved(self):
        stored = {"takip_edilenler": [
            {"id": "a", "name": "A", "target_price": 100, "url_1": "https://www.amazon.com.tr/dp/B000000001"},
            {"id": "b", "name": "B", "target_price": 200, "url_1": "https://www.amazon.com.tr/dp/B000000002"},
            {"id": "c", "name": "C", "target_price": 300, "url_1": "https://www.amazon.com.tr/dp/B000000003"}]}
        self.assertEqual([index for index, _ in settings.sites_in_order(stored["takip_edilenler"])[0][1]], [2, 1, 0])
        page = {"operation": ["update_existing"], "watches_count": ["4"], "watch_order": ["a,c,b"]}
        for index, item in enumerate(stored["takip_edilenler"]):
            page.update({f"watches_{index}_id": [item["id"]], f"watches_{index}_name": [item["name"]],
                         f"watches_{index}_target_price": [str(item["target_price"])], f"watches_{index}_url_1": [item["url_1"]]})
        page.update(watches_3_name=["D"], watches_3_target_price=["400"], watches_3_url_1=["https://www.amazon.com.tr/dp/B000000004"])
        options, _ = settings.apply_settings_operation(stored, page)
        # Shown a, c, b (newest first) is stored b, c, a; the new card D is newest.
        self.assertEqual([item["name"] for item in options["takip_edilenler"]], ["B", "C", "A", "D"])

    def test_togg_cards_offer_night_mode_and_save_its_times(self):
        togg = settings.watch_form({"name": "T10X V2", "url_1": "https://configurator.togg.com.tr/", "night_mode": True,
                                    "night_start": "22:30", "night_end": "06:15"}, 0)
        for text in ("Gece modu", "name='watches_0_night_start' value='22:30'", "name='watches_0_night_end' value='06:15'",
                     "<option value='22' selected>22</option>", "<option value='15' selected>15</option>"):
            self.assertIn(text, togg)
        self.assertNotIn("data-night-times hidden", togg)
        self.assertNotIn("Gece modu", settings.watch_form({"name": "x", "url_1": "https://www.zara.com/tr/tr/x-p01234567.html"}, 1))
        watches = settings.build_watches({"watches_count": ["1"], "watches_0_name": ["T10X V2"], "watches_0_target_price": ["3000000"],
                                          "watches_0_url_1": ["https://configurator.togg.com.tr/"], "watches_0_active": ["1"],
                                          "watches_0_night_mode": ["1"], "watches_0_night_start": ["22:30"], "watches_0_night_end": ["06:15"]})
        self.assertEqual((watches[0]["night_mode"], watches[0]["night_start"], watches[0]["night_end"]), (True, "22:30", "06:15"))
        off = settings.build_watches({"watches_count": ["1"], "watches_0_name": ["T10X V2"], "watches_0_target_price": ["3000000"],
                                      "watches_0_url_1": ["https://configurator.togg.com.tr/"], "watches_0_night_start": ["22:30"]})
        self.assertNotIn("night_mode", off[0])

    def test_choosing_variant_values_reads_the_variant_family(self):
        watches = settings.build_watches({"watches_count": ["1"], "watches_0_name": ["Kulaklık"], "watches_0_target_price": ["1000"],
                                          "watches_0_url_1": ["https://www.amazon.com.tr/dp/B000000001"],
                                          "watches_0_variant_filter": ["Renk=Siyah, Gümüş; Boyut="], "watches_0_active": ["1"]})
        self.assertEqual(watches[0]["variant_filter"], "Renk=Siyah, Gümüş")
        self.assertTrue(watches[0]["include_variations"])
        self.assertEqual(prepare_watches(watches)[0].variant_filter, {"Renk": ["Siyah", "Gümüş"]})

    def test_a_long_link_check_runs_in_the_background_until_asked_for(self):
        release = threading.Event()

        def slow(url, ctx):
            release.wait(5)
            return ProductPreview("zara", "Polo", [VariantPreview("M", Decimal("10"), True, {"Beden": "M"})], {"Beden": ["M"]})
        job = settings.start_link_check("https://www.zara.com/tr/tr/polo-p01234567.html",
                                        {"zara": SimpleNamespace(card_options=("size",), inspect=slow)})
        self.assertTrue(settings.link_check_result(job)["pending"])
        release.set()
        for _ in range(50):
            result = settings.link_check_result(job)
            if not result.get("pending"):
                break
            time.sleep(0.05)
        self.assertEqual((result["ok"], result["title"]), (True, "Polo"))
        self.assertEqual(settings.link_check_result(job)["ok"], False)  # a result is handed out once

    def test_link_check_reports_the_site_its_options_and_the_live_variants(self):
        preview = ProductPreview("zara", "Polo / Siyah", [VariantPreview("M", Decimal("899.90"), True, {"Beden": "M"}),
                                                          VariantPreview("L", Decimal("899.90"), False, {"Beden": "L"})],
                                 {"Beden": ["M", "L"]})
        provider = SimpleNamespace(card_options=("size",), inspect=lambda url, ctx: preview)
        result = settings.check_link("https://www.zara.com/tr/tr/polo-p01234567.html", {"zara": provider})
        self.assertEqual((result["ok"], result["options"], result["dimensions"]), (True, ["size", "notify_on_stock", "smart_drop", "silent"], {"Beden": ["M", "L"]}))
        self.assertEqual(result["variants"][1], {"label": "L", "price": "899 TL", "in_stock": False, "attributes": {"Beden": "L"}})
        self.assertEqual(settings.check_link("https://example.com/urun", {}), {"ok": False, "error": "Bu site desteklenmiyor."})

        def broken(url, ctx):
            raise HermesError("HTTP 503")
        result = settings.check_link("https://www.zara.com/tr/tr/polo-p01234567.html",
                                     {"zara": SimpleNamespace(card_options=("size",), inspect=broken)})
        self.assertEqual((result["ok"], result["error"]), (False, "Sayfa okunamadı: HTTP 503"))

    def test_search_card_without_a_name_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "arama sayfası"):
            settings.build_watches({"watches_count": ["1"], "watches_0_target_price": ["2000"],
                                    "watches_0_url_1": ["https://www.amazon.com.tr/s?k=juo+q3"]})

    def test_empty_new_card_is_ignored_and_missing_fields_are_named(self):
        self.assertEqual(settings.build_watches({"watches_count": ["1"], "watches_0_active": ["1"]}), [])
        with self.assertRaisesRegex(ValueError, r"Takip 1 \(Eksik ürün\): en az bir link"):
            settings.build_watches({"watches_count": ["1"], "watches_0_name": ["Eksik ürün"], "watches_0_target_price": ["1000"]})

    def test_delete_update_and_batch_operations(self):
        two = {"takip_edilenler": [{"name": "Silinecek", "target_price": 100, "url_1": "https://www.amazon.com.tr/dp/B000000001"},
                                   {"name": "Kalacak", "target_price": 200, "url_1": "https://www.amazon.com.tr/dp/B000000002"}]}
        for form in ({"operation": ["update_existing"], "delete_watch_index": ["0"]}, {"operation": ["delete_watch"], "watch_index": ["0"]}):
            options, message = settings.apply_settings_operation(two, form)
            self.assertEqual(message, "Silinecek takip kaydı silindi.")
            self.assertEqual([item["name"] for item in options["takip_edilenler"]], ["Kalacak"])
        options, message = settings.apply_settings_operation(dict(two, telegram_enabled=False, channels=["@firsatz"]), {
            "operation": ["update_existing"], "watches_count": ["3"],
            "watches_0_delete": ["1"], "watches_0_name": ["Silinecek"], "watches_0_target_price": ["100"],
            "watches_0_url_1": ["https://www.amazon.com.tr/dp/B000000001"],
            "watches_1_name": ["Kalacak"], "watches_1_target_price": ["250"],
            "watches_1_url_1": ["https://www.amazon.com.tr/dp/B000000002"], "watches_1_active": ["1"],
            "watches_2_name": ["Yeni kayıt"], "watches_2_target_price": ["1.500"],
            "watches_2_url_1": ["https://www.hepsiburada.com/ara?q=yeni"], "watches_2_active": ["1"],
            "telegram_enabled": ["1"], "channels": ["@firsatz"]})
        self.assertEqual(message, "Ayarlar kaydedildi.")
        self.assertEqual([item["name"] for item in options["takip_edilenler"]], ["Kalacak", "Yeni kayıt"])
        self.assertEqual(options["takip_edilenler"][0]["target_price"], 250)
        self.assertEqual(options["takip_edilenler"][1]["target_price"], 1500)
        self.assertTrue(options["telegram_enabled"])
        self.assertFalse(options["telegram_saved_messages_enabled"])  # the unchecked box was absent

    def test_single_card_update_changes_only_that_card(self):
        source = {"takip_edilenler": [
            {"name": "İlk", "target_price": 100, "url_1": "https://www.amazon.com.tr/dp/B000000001"},
            {"name": "İkinci", "target_price": 200, "url_1": "https://www.zara.com/tr/tr/ornek-p03166301.html"}]}
        for index_field in ("update_watch_index", "watch_index"):
            options, message = settings.apply_settings_operation(source, {
                "operation": ["update_watch"], index_field: ["1"], "watches_1_name": ["İkinci"],
                "watches_1_target_price": ["1.500"], "watches_1_url_1": ["https://www.zara.com/tr/tr/ornek-p03166301.html"],
                "watches_1_active": ["1"]})
            self.assertIn("güncellendi", message)
            self.assertEqual({k:v for k,v in options["takip_edilenler"][0].items() if k != "id"}, source["takip_edilenler"][0])
            self.assertTrue(options["takip_edilenler"][0]["id"])
            self.assertEqual(options["takip_edilenler"][1]["target_price"], 1500)

    def test_a_stale_page_cannot_delete_or_edit_another_watch(self):
        # The list changed after the page was opened: position 0 now holds a different watch.
        stored = {"takip_edilenler": [
            {"id": "yeni", "name": "Sonradan eklenen", "target_price": 50, "url_1": "https://www.amazon.com.tr/dp/B000000003"},
            {"id": "a", "name": "A", "target_price": 100, "url_1": "https://www.amazon.com.tr/dp/B000000001"}]}
        stale = "Ayar sayfası eskimiş"
        with self.assertRaisesRegex(ValueError, stale):
            settings.apply_settings_operation(stored, {"operation": ["delete_watch"], "watch_index": ["0"], "watches_0_id": ["a"]})
        with self.assertRaisesRegex(ValueError, stale):
            settings.apply_settings_operation(stored, {
                "operation": ["update_watch"], "update_watch_index": ["0"], "watches_0_id": ["a"], "watches_0_name": ["A"],
                "watches_0_target_price": ["10"], "watches_0_url_1": ["https://www.amazon.com.tr/dp/B000000001"]})
        # The same id at the right position still works.
        options, _ = settings.apply_settings_operation(stored, {"operation": ["delete_watch"], "watch_index": ["1"], "watches_1_id": ["a"]})
        self.assertEqual([item["id"] for item in options["takip_edilenler"]], ["yeni"])

    def test_a_whole_page_save_from_an_outdated_list_is_refused(self):
        stored = {"takip_edilenler": [
            {"id": "a", "name": "A", "target_price": 100, "url_1": "https://www.amazon.com.tr/dp/B000000001"},
            {"id": "b", "name": "B", "target_price": 200, "url_1": "https://www.amazon.com.tr/dp/B000000002"}]}
        page = {"operation": ["update_existing"], "watches_count": ["1"], "watches_0_id": ["a"], "watches_0_name": ["A"],
                "watches_0_target_price": ["100"], "watches_0_url_1": ["https://www.amazon.com.tr/dp/B000000001"]}
        with self.assertRaisesRegex(ValueError, "Ayar sayfası eskimiş"):  # B was added elsewhere; saving would drop it
            settings.apply_settings_operation(stored, page)
        page.update(watches_count=["2"], watches_1_id=["b"], watches_1_name=["B"], watches_1_target_price=["200"],
                    watches_1_url_1=["https://www.amazon.com.tr/dp/B000000002"], watches_1_delete=["1"])
        options, _ = settings.apply_settings_operation(stored, page)
        self.assertEqual([item["id"] for item in options["takip_edilenler"]], ["a"])
        swapped = dict(page, watches_0_id=["b"], watches_1_id=["a"])
        with self.assertRaisesRegex(ValueError, "Ayar sayfası eskimiş"):
            settings.apply_settings_operation(stored, swapped)

    def test_card_count_is_bounded(self):
        for bad in ("501", "-1", "x"):
            with self.subTest(count=bad), self.assertRaisesRegex(ValueError, "Takip sayısı geçersiz"):
                settings.apply_settings_operation({"takip_edilenler": []}, {"operation": ["update_existing"], "watches_count": [bad]})

    def test_new_card_additions_and_a_cached_mislabeled_form(self):
        options, message = settings.apply_settings_operation(
            {"takip_edilenler": [{"name": "Trendyol çanta", "target_price": 4500, "url_1": "https://www.trendyol.com/stark"}]},
            {"operation": ["update_watch"], "watches_count": ["1"], "watches_0_name": ["Belkin şarj"],
             "watches_0_target_price": ["4000"], "watches_0_url_1": ["https://www.amazon.com.tr/dp/B000000001"]})
        self.assertIn("eklendi", message)
        self.assertEqual([item["name"] for item in options["takip_edilenler"]], ["Trendyol çanta", "Belkin şarj"])
        self.assertTrue(options["takip_edilenler"][1]["check_now_token"])

    def test_saving_preserves_every_other_option(self):
        source = {"interval_seconds": 10, "pushover_user_key": "user", "pushover_api_token": "token", "telegram_enabled": True,
                  "api_id": "123", "channels": ["@example"], "keywords": ["fırsat"], "gruplar": ["Moda"], "daily_summary_enabled": True,
                  "public_dashboard_token": TOKEN,
                  "takip_edilenler": [{"name": "Silinecek", "target_price": 100, "url_1": "https://www.amazon.com.tr/dp/B000000001"}]}
        options, _ = settings.apply_settings_operation(source, {"operation": ["update_existing"], "delete_watch_index": ["0"]})
        self.assertEqual((options["channels"], options["keywords"], options["public_dashboard_token"]), (["@example"], ["fırsat"], TOKEN))
        self.assertTrue(options["telegram_enabled"])
        self.assertEqual(options["takip_edilenler"], [])
        self.assertEqual(options["request_delay_max_seconds"], 8)  # schema default supplied
        self.assertNotIn("gruplar", options)  # removed with the site grouping
        self.assertNotIn("daily_summary_enabled", options)

    def test_cards_without_a_name_use_learned_titles(self):
        html = settings.watch_form({"url_1": "https://www.zara.com/tr/tr/dokulu-p03166301.html?v1=567"}, 8,
                                   known_titles={"https://www.zara.com/tr/tr/dokulu-p03166301.html": "Dokulu Polo"})
        self.assertIn(">Dokulu Polo</span>", html)
        self.data.write_summary({"stock_rows": [{"product_url": "https://www2.hm.com/tr_tr/productpage.1286182003.html?color=009",
                                                 "product_title": "Keten Gömlek / Kahverengi / XL"}]})
        html = settings.watch_form({"url_1": "https://www2.hm.com/tr_tr/productpage.1286182003.html"}, 3,
                                   known_titles=settings.stored_watch_titles())
        self.assertIn("Keten Gömlek", html)

    def test_shared_scripts_handle_search_filters_and_restart(self):
        self.assertIn("watchSearch?.addEventListener('input', refreshWatchList)", assets.SETTINGS_SCRIPT)
        for text in ("data-site-group", "data-delete-watch", "data-check-link", "data-variant-filter", "data-queue-watch"):
            self.assertIn(text, assets.SETTINGS_SCRIPT)
        self.assertIn("waitForHermes", assets.RESTART_SCRIPT)


if __name__ == "__main__":
    unittest.main()


class DashboardCacheTests(unittest.TestCase):
    def setUp(self):
        dashboard.clear_dashboard_cache()
        self.addCleanup(dashboard.clear_dashboard_cache)

    def test_a_copy_is_reused_only_for_a_few_seconds(self):
        calls = []
        with patch.object(dashboard, "_build_dashboard_live_html", lambda base: calls.append(base) or f"v{len(calls)}"):
            self.assertEqual(dashboard.dashboard_live_html("."), "v1")
            self.assertEqual(dashboard.dashboard_live_html("."), "v1")
            stamp, html = dashboard._live_cache["."]
            dashboard._live_cache["."] = (stamp - dashboard._LIVE_FRESH_SECONDS - 1, html)
            self.assertEqual(dashboard.dashboard_live_html("."), "v2")  # never an older copy
            dashboard.clear_dashboard_cache()
            self.assertEqual(dashboard.dashboard_live_html("."), "v3")


class Paket1And2RegressionTests(DataFilesMixin, unittest.TestCase):
    def test_night_mode_time_escaping_and_validation(self):
        rendered = settings._time_field("watches_0_", "night_start", "Başlangıç", "23:00'><script>alert(1)</script>")
        self.assertNotIn("<script>", rendered)
        self.assertIn("value='00:00'", rendered)
        bad_form = {
            "watches_0_target_price": ["1000"],
            "watches_0_url_1": ["https://www.amazon.com.tr/dp/B000000001"],
            "watches_0_night_mode": ["1"],
            "watches_0_night_start": ["99:99"],
            "watches_0_night_end": ["07:00"],
        }
        with self.assertRaisesRegex(ValueError, "gece modu saatleri geçersiz"):
            settings.build_watch(bad_form, 0)

    def test_config_schema_includes_test_mode_and_password_fields(self):
        from pathlib import Path
        cfg = (Path(__file__).resolve().parents[1] / "ha-addon" / "config.yaml").read_text(encoding="utf-8")
        self.assertIn('test_mode: "bool?"', cfg)
        for key in ("pushover_user_key", "pushover_api_token", "public_dashboard_token", "api_hash", "verification_code"):
            self.assertRegex(cfg, rf"{key}:\s*\"password\??\"")

    def test_detect_site_from_url_rejects_spoofed_and_non_http_urls(self):
        from hermes.utils import detect_site_from_url, safe_http_url
        for bad in (
            "javascript://amazon.com.tr/alert(1)",
            "http://network.local:8123/api",
            "https://amazon.evil.com/dp/B000000001",
            "ftp://www.zara.com/tr/p",
        ):
            with self.subTest(url=bad):
                with self.assertRaises(HermesError):
                    detect_site_from_url(bad)
        self.assertEqual(detect_site_from_url("https://www.trendyol.com/p-123"), "trendyol")
        self.assertEqual(safe_http_url("javascript:alert(1)"), "")
        self.assertEqual(safe_http_url("https://www.zara.com/tr/p"), "https://www.zara.com/tr/p")

    def test_telegram_api_hash_and_verification_code_masked_and_preserved(self):
        self.write_options({"api_id": "123", "api_hash": "secret_hash_val", "verification_code": "98765"})
        html = settings.render_settings_page(".", {}).decode("utf-8")
        self.assertNotIn("secret_hash_val", html)
        self.assertNotIn("98765", html)
        self.assertIn("type='password' name='api_hash'", html)
        self.assertIn("type='password' name='verification_code'", html)
        updated, _msg = settings.apply_settings_operation(
            {"api_id": "123", "api_hash": "secret_hash_val", "verification_code": "98765"},
            {"operation": ["update_existing"], "watches_count": ["0"], "api_id": ["123"], "api_hash": [""], "verification_code": [""]},
        )
        self.assertEqual(updated["api_hash"], "secret_hash_val")
        self.assertEqual(updated["verification_code"], "98765")

    def test_empty_togg_new_watch_card_and_saved_banner_and_css_vars(self):
        self.assertIsNone(settings.build_watch({"watches_0_priority": ["10s"]}, 0))
        page = dashboard.render_dashboard_page(".", {"saved": ["ok"], "msg": ["Hermes hazır."]}).decode("utf-8")
        self.assertIn("Hermes hazır.", page)
        self.assertIn("notice-ok", page)
        self.assertIn("--lime:#b6ff3b", APP_CSS)
        self.assertIn("--cyan:#27e1ff", APP_CSS)
        self.assertIn("safe-area-inset-bottom", APP_CSS)
        self.assertIn("animation-iteration-count:1", APP_CSS)

    def test_trailing_slash_depth_and_ranged_chart_single_point_window(self):
        from hermes.web.pricechart import ranged_chart
        req = server.split_request("/settings/", "GET", b"", False)
        self.assertIsNotNone(req)
        self.assertEqual(req.base, "..")
        now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        points = [(now - timedelta(days=40), 1000.0)]
        chart_html = ranged_chart(points, 900.0, now)
        self.assertIn("data-range='1'", chart_html)
        self.assertIn("data-range-pane='1'", chart_html)

    def test_price_equal_target_wording_and_history_visible_when_empty(self):
        row = price_row(price="13.000 TL", target="13.000 TL", difference="0 TL")
        out = dashboard.render_summary({"rows": [row], "stock_rows": []}, {}, {}, [], (0, "<p>Yok</p>"))
        self.assertIn("hedef fiyatta", out)
        self.assertNotIn("−%0,0", out)
        hist_only = dashboard.render_summary({"rows": [], "stock_rows": []}, {}, {}, [], (2, "<ul><li>ok</li></ul>"))
        self.assertIn("Fırsat Geçmişi", hist_only)

    def test_notify_on_stock_and_smart_drop_settings_and_validation(self):
        zara_card = {"id": "z1", "name": "Ceket", "target_price": 1500, "url_1": "https://www.zara.com/tr/tr/ceket-p1.html",
                     "notify_on_stock": True, "smart_drop_percent": 15, "smart_low_90d": True, "active": True}
        togg_card = {"id": "t1", "name": "T10X V2", "target_price": 2000000, "url_1": "https://configurator.togg.com.tr/", "active": True}
        zara_html = settings.watch_form(zara_card, 0)
        togg_html = settings.watch_form(togg_card, 1)
        self.assertIn("name='watches_0_notify_on_stock' value='1' checked", zara_html)
        self.assertIn("name='watches_0_smart_drop_percent'", zara_html)
        self.assertIn("name='watches_0_smart_low_90d' value='1' checked", zara_html)
        self.assertNotIn("notify_on_stock", togg_html)
        self.assertNotIn("smart_drop_percent", togg_html)
        self.assertNotIn("smart_low_90d", togg_html)

        built = settings.build_watches({
            "watches_count": ["1"],
            "watches_0_name": ["Ceket"],
            "watches_0_target_price": ["1500"],
            "watches_0_url_1": ["https://www.zara.com/tr/tr/ceket-p1.html"],
            "watches_0_active": ["1"],
            "watches_0_notify_on_stock": ["1"],
            "watches_0_smart_drop_percent": ["20"],
            "watches_0_smart_low_90d": ["1"],
        })
        self.assertEqual((built[0]["notify_on_stock"], built[0]["smart_drop_percent"], built[0]["smart_low_90d"]), (True, 20, True))
        for bad_pct in ("0", "95", "abc"):
            with self.assertRaisesRegex(ValueError, "1 ile 90"):
                settings.build_watches({
                    "watches_count": ["1"], "watches_0_target_price": ["1500"],
                    "watches_0_url_1": ["https://www.zara.com/tr/tr/ceket-p1.html"],
                    "watches_0_smart_drop_percent": [bad_pct],
                })

    def test_check_card_now_endpoint_and_card_export_import_security(self):
        import urllib.parse

        self.write_options({
            "pushover_user_key": "secret_user",
            "pushover_api_token": "secret_push_tok",
            "api_hash": "secret_api_hash",
            "telegram_bot_token": "123456:SECRET_BOT_TOKEN_XYZ",
            "public_dashboard_token": "secret_public_token_1234567890",
            "takip_edilenler": [
                {"id": "c1", "name": "Ceket", "target_price": 1500, "url_1": "https://www.zara.com/tr/tr/ceket-p1.html", "active": True},
            ],
        })
        runtime = FakeRuntime()
        runtime.check_card_now = lambda card_id: (card_id == "c1", "Sıraya alındı" if card_id == "c1" else "Bulunamadı")
        router = server.Router(runtime)

        # Unauthenticated requests must be rejected.
        self.assertEqual(router.handle(server.split_request("/settings/export-cards", "GET", b"", False)).status, 401)
        self.assertEqual(router.handle(server.split_request("/settings/check-card", "POST", b"card_id=c1", False)).status, 401)

        # Authenticated check-card AJAX.
        ok_resp = self.authorized_request(router, "/settings/check-card", method="POST", body=b"card_id=c1&ajax=1")
        self.assertEqual(ok_resp.status, 200)
        self.assertTrue(json.loads(ok_resp.payload.decode("utf-8"))["ok"])
        bad_resp = self.authorized_request(router, "/settings/check-card", method="POST", body=b"card_id=missing&ajax=1")
        self.assertEqual(bad_resp.status, 400)

        # Export must contain only cards and zero secrets.
        export_resp = self.authorized_request(router, "/settings/export-cards", method="GET")
        self.assertEqual(export_resp.status, 200)
        exported_text = export_resp.payload.decode("utf-8")
        for secret in ("secret_user", "secret_push_tok", "secret_api_hash", "SECRET_BOT_TOKEN_XYZ", "secret_public_token_1234567890"):
            self.assertNotIn(secret, exported_text)
        exported_json = json.loads(exported_text)
        self.assertEqual(exported_json["card_count"], 1)

        # Import merge adds only new cards and preserves existing + secrets.
        import_payload = json.dumps({
            "takip_edilenler": [
                {"id": "c1", "name": "Ceket", "target_price": 1500, "url_1": "https://www.zara.com/tr/tr/ceket-p1.html"},
                {"name": "Bot", "target_price": 2500, "url_1": "https://www.trendyol.com/bot-p-999"},
            ]
        })
        body = urllib.parse.urlencode({"cards_json": import_payload, "mode": "merge"}).encode("utf-8")
        with patch("hermes.web.settings.save_options_and_restart") as save_mock:
            resp = self.authorized_request(router, "/settings/import-cards", method="POST", body=body)
        self.assertEqual(resp.status, 303)
        self.assertIn("restarting", resp.headers["Location"])
        saved_opts = save_mock.call_args.args[0]
        self.assertEqual(len(saved_opts["takip_edilenler"]), 2)
        self.assertEqual(saved_opts["pushover_api_token"], "secret_push_tok")

        # Invalid URL in import is rejected cleanly.
        bad_body = urllib.parse.urlencode({"cards_json": json.dumps([{"target_price": 100, "url_1": "https://evil.invalid/x"}]), "mode": "replace"}).encode("utf-8")
        bad_import = self.authorized_request(router, "/settings/import-cards", method="POST", body=bad_body)
        self.assertEqual(bad_import.status, 303)
        self.assertIn("saved=fail", bad_import.headers["Location"])

    def test_paket_1_to_4_dashboard_and_settings_ui(self):
        from hermes.web.pricechart import _thousands, detail_chart

        self.assertEqual(_thousands(649.0), "649 TL")
        self.assertEqual(_thousands(2450.0), "2,5K")
        now = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
        pts = [(now - timedelta(days=2), 1000.0), (now - timedelta(days=1), 800.0)]
        other = [(now - timedelta(days=2), 1100.0), (now - timedelta(days=1), 950.0)]
        svg = detail_chart(pts, 750.0, other=other, names=("Hepsiburada", "MediaMarkt"), until=now,
                           avg_90d=920.0, all_time_low=(now - timedelta(days=1), 800.0),
                           smart_threshold=780.0, partner_color="#df0000")
        self.assertIn("#ffd07a", svg)
        self.assertIn("#86dfb7", svg)
        self.assertIn("#7be0ff", svg)
        self.assertIn("#df0000", svg)

        # Mover diversity: 3 variants sharing tracking_id yield at most 1 mover in that direction.
        mover_points = [(now - timedelta(days=i), 90000.0 if i > 3 else 80000.0) for i in range(10, 0, -1)]
        dyson_points = [(now - timedelta(days=i), 25000.0 if i > 3 else 21000.0) for i in range(10, 0, -1)]
        o1 = dashboard.Offer(row=price_row(product_title="iPhone Turuncu", price="80.000 TL", target="90.000 TL", tracking_id="card-ip"),
                             seller="Amazon", title="iPhone Turuncu", stock="", site="site-amazon", price=Decimal("80000"),
                             target=Decimal("90000"), low=Decimal("80000"), high=Decimal("90000"), hit=True, warehouse=False,
                             checked_at=now.isoformat(), points=mover_points)
        o2 = dashboard.Offer(row=price_row(product_title="iPhone Siyah", price="81.000 TL", target="90.000 TL", tracking_id="card-ip"),
                             seller="Amazon", title="iPhone Siyah", stock="", site="site-amazon", price=Decimal("81000"),
                             target=Decimal("90000"), low=Decimal("81000"), high=Decimal("90000"), hit=True, warehouse=False,
                             checked_at=now.isoformat(), points=mover_points)
        o3 = dashboard.Offer(row=price_row(product_title="Dyson", price="21.000 TL", target="25.000 TL", seller="Hepsiburada", tracking_id="card-dy"),
                             seller="Hepsiburada", title="Dyson", stock="", site="site-hepsiburada", price=Decimal("21000"),
                             target=Decimal("25000"), low=Decimal("21000"), high=Decimal("25000"), hit=True, warehouse=False,
                             checked_at=now.isoformat(), points=dyson_points)
        falls = dict(dashboard.mover_columns([o1, o2, o3]))["fall"]
        self.assertEqual([item.row["tracking_id"] for item, _ in falls], ["card-dy", "card-ip"])

        # Dashboard tabs, PIN-gated detail actions, stock last price + bell, Telegram 15 items + status.
        rows = [
            price_row(product_title="Dyson", seller="Hepsiburada", price="21.000 TL", target="25.000 TL", tracking_id="card-dy"),
            price_row(product_title="iPhone 18", seller="Amazon", price="85.000 TL", target="80.000 TL", tracking_id="card-ip"),
        ]
        stock_rows = [{"seller": "Network", "product_title": "Ceket 50", "product_url": "https://www.network.com.tr/p/1",
                       "target": "4.000 TL", "reason": "Stokta yok", "checked_at": now.isoformat()}]
        state = {"k1": {"url": "https://www.network.com.tr/p/1", "last_price": "5499"}}
        opts = {"telegram_enabled": True, "channels": ["@a"], "keywords": ["k1", "k2"],
                "takip_edilenler": [{"id": "c-net", "url_1": "https://www.network.com.tr/p/1", "notify_on_stock": True}]}
        tg_status = {"recent_notifications": [{"keyword": f"kw{i}", "channel": "@a", "created_at": "10:00", "message": "m"} for i in range(15)]}
        locked_html = dashboard.render_summary({"rows": rows, "stock_rows": stock_rows}, state, tg_status, [],
                                               options=opts, pin_unlocked=False)
        unlocked_html = dashboard.render_summary({"rows": rows, "stock_rows": stock_rows}, state, tg_status, [],
                                                 options=opts, pin_unlocked=True, csrf="tok")
        self.assertIn("data-watch-search", locked_html)
        self.assertIn("data-watch-sort", locked_html)
        self.assertIn("5.499 TL", locked_html)
        self.assertIn("Stok alarmı", locked_html)
        self.assertIn("kw14", locked_html)
        self.assertNotIn("data-detail-check-now", locked_html)
        self.assertIn("data-detail-check-now='card-dy'", unlocked_html)

        # Settings UI: price pill, status filter, collapsible timing/backup, archive + quiet hours persistence.
        self.write_options({
            "pushover_user_key": "u", "pushover_api_token": "t",
            "takip_edilenler": [{"id": "c1", "name": "Dyson", "target_price": 22000,
                                 "url_1": "https://www.hepsiburada.com/dyson-p-1", "active": True}],
        })
        (self.data.files.summary).write_text(json.dumps({"rows": rows}), encoding="utf-8")
        page_html = settings.render_settings_page(".", {}).decode("utf-8")
        self.assertIn("watch-price-pill", page_html)
        self.assertIn("data-status-filter", page_html)
        self.assertIn("<details><summary>Zamanlama ve gece sessizliği</summary>", page_html)
        self.assertIn("<details><summary>Kart yedekleme ve geri yükleme</summary>", page_html)

        built = settings.build_watches({
            "watches_count": ["1"],
            "watches_0_name": ["Dyson"],
            "watches_0_target_price": ["22000"],
            "watches_0_url_1": ["https://www.hepsiburada.com/dyson-p-1"],
            "watches_0_active": ["1"],
            "watches_0_near_target_percent": ["3"],
            "watches_0_archived": ["1"],
            "watches_0_purchased_price": ["21499"],
            "watches_0_return_guard_14d": ["1"],
        })
        self.assertEqual((built[0]["near_target_percent"], built[0]["archived"], built[0]["purchased_price"]), (3, True, 21499))
        self.assertTrue(built[0]["return_guard_until"])
        timing_opts = {"interval_seconds": 60, "request_delay_min_seconds": 3, "request_delay_max_seconds": 8}
        settings._update_timing_options(timing_opts, {"interval_seconds": ["60"], "quiet_hours_enabled": ["1"],
                                                      "quiet_hours_start": ["00:00"], "quiet_hours_end": ["08:00"]})
        self.assertTrue(timing_opts["quiet_hours_enabled"])
        self.assertEqual((timing_opts["quiet_hours_start"], timing_opts["quiet_hours_end"]), ("00:00", "08:00"))

    def test_watch_sort_buttons_and_live_version_reload(self):
        from hermes.constants import APP_VERSION
        from hermes.web import assets

        now = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
        fallen_pts = [(now - timedelta(days=2), 1000.0), (now - timedelta(days=1), 800.0)]
        flat_pts = [(now - timedelta(days=2), 1000.0), (now - timedelta(days=1), 1000.0)]
        risen_pts = [(now - timedelta(days=2), 1000.0), (now - timedelta(days=1), 1200.0)]

        o_fall = dashboard.Offer(
            row=price_row(product_title="Düşen", price="800 TL", target="700 TL", tracking_id="c-fall"),
            seller="Amazon", title="Düşen", stock="", site="site-amazon",
            price=Decimal("800"), target=Decimal("700"), low=Decimal("800"), high=Decimal("1000"),
            hit=False, warehouse=False, checked_at=now.isoformat(), points=fallen_pts,
        )
        o_flat = dashboard.Offer(
            row=price_row(product_title="Sabit", price="1.000 TL", target="700 TL", tracking_id="c-flat"),
            seller="Amazon", title="Sabit", stock="", site="site-amazon",
            price=Decimal("1000"), target=Decimal("700"), low=Decimal("1000"), high=Decimal("1000"),
            hit=False, warehouse=False, checked_at=now.isoformat(), points=flat_pts,
        )
        o_rise = dashboard.Offer(
            row=price_row(product_title="Artan", price="1.200 TL", target="700 TL", tracking_id="c-rise"),
            seller="Amazon", title="Artan", stock="", site="site-amazon",
            price=Decimal("1200"), target=Decimal("700"), low=Decimal("1000"), high=Decimal("1200"),
            hit=False, warehouse=False, checked_at=now.isoformat(), points=risen_pts,
        )
        g1_a = dashboard.Offer(
            row=price_row(product_title="Grup A1", price="900 TL", target="800 TL", search_group="g1", search_group_label="Grup 1"),
            seller="Amazon", title="Grup A1", stock="", site="site-amazon",
            price=Decimal("900"), target=Decimal("800"), low=Decimal("900"), high=Decimal("900"),
            hit=False, warehouse=False, checked_at=now.isoformat(), points=flat_pts,
        )
        g1_b = dashboard.Offer(
            row=price_row(product_title="Grup A2", price="950 TL", target="800 TL", search_group="g1", search_group_label="Grup 1"),
            seller="Amazon", title="Grup A2", stock="", site="site-amazon",
            price=Decimal("950"), target=Decimal("800"), low=Decimal("950"), high=Decimal("950"),
            hit=False, warehouse=False, checked_at=now.isoformat(), points=flat_pts,
        )
        g2_a = dashboard.Offer(
            row=price_row(product_title="Grup B1", price="1.100 TL", target="800 TL", search_group="g2", search_group_label="Grup 2"),
            seller="Amazon", title="Grup B1", stock="", site="site-amazon",
            price=Decimal("1100"), target=Decimal("800"), low=Decimal("1100"), high=Decimal("1100"),
            hit=False, warehouse=False, checked_at=now.isoformat(), points=flat_pts,
        )
        g2_b = dashboard.Offer(
            row=price_row(product_title="Grup B2", price="1.200 TL", target="800 TL", search_group="g2", search_group_label="Grup 2"),
            seller="Amazon", title="Grup B2", stock="", site="site-amazon",
            price=Decimal("1200"), target=Decimal("800"), low=Decimal("1200"), high=Decimal("1200"),
            hit=False, warehouse=False, checked_at=now.isoformat(), points=flat_pts,
        )

        pane = dashboard.render_watch_pane([o_fall, o_flat, o_rise, g1_a, g1_b, g2_a, g2_b])
        self.assertIn("<button type='button' class='ov-sort-btn' data-watch-sort='closest' aria-pressed='true'>Hedefe en yakın</button>", pane)
        self.assertIn("<button type='button' class='ov-sort-btn' data-watch-sort='drop' aria-pressed='false'>En çok düşen</button>", pane)
        self.assertNotIn("Varsayılan", pane)
        self.assertNotIn("data-watch-sort='default'", pane)
        self.assertIn("data-drop='20.00'", pane)
        self.assertIn("data-drop='0.00'", pane)
        self.assertIn("data-drop='-20.00'", pane)
        self.assertIn("data-group-order='0'", pane)
        self.assertIn("data-group-order='1'", pane)

        page = dashboard.render_dashboard_page(".", {}).decode("utf-8")
        self.assertIn(f"data-app-version='{APP_VERSION}'", page)

        router = server.Router(FakeRuntime())
        live_resp = router.handle(server.Request("GET", "/live/dashboard", ".", {}))
        self.assertEqual(live_resp.status, 200)
        live_json = json.loads(live_resp.payload.decode("utf-8"))
        self.assertEqual(live_json.get("app"), APP_VERSION)

        self.assertIn("sort: 'closest'", assets.OVERVIEW_SCRIPT)
        self.assertIn(".ov-group", assets.OVERVIEW_SCRIPT)
        self.assertIn("data.app !== appVersion", assets.LIVE_SCRIPT)
        self.assertIn("window.location.reload()", assets.LIVE_SCRIPT)

    def test_check_link_skips_amazon_during_active_guard_cooldown(self):
        from hermes.monitor import state as state_ops

        st = {}
        state_ops.note_guard(st, "site:amazon", "Test", RuntimeError("captcha"), "Amazon")
        self.data.files.state.write_text(json.dumps(st), encoding="utf-8")

        class GuardedProvider:
            site = "amazon"
            card_options = ("name",)
            allows_smart_alerts = True
            allows_silent = True
            backs_off_on_protection = True

            def inspect(self, *_args, **_kwargs):
                raise AssertionError("inspect must not be called while site guard is active")

        result = settings.check_link("https://www.amazon.com.tr/dp/B0HLPH7RPK", {"amazon": GuardedProvider()})
        self.assertFalse(result["ok"])
        self.assertIn("erişim molasında", result["error"])
