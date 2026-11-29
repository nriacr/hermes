"""Eight explicit intervals, migration safety, and shared panel selections."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from pathlib import Path
import unittest
from unittest.mock import patch

from support import key, watch
from hermes.config import prepare_watches
from hermes.constants import CARD_PRIORITIES, DEFAULT_PRIORITY, TOGG_PRIORITIES, normalize_priority
from hermes.monitor import scheduling
from hermes.web import settings
from hermes.web.statistics import check_gaps


STEPS = (("1m", 60, "1 dk"), ("3m", 180, "3 dk"), ("5m", 300, "5 dk"), ("15m", 900, "15 dk"),
         ("30m", 1800, "30 dk"), ("60m", 3600, "60 dk"), ("3h", 10800, "3 saat"),
         ("6h", 21600, "6 saat"), ("12h", 43200, "12 saat"))


class FrequencyTests(unittest.TestCase):
    def test_only_the_nine_requested_intervals_are_selectable(self):
        self.assertEqual(CARD_PRIORITIES, tuple(step[0] for step in STEPS))
        self.assertEqual(DEFAULT_PRIORITY, "1m")
        html = settings.new_watch_form(0, "settings/check")
        self.assertNotIn("Her çevrim", html)
        for value, _seconds, label in STEPS:
            self.assertIn(f"value='{value}'", html)
            self.assertIn(f">{label}</option>", html)
        self.assertNotIn(" sn</option>", html)

    def test_only_togg_cards_offer_second_intervals(self):
        togg_url = "https://configurator.togg.com.tr/"
        self.assertEqual(TOGG_PRIORITIES, ("10s", "15s", "20s", "30s", "45s", "1m", "5m"))
        togg = settings.watch_form({"name": "T10X", "url_1": togg_url, "priority": "15s"}, 0)
        self.assertIn("value='15s' title='15 sn arayla taranır' selected>15 sn</option>", togg)
        select = togg.split("data-watch-priority>", 1)[1].split("</select>", 1)[0]
        self.assertEqual(select.count("<option value="), len(TOGG_PRIORITIES))
        self.assertNotIn(">15 dk</option>", togg)
        other = settings.watch_form({"name": "Kart", "url_1": watch().url, "priority": "10s"}, 1)
        self.assertNotIn(" sn</option>", other)
        self.assertIn("value='1m' title='1 dk arayla taranır' selected", other)
        self.assertNotIn(" sn</option>", settings.bulk_toolbar())
        form = {"watches_count": ["1"], "watches_0_name": ["T10X"], "watches_0_target_price": ["2000000"],
                "watches_0_url_1": [togg_url], "watches_0_active": ["on"], "watches_0_priority": ["10s"]}
        self.assertEqual(prepare_watches(settings.build_watches(form))[0].priority, "10s")
        with self.assertRaises(ValueError):
            settings.build_watches({**form, "watches_0_priority": ["12h"]})
        with self.assertRaises(ValueError):
            settings.build_watches({**form, "watches_0_url_1": [watch().url], "watches_0_priority": ["10s"]})
        # A stored choice the site does not offer becomes its nearest offered one.
        self.assertEqual(prepare_watches([{"name": "T10X", "target_price": 1, "url_1": togg_url, "priority": "6h"}])[0].priority, "5m")
        self.assertEqual(prepare_watches([{"name": "K", "target_price": 1, "url_1": watch().url, "priority": "20s"}])[0].priority, "1m")

    def test_togg_second_interval_is_due_after_its_seconds_with_five_second_rounds(self):
        now = datetime.now(timezone.utc)
        rule = prepare_watches([{"name": "T10X", "target_price": 1, "url_1": "https://configurator.togg.com.tr/", "priority": "10s"}])[0]
        with patch.object(scheduling, "local_now", return_value=now):
            self.assertFalse(scheduling.watch_check_due(rule, {"last_checked_at": (now - timedelta(seconds=9)).isoformat()}, 5))
            self.assertTrue(scheduling.watch_check_due(rule, {"last_checked_at": (now - timedelta(seconds=10)).isoformat()}, 5))

    def test_boundary_for_each_interval_uses_minutes_even_with_five_second_rounds(self):
        now = datetime.now(timezone.utc)
        checked = {"last_checked_at": now.isoformat()}
        for value, seconds, _label in STEPS:
            rule = watch(priority=value)
            with self.subTest(priority=value):
                with patch.object(scheduling, "local_now", return_value=now + timedelta(seconds=seconds - 1)):
                    self.assertFalse(scheduling.watch_check_due(rule, checked, 5))
                with patch.object(scheduling, "local_now", return_value=now + timedelta(seconds=seconds)):
                    self.assertTrue(scheduling.watch_check_due(rule, checked, 5))

    def test_legacy_cycle_maps_to_one_minute_without_changing_watch_identity(self):
        original = watch(priority="cycle")
        migrated = watch(priority="1m")
        self.assertEqual(normalize_priority("cycle"), "1m")
        self.assertEqual(key(original), key(migrated))
        config = [{"name": "Korunan kart", "url_1": original.url, "target_price": 1000, "priority": "cycle"}]
        self.assertEqual(prepare_watches(config)[0].priority, "1m")
        self.assertEqual(config[0]["priority"], "cycle")  # no destructive rewrite of stored options

    def test_existing_long_intervals_and_pre_312_fallback_remain_unchanged(self):
        for value in ("30m", "60m", "3h", "6h"):
            self.assertEqual(normalize_priority(value), value)
        for value in (None, "high", "medium", "low", "unknown"):
            self.assertEqual(normalize_priority(value), "6h")

    def test_every_new_interval_survives_panel_save_and_configuration_load(self):
        for value, _seconds, label in STEPS:
            with self.subTest(priority=value):
                saved = settings.build_watches({"watches_count": ["1"], "watches_0_name": ["Kart"],
                    "watches_0_target_price": ["1000"], "watches_0_url_1": [watch().url],
                    "watches_0_active": ["on"],
                    "watches_0_priority": [value]})
                self.assertEqual(prepare_watches(saved)[0].priority, value)
                self.assertIn(f"selected>{label}</option>", settings.watch_form(saved[0], 0))

    def test_supervisor_schema_accepts_the_card_sound_option(self):
        source = (Path(__file__).resolve().parents[1] / "ha-addon/config.yaml").read_text()
        schema = source.split("\nschema:\n", 1)[1].split("  takip_edilenler:\n", 1)[1]
        self.assertIn('      silent: "bool?"', schema.splitlines())

    def test_silent_choice_survives_panel_save_and_configuration_load(self):
        form = {"watches_count": ["1"], "watches_0_name": ["Kart"], "watches_0_target_price": ["1000"],
                "watches_0_url_1": [watch().url], "watches_0_active": ["on"], "watches_0_priority": ["1m"]}
        plain = settings.build_watches(form)
        self.assertNotIn("silent", plain[0])
        self.assertFalse(prepare_watches(plain)[0].silent)
        saved = settings.build_watches({**form, "watches_0_silent": ["1"]})
        self.assertTrue(prepare_watches(saved)[0].silent)
        self.assertIn("name='watches_0_silent' value='1' checked", settings.watch_form(saved[0], 0))
        self.assertNotIn("name='watches_0_silent' value='1' checked", settings.watch_form(plain[0], 0))
        togg = {**saved[0], "url_1": "https://www.togg.com.tr/x"}
        self.assertFalse(prepare_watches([togg])[0].silent)
        self.assertNotIn("watches_0_silent", settings.watch_form(togg, 0))

    def test_pre_update_form_saves_the_removed_choice_as_one_minute(self):
        saved = settings.build_watches({"watches_count": ["1"], "watches_0_name": ["Kart"],
            "watches_0_target_price": ["1000"], "watches_0_url_1": [watch().url],
            "watches_0_active": ["on"], "watches_0_priority": ["cycle"]})
        self.assertEqual(saved[0]["priority"], "1m")

    def test_statistics_keep_fastest_card_history_across_the_migration(self):
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(watch_key="same-card", priority=priority, at=now + timedelta(minutes=index))
                for index, priority in enumerate(("high", "cycle", "1m"))]
        self.assertEqual([gap for _read, gap in check_gaps(rows, now)], [60, 60])


if __name__ == "__main__":
    unittest.main()
