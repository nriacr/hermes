import threading
import unittest
from unittest import mock

from hermes.web import statistics as page


class GuardedSectionTests(unittest.TestCase):
    def test_returns_value(self):
        self.assertEqual(page.guarded("a", lambda: 5, 0), 5)

    def test_error_falls_back(self):
        def boom():
            raise ValueError("x")
        with mock.patch.object(page, "log") as log:
            self.assertEqual(page.guarded("a", boom, "yedek"), "yedek")
        self.assertIn("ValueError", log.call_args[0][0])

    def test_stuck_section_does_not_block_page(self):
        release = threading.Event()
        try:
            with mock.patch.object(page, "SECTION_LIMIT_SECONDS", 0.2), mock.patch.object(page, "log") as log:
                self.assertEqual(page.guarded("takılan", release.wait, "yedek"), "yedek")
            self.assertIn("takılan", log.call_args[0][0])
        finally:
            release.set()


class CacheTests(unittest.TestCase):
    def setUp(self):
        page.clear_statistics_cache()
        self.addCleanup(page.clear_statistics_cache)

    def test_second_call_is_served_from_memory(self):
        with mock.patch.object(page, "_statistics_html", return_value="<p>sayfa</p>") as build:
            self.assertEqual(page.statistics_live_html("", {"p": ["24h"]}), "<p>sayfa</p>")
            self.assertEqual(page.statistics_live_html("", {"p": ["24h"]}), "<p>sayfa</p>")
        self.assertEqual(build.call_count, 1)

    def test_stale_page_is_shown_while_new_one_is_prepared(self):
        with mock.patch.object(page, "_statistics_html", side_effect=["eski", "yeni"]):
            self.assertEqual(page.statistics_live_html("", {"p": ["24h"]}), "eski")
            with mock.patch.object(page, "CACHE_FRESH_SECONDS", 0.0):
                page._cache["24h"] = (page._cache["24h"][0] - 5, 0.0, "eski")
                self.assertEqual(page.statistics_live_html("", {"p": ["24h"]}), "eski")
                for _ in range(50):
                    if page._cache["24h"][2] == "yeni":
                        break
                    threading.Event().wait(0.1)
            self.assertEqual(page._cache["24h"][2], "yeni")


if __name__ == "__main__":
    unittest.main()


class NetworkOutageTests(unittest.TestCase):
    def reads(self, rows):
        from datetime import datetime, timedelta
        from hermes.history import Read
        start = datetime(2026, 10, 28, 23, 23).astimezone()
        return [Read(start + timedelta(minutes=m), site, outcome, 0, "k", "p", detail) for m, site, outcome, detail in rows]

    def test_only_confirmed_network_outages_are_excluded(self):
        rows = self.reads([(0, "togg", "connection", "SSLError"),
                           (1, "amazon", "unreadable", "Operation timed out"),
                           (2, "amazon", "network_unavailable", ""), (3, "amazon", "ok", "")])
        kept, dropped = page.without_network_outages(rows)
        self.assertEqual((dropped, [item.outcome for item in kept]), (1, ["connection", "unreadable", "ok"]))

    def test_single_site_failure_stays(self):
        rows = self.reads([(0, "amazon", "timeout", ""), (90, "amazon", "unreadable", "Operation timed out")])
        self.assertEqual(page.without_network_outages(rows)[1], 0)

    def test_unreadable_without_network_words_stays(self):
        rows = self.reads([(0, "togg", "unreadable", "fiyat yok"), (1, "amazon", "unreadable", "fiyat yok")])
        self.assertEqual(page.without_network_outages(rows)[1], 0)

    def test_render_tiles_uses_single_last_cycle_query(self):
        from datetime import datetime, timezone

        last = (datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc), 42.0)
        with mock.patch.object(page, "read_last_cycle", return_value=last) as read_last:
            html = page.render_tiles([], [])
        read_last.assert_called_once()
        self.assertIn("42 sn", html)


class StatisticsPaket3Tests(unittest.TestCase):
    def test_30d_period_rollup_outbox_cart_guard_and_system_footer(self):
        from datetime import datetime, timedelta, timezone
        from support import TempData
        from hermes.history import History, read_stats_rollup
        from hermes.monitor.state import guard_store, site_guard_key

        data = TempData()
        try:
            hist = History.at(data.files.database)
            now = datetime.now(timezone.utc)
            hist.record_read("amazon", "ok", 120, "k1", "1m", "")
            hist.record_read("amazon", "http_503", 250, "k1", "1m", "503")
            hist.database.transaction([
                ("INSERT OR REPLACE INTO snapshots VALUES (?,?)", ("cart_session_problem", "")),
                ("INSERT INTO outbox(id,payload,state,attempts,due,created,delivered) VALUES (?,?,?,?,?,?,?)",
                 ("o1", '{"price":"100","message":"Site: Amazon\\nÜrün"}', "sent", 1, now.timestamp(), now.timestamp() - 2, now.timestamp())),
            ])
            rollup = read_stats_rollup(data.files.database, now - timedelta(days=30), now - timedelta(days=31), 21600)
            tiles_html, chart_html, figs, err_html, spells_html, daily_html, outage = page._build_from_rollup(
                rollup, now - timedelta(days=30), now, "30d"
            )
            self.assertIn("30 gün", page.render_period_switch(".", "30d"))
            self.assertEqual(figs[0].reads, 2)
            self.assertIn("503 · site meşgul", err_html)
            state = {}
            guard_store(state)[site_guard_key("amazon")] = {"until": (now + timedelta(minutes=12)).isoformat(), "kind": "http_503"}
            sites_html = page.render_sites(figs, {}, guards=guard_store(state), now=now)
            self.assertIn("Erişim molasında", sites_html)
            with mock.patch.object(page, "DATABASE_PATH", data.files.database):
                outbox_html = page.render_outbox_and_cart("Son 30 gün", now - timedelta(days=30))
                sys_html = page.render_system_footer()
            self.assertIn("Amazon Sepet", outbox_html)
            self.assertIn("Bugün 0 / 5 sepet", outbox_html)
            self.assertIn("hermes.db", sys_html)
            hist.close()
        finally:
            data.cleanup()
