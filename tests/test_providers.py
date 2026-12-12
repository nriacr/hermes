"""Provider read flows: Amazon variants/search and the other sites' fetchers."""

import json
import time
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import ANY, Mock, patch

import requests

from support import LOG_LINES, watch

from hermes.errors import BotProtectionHermesError, EmptySearchResultsHermesError, HermesError, OutOfStockHermesError
from hermes.constants import (
    PRIORITY_INTERVAL_SECONDS,
    AMAZON_SLOWDOWN_RECOVER_SECONDS,
)
from hermes.models import OfferResult, SearchResultItem
from hermes.providers import amazon as amazon_reader
from hermes.providers.amazon import AmazonProvider
from hermes.providers.amazon import parser as amazon_parser
from hermes.providers.amazon.access import MAIN_LANE
from hermes.providers.amazon.client import AmazonClient
from hermes.providers.amazon.search import AmazonSearchCandidate
from hermes.providers.base import DEPO_LANE, ReadContext, WatchRead
from hermes.providers.beymenclub import fetch_beymenclub_page, fetch_beymenclub_size_summary
from hermes.providers.hepsiburada import HepsiburadaProvider, is_challenge_page as hepsiburada_challenge
from hermes.providers.zara import is_interstitial as zara_interstitial
from hermes.utils import extract_asin_from_url

ROOT = "https://www.amazon.com.tr/dp/B000000001"
CHILD = "https://www.amazon.com.tr/dp/B000000002"
UNAVAILABLE = '<span id="productTitle">iPhone</span><div id="availability">Şu anda mevcut değil.</div>'


def site_block(access):
    access.request_finished(True, "B000000001")


def priced(price: str = "100,00", title: str = "iPhone") -> str:
    return (f'<span id="productTitle">{title}</span><div id="corePrice_feature_div"><span class="a-price">'
            f'<span class="a-offscreen">{price} TL</span></span></div>')


def context(watch_names=None, lane: str = "") -> ReadContext:
    return ReadContext(timeout=10, session=requests.Session(), pace=Mock(), watch_names=watch_names or {}, lane=lane)


class AmazonTestCase(unittest.TestCase):
    def setUp(self):
        self.client = AmazonClient()
        self.provider = AmazonProvider(self.client)
        self.fetched = []

    def tearDown(self):
        self.provider.close()

    def serve(self, pages):
        """Answer fetches from a dict (or callable) of URL → HTML."""

        def fetch(url, _ctx, expect_search=False):
            self.fetched.append(url)
            page = pages(url) if callable(pages) else pages[url]
            if isinstance(page, Exception):
                raise page
            return page

        return patch.object(self.provider, "fetch", side_effect=fetch)

    def read(self, rule, outcome=None, ctx=None, fresh=True, lane=""):
        """One read; by default as the first read of a watch (a full sweep, nothing remembered).

        `fresh=False` is the next cycle: page caches are dropped, the rhythm memory stays.
        """
        if fresh:
            self.provider.rhythms.clear()
        else:
            self.provider.begin_cycle()
        return list(self.provider.read(rule, ctx or context(lane=lane), outcome or WatchRead()))


class AmazonRhythmTests(AmazonTestCase):
    """3.9: a red watch is read as a whole once per search round; yellow and green at their own intervals."""

    def family(self, pages):
        variations = [amazon_parser.AmazonProductVariation("Gümüş", ROOT), amazon_parser.AmazonProductVariation("Turuncu", CHILD)]
        return (self.serve(pages), patch.object(amazon_parser, "extract_product_variations", return_value=variations))

    def test_a_watch_is_due_until_it_was_read_then_after_its_interval(self):
        product = watch(url=ROOT, include_variations=True)
        search = watch("Hue", "https://www.amazon.com.tr/s?k=hue")
        self.assertTrue(self.provider.read_due(product))
        with self.serve({ROOT: priced()}), patch.object(amazon_reader.time, "monotonic", return_value=1000):
            self.read(product)
            self.assertFalse(self.provider.read_due(product))
        self.provider.begin_cycle()  # the next search round
        for seconds, due in ((59, False), (60, True)):
            with patch.object(amazon_reader.time, "monotonic", return_value=1000 + seconds):
                self.assertEqual(self.provider.read_due(product), due)
        with patch.object(amazon_reader.time, "monotonic", return_value=1000):
            self.provider.rhythms[self.provider._rhythm_key(search)] = amazon_reader.WatchRhythm(main_at=1000)
        for seconds, due in ((59, False), (60, True)):
            with patch.object(amazon_reader.time, "monotonic", return_value=1000 + seconds):
                self.assertEqual(self.provider.read_due(search), due)

    def test_the_depo_lane_reads_fresh_pages_never_the_ones_the_sweep_fetched_in_the_same_cycle(self):
        rule = watch(url=ROOT, target="100000")
        fetched = []

        def http_read(url, _timeout, _expect_search):
            fetched.append(url)
            return priced("100,00", "iPhone Gümüş")

        with patch.object(self.client, "_http_read", side_effect=http_read), \
                patch.object(amazon_reader.time, "monotonic", return_value=1000):
            list(self.provider.read(rule, context(), WatchRead()))  # the sweep queue
            first = len(fetched)
        with patch.object(self.client, "_http_read", side_effect=http_read), \
                patch.object(amazon_reader.time, "monotonic", return_value=1100):
            # The same cycle (no begin_cycle): a cached page of the sweep must not answer the Depo lane.
            list(self.provider.read(rule, context(lane=DEPO_LANE), WatchRead()))
        self.assertEqual(len(fetched) - first, 1)
        self.assertEqual(self.client.lane, "")
        self.assertIsNone(getattr(self.provider._lane_local, "caches", None))

    def test_a_watch_is_not_due_for_the_other_lane_while_it_is_being_read(self):
        rule = watch(url=ROOT, include_variations=True)
        with self.serve({ROOT: priced()}), patch.object(amazon_reader.time, "monotonic", return_value=1000):
            reads = self.provider.read(rule, context(), WatchRead())
            # Marked busy from the moment the read starts until it ends.
            self.assertTrue(self.provider._is_busy(self.provider._rhythm_key(rule)))
            self.assertFalse(self.provider.read_due(rule))
            list(reads)
            self.assertFalse(self.provider._is_busy(self.provider._rhythm_key(rule)))

    def test_a_failed_search_read_does_not_leave_the_watch_busy(self):
        rule = watch("Hue", "https://www.amazon.com.tr/s?k=hue")
        with patch.object(self.provider, "read_search", side_effect=HermesError("x")):
            with self.assertRaises(HermesError):
                self.provider.read(rule, context(), WatchRead())
        self.assertFalse(self.provider._is_busy(self.provider._rhythm_key(rule)))

    def test_the_depo_lane_reads_products_without_variants_and_the_sweep_reads_families_and_searches(self):
        family = watch(url=ROOT, include_variations=True)
        single = watch("Tek", url=CHILD)
        search = watch("Hue", "https://www.amazon.com.tr/s?k=hue")
        self.assertFalse(self.provider.next_read_is_main(family))  # a family is read in full by the sweep queue
        self.assertTrue(self.provider.needs_sweep(family))
        with self.serve({ROOT: priced()}), patch.object(amazon_reader.time, "monotonic", return_value=1000):
            self.read(family)
            self.assertFalse(self.provider.needs_sweep(family))
        with patch.object(amazon_reader.time, "monotonic", return_value=1060):  # the one-minute interval has passed
            self.assertTrue(self.provider.needs_sweep(family))
        self.assertFalse(self.provider.next_read_is_main(family))
        self.assertTrue(self.provider.next_read_is_main(single))
        self.assertFalse(self.provider.needs_sweep(single))  # nothing to sweep: the Depo lane reads its whole page
        self.assertFalse(self.provider.next_read_is_main(search))
        self.assertTrue(self.provider.needs_sweep(search))
        self.assertTrue(amazon_reader.AmazonProvider.has_depo_lane)

    def test_a_red_watch_is_read_once_per_round_when_it_sweeps_variants(self):
        single = watch(url=ROOT)
        with self.serve({ROOT: priced()}), patch.object(amazon_reader.time, "monotonic", return_value=1000):
            self.assertTrue(self.provider.read_due(single))
            self.read(single)
        with patch.object(amazon_reader.time, "monotonic", return_value=1010):
            self.assertFalse(self.provider.read_due(single))  # respects its 1-minute interval
        with patch.object(amazon_reader.time, "monotonic", return_value=1061):
            self.assertTrue(self.provider.read_due(single))  # Depo-lane 1-min card does not wait for sweep round

        family = watch(url=ROOT + "?v=1", include_variations=True)
        with self.serve({ROOT + "?v=1": priced()}), patch.object(amazon_reader.time, "monotonic", return_value=1000):
            self.assertTrue(self.provider.read_due(family))
            self.read(family)
        with patch.object(amazon_reader.time, "monotonic", return_value=1500):
            self.assertFalse(self.provider.read_due(family))  # same round, however long it takes
        self.provider.begin_cycle()
        with patch.object(amazon_reader.time, "monotonic", return_value=1500):
            self.assertTrue(self.provider.read_due(family))
        with patch.object(amazon_reader.time, "monotonic", return_value=1010):
            self.assertFalse(self.provider.read_due(family))  # a round that ends within 20 s waits for the floor

    def test_the_depo_lane_reads_a_product_without_variants_in_full_in_its_lane(self):
        rule = watch("Tek", url=ROOT, target="100000")
        lanes = []

        def fetch(url, _ctx, expect_search=False):
            lanes.append(self.client.lane)
            return priced("100,00")

        with patch.object(self.provider, "fetch", side_effect=fetch):
            offers = self.read(rule, lane=DEPO_LANE)
        self.assertEqual(len(offers), 1)
        self.assertEqual(lanes, [MAIN_LANE])

    def test_the_gap_between_main_page_reads_goes_to_the_measurement_line(self):
        rule = watch(url=ROOT, include_variations=True)
        with self.serve({ROOT: priced()}):
            for moment in (1000, 1100, 1210):
                with patch.object(amazon_reader.time, "monotonic", return_value=moment):
                    self.read(rule, fresh=False)
        self.assertEqual([round(gap) for _at, gap in self.provider.main_gaps], [100, 110])
        LOG_LINES.clear()
        self.client.access._last_stats_log -= 601
        with patch.object(amazon_reader.time, "monotonic", return_value=1300):
            self.provider.begin_cycle()
        line = next(line for line in LOG_LINES if "Amazon ölçüm:" in line)
        self.assertIn("kart okuma aralığı (tur) medyan/p90=110/110 sn (n=2)", line)
        self.assertIn("istek: depo şeridi=", line)

    def test_watches_that_are_not_due_for_a_sweep_rank_before_the_ones_that_are(self):
        rule = watch(url=ROOT, include_variations=True)
        self.assertEqual(self.provider.read_rank(rule), 1)  # never read: a sweep is due
        with self.serve({ROOT: priced()}), patch.object(amazon_reader.time, "monotonic", return_value=1000):
            self.read(rule)
            self.assertEqual(self.provider.read_rank(rule), 0)
        with patch.object(amazon_reader.time, "monotonic", return_value=1060):
            self.assertEqual(self.provider.read_rank(rule), 1)
        self.assertEqual(self.provider.read_rank(watch("Hue", "https://www.amazon.com.tr/s?k=hue")), 1)

    def test_every_round_reads_all_pages_of_a_family_and_replays_nothing(self):
        rule = watch(url=ROOT, target="100000", include_variations=True)
        pages = {ROOT: priced("100,00", "iPhone Gümüş"), CHILD: priced("200,00", "iPhone Turuncu")}
        serving, variations = self.family(pages)
        with serving, variations, patch.object(amazon_reader.time, "monotonic", return_value=1000):
            first = self.read(rule)
        pages[ROOT] = priced("90,00", "iPhone Gümüş")
        pages[CHILD] = priced("150,00", "iPhone Turuncu")
        with serving, variations, patch.object(amazon_reader.time, "monotonic", return_value=1100):
            second = self.read(rule, fresh=False)
        self.assertEqual(self.fetched, [ROOT, CHILD, ROOT, CHILD])
        self.assertEqual({offer.price for offer in first}, {Decimal("100"), Decimal("200")})
        self.assertEqual({offer.price for offer in second}, {Decimal("90"), Decimal("150")})
        self.assertTrue(all(offer.checked_at is None for offer in second))

    def test_a_yellow_family_is_read_again_after_an_hour_a_green_one_after_three(self):
        yellow, green = (watch(url=ROOT, include_variations=True, priority=p) for p in ("60m", "3h"))
        for rule, interval in ((yellow, 3600), (green, 3 * 3600)):
            with self.subTest(priority=rule.priority):
                self.provider.rhythms[self.provider._rhythm_key(rule)] = amazon_reader.WatchRhythm(
                    main_at=1000, sweep_at=1000)
                with patch.object(amazon_reader.time, "monotonic", return_value=1000 + interval - 1):
                    self.assertFalse(self.provider.needs_sweep(rule))
                with patch.object(amazon_reader.time, "monotonic", return_value=1000 + interval):
                    self.assertTrue(self.provider.needs_sweep(rule))

    def test_a_sold_out_main_page_drops_its_own_offer_but_not_the_others(self):
        rule = watch(url=ROOT, target="100000", include_variations=True, priority="60m")
        pages = {ROOT: priced("100,00", "iPhone Gümüş"), CHILD: priced("200,00", "iPhone Turuncu")}
        serving, variations = self.family(pages)
        with serving, variations:
            with patch.object(amazon_reader.time, "monotonic", return_value=1000):
                self.read(rule)
            pages[ROOT] = UNAVAILABLE
            outcome = WatchRead()
            with patch.object(amazon_reader.time, "monotonic", return_value=1100):
                offers = self.read(rule, outcome, fresh=False)
            self.assertEqual([offer.url for offer in offers], [CHILD])
            self.assertEqual(outcome.unavailable[0]["product_url"], ROOT)

    def test_a_block_with_nothing_remembered_raises(self):
        rule = watch(url=ROOT, target="100000", include_variations=True)
        with self.serve({ROOT: BotProtectionHermesError("Amazon captcha")}):
            with self.assertRaises(BotProtectionHermesError):
                self.read(rule)

    def test_a_watch_without_variants_is_read_in_full_every_time(self):
        rule = watch(url=ROOT, target="100000")
        with self.serve({ROOT: priced("100,00")}), patch.object(amazon_reader.time, "monotonic", return_value=1000):
            self.read(rule)
            self.read(rule, fresh=False)
        self.assertEqual(self.fetched, [ROOT, ROOT])

    def test_changed_settings_forget_the_memory(self):
        rule = watch(url=ROOT, include_variations=True)
        other = watch(url=ROOT, include_variations=True, excluded_terms=["1 TB"])
        self.assertNotEqual(self.provider._rhythm_key(rule), self.provider._rhythm_key(other))

    def test_depot_checks_are_counted(self):
        listing = '<a href="/gp/offer-listing/B000000001?condition=used">Kullanılmış teklifler</a>'
        depot = OfferResult("iPhone", Decimal("90"), "Amazon Depo", ROOT, True)
        with (self.serve(lambda url: "depot-listing"),
              patch.object(amazon_parser, "extract_verified_warehouse_offers_from_listing", side_effect=[[], [depot]])):
            self.provider.page_offers(ROOT, UNAVAILABLE + listing, context(), WatchRead())
        counters = self.client.access.counters
        self.assertEqual((counters["depo_sayfa"], counters["depo_liste"], counters["depo_dogrulanan"]), (1, 1, 1))

    def test_measurements_are_logged_every_ten_minutes(self):
        LOG_LINES.clear()
        self.client.access._last_stats_log -= 601
        self.provider.begin_cycle()
        self.provider.begin_cycle()
        lines = [line for line in LOG_LINES if "Amazon ölçüm:" in line]
        self.assertEqual(len(lines), 1)
        for expected in ("pencere=", "eşik=", "depo: sayfa kontrolü=", "ana sayfa okuması", "varyant taraması"):
            self.assertIn(expected, lines[0])


    def test_measurement_line_is_written_during_a_long_sweep(self):
        """Not only at a cycle start: every fetch may write it once ten minutes have passed."""
        LOG_LINES.clear()
        with patch.object(self.client, "fetch", return_value=priced()):
            self.provider.fetch(ROOT, context())
            self.assertEqual(sum("Amazon ölçüm:" in line for line in LOG_LINES), 0)
            self.client.access._last_stats_log -= 601
            self.provider.fetch(ROOT, context())
            self.provider.fetch(ROOT, context())
        self.assertEqual(sum("Amazon ölçüm:" in line for line in LOG_LINES), 1)

    def test_a_failed_fetch_still_writes_the_measurement_line(self):
        LOG_LINES.clear()
        self.client.access._last_stats_log -= 601
        with patch.object(self.client, "fetch", side_effect=BotProtectionHermesError("captcha")):
            with self.assertRaises(BotProtectionHermesError):
                self.provider.fetch(ROOT, context())
        self.assertEqual(sum("Amazon ölçüm:" in line for line in LOG_LINES), 1)


class AmazonCategoryRhythmTests(AmazonTestCase):
    """The priority category alone decides the reading interval: red every search round, yellow hourly, green 3 hours."""

    def due_after(self, rule, seconds):
        self.provider.begin_cycle()  # a red watch is due once per round, so ask in a later round
        with patch.object(amazon_reader.time, "monotonic", return_value=1000 + seconds):
            return self.provider.read_due(rule)

    def first_read(self, rule, price):
        with self.serve({ROOT: priced(price)}), patch.object(amazon_reader.time, "monotonic", return_value=1000):
            self.read(rule)

    def test_each_category_has_its_own_interval_whatever_the_price(self):
        for priority, interval in (("1m", 60), ("5m", 300), ("15m", 900), ("30m", 1800),
                                   ("60m", 3600), ("3h", 10800), ("6h", 21600), ("12h", 43200), ("cycle", 60)):
            with self.subTest(priority=priority):
                rule = watch(url=ROOT, target="1000", priority=priority)
                self.first_read(rule, "9.000,00")  # far above the target: the price changes nothing
                self.assertFalse(self.due_after(rule, interval - 1))
                self.assertTrue(self.due_after(rule, interval))

    def test_a_red_watch_far_above_its_target_is_still_read_every_round(self):
        rule = watch(url=ROOT, target="3000", priority="cycle")
        self.first_read(rule, "7.000,00")
        self.assertTrue(self.due_after(rule, PRIORITY_INTERVAL_SECONDS["1m"]))

    def test_a_block_wave_stretches_every_interval_and_they_return_by_themselves(self):
        rule = watch(url=ROOT, priority="cycle")
        slow_rule = watch(url=ROOT, priority="15m")
        self.first_read(rule, "100,00")
        access = self.client.access
        site_block(access)  # x1.5 slowdown -> 1.25x for fast (1m), 1.50x for slow (15m)
        self.assertEqual(self.provider.main_interval(rule), 1.25 * PRIORITY_INTERVAL_SECONDS["1m"])
        self.assertEqual(self.provider.main_interval(slow_rule), 1.5 * PRIORITY_INTERVAL_SECONDS["15m"])
        self.assertFalse(self.due_after(rule, 1.25 * PRIORITY_INTERVAL_SECONDS["1m"] - 1))
        self.assertTrue(self.due_after(rule, 1.25 * PRIORITY_INTERVAL_SECONDS["1m"]))
        access.slowdown_since -= AMAZON_SLOWDOWN_RECOVER_SECONDS  # a clean stretch passes
        self.assertEqual(self.provider.main_interval(rule), PRIORITY_INTERVAL_SECONDS["1m"])

    def test_a_yellow_or_green_family_is_swept_at_its_own_longer_interval(self):
        red, yellow = (watch(url=ROOT, include_variations=True, priority=p) for p in ("cycle", "60m"))
        self.assertEqual(self.provider.sweep_interval(red), PRIORITY_INTERVAL_SECONDS["1m"])
        self.assertEqual(self.provider.sweep_interval(yellow), 3600)

    def test_a_watch_never_read_is_due_at_once(self):
        self.assertTrue(self.provider.read_due(watch(url=ROOT)))

class AmazonLaneTests(AmazonTestCase):
    def test_the_main_page_lane_is_set_only_while_it_reads(self):
        rule = watch(url=ROOT, target="100000")
        lanes = []

        def fetch(url, _ctx, expect_search=False):
            lanes.append(self.client.lane)
            return priced("100,00")

        with (patch.object(self.provider, "fetch", side_effect=fetch),
              patch.object(amazon_reader.time, "monotonic", return_value=1000)):
            self.read(rule)
            self.read(rule, fresh=False, lane=DEPO_LANE)
        self.assertEqual(lanes, ["", MAIN_LANE])
        self.assertEqual(self.client.lane, "")


class AmazonProductTests(AmazonTestCase):
    def test_high_price_warning_becomes_stock_absence_without_errors_or_depot_request(self):
        variations = [amazon_parser.AmazonProductVariation("Gümüş", ROOT),
                      amazon_parser.AmazonProductVariation("Turuncu", CHILD)]
        high_price = (priced(title="iPhone Gümüş") + '<div id="desktop_buybox">Normalden yüksek fiyat</div>'
                      '<a href="/gp/offer-listing/B000000001?condition=used">Kullanılmış teklifler</a>')
        with (self.serve({ROOT: high_price, CHILD: priced(title="iPhone Turuncu")}),
              patch.object(amazon_parser, "extract_product_variations", return_value=variations)):
            for _ in range(2):
                self.provider.begin_cycle()
                outcome = WatchRead()
                offers = self.read(watch(url=ROOT, include_variations=True, priority="60m"), outcome)
                self.assertEqual([offer.url for offer in offers], [CHILD])
                self.assertEqual(outcome.errors, [])
                self.assertEqual(outcome.error_details, [])
                self.assertIsNone(outcome.blocked)
                self.assertEqual(outcome.unavailable[0]["product_url"], ROOT)
                self.assertIn("Gümüş", outcome.unavailable[0]["product_title"])
        self.assertEqual(self.fetched, [ROOT, CHILD, CHILD])

    def test_high_price_warning_is_rechecked_and_price_returns_when_warning_disappears(self):
        pages = {ROOT: '<span id="productTitle">iPhone</span><div id="buybox">Normalden yüksek fiyat</div>'}
        with self.serve(pages):
            outcome = WatchRead()
            with self.assertRaises(OutOfStockHermesError):
                self.read(watch(url=ROOT, priority="cycle"), outcome)
            self.assertEqual(outcome.errors, [])
            pages[ROOT] = priced("90,00")
            self.provider.begin_cycle()
            self.assertEqual(self.read(watch(url=ROOT, priority="cycle"))[0].price, Decimal("90"))
        self.assertEqual(self.fetched, [ROOT, ROOT])

    def test_failed_variant_keeps_model_capacity_color_and_its_own_url_when_cached(self):
        rule = watch(url=ROOT, include_variations=True, priority="60m")
        variations = [amazon_parser.AmazonProductVariation("Gümüş Rengi", ROOT),
                      amazon_parser.AmazonProductVariation("Gümüş Rengi", CHILD)]
        missing = ('<span id="productTitle">iPhone Pro Max 512 GB</span>'
                   '<div id="variation_color_name"><span class="selection">Gümüş Rengi</span></div>'
                   '<div id="variation_size_name"><span class="selection">512 GB</span></div>')
        with (self.serve({ROOT: missing, CHILD: priced(title="iPhone Pro Max 1 TB Gümüş Rengi")}),
              patch.object(amazon_parser, "extract_product_variations", return_value=variations)):
            for _ in range(2):
                self.provider.begin_cycle()
                outcome = WatchRead()
                offers = self.read(rule, outcome)
                self.assertEqual([offer.url for offer in offers], [CHILD])
                self.assertEqual(len(outcome.error_details), 1)
                failure = outcome.error_details[0]
                self.assertEqual(failure["product_url"], ROOT)
                self.assertIn("512 GB", failure["product_title"])
                self.assertIn("Gümüş Rengi", failure["product_title"])
                self.assertNotIn("1 TB", failure["product_title"])
                self.assertIn("512 GB", failure["variant"])
        self.assertEqual(self.fetched.count(ROOT), 1)

    def test_fetch_failure_never_borrows_previous_variants_product_title(self):
        variations = [amazon_parser.AmazonProductVariation("Gümüş", ROOT),
                      amazon_parser.AmazonProductVariation("Burgonya", CHILD)]
        outcome = WatchRead()
        with (self.serve({ROOT: priced(title="iPhone 512 GB Gümüş"), CHILD: HermesError("Bağlantı kesildi")}),
              patch.object(amazon_parser, "extract_product_variations", return_value=variations)):
            self.assertEqual(len(self.read(watch(url=ROOT, include_variations=True), outcome)), 1)
        self.assertEqual(outcome.error_details[0]["product_title"], "")
        self.assertEqual(outcome.error_details[0]["product_url"], CHILD)
        self.assertEqual(outcome.error_details[0]["variant"], "Burgonya")

    def test_missing_root_price_still_visits_all_discovered_variants(self):
        rule = watch(url=ROOT, include_variations=True)
        variations = [amazon_parser.AmazonProductVariation("Gümüş", ROOT), amazon_parser.AmazonProductVariation("Turuncu", CHILD)]
        outcome = WatchRead()
        with (self.serve({ROOT: UNAVAILABLE, CHILD: priced()}),
              patch.object(amazon_parser, "extract_product_variations", return_value=variations)):
            offers = self.read(rule, outcome)
        self.assertEqual(self.fetched, [ROOT, CHILD])
        self.assertEqual([offer.url for offer in offers], [CHILD])
        self.assertEqual(outcome.unavailable[0]["product_url"], ROOT)

    def test_depot_listing_is_read_without_a_new_product_price(self):
        html = UNAVAILABLE + '<a href="/gp/offer-listing/B000000001?condition=used">Kullanılmış teklifler</a>'
        depot = OfferResult("iPhone", Decimal("90"), "Amazon Depo", ROOT, True)
        with (self.serve(lambda url: "depot-listing"),
              patch.object(amazon_parser, "extract_verified_warehouse_offers_from_listing", side_effect=[[], [depot]])):
            offers = self.provider.page_offers(ROOT, html, context(), WatchRead())
        self.assertEqual(len(self.fetched), 1)
        self.assertEqual(offers, [depot])

    def test_no_offer_probe_is_bounded_without_hiding_priced_siblings(self):
        rule = watch(url=ROOT, include_variations=True, priority="60m")
        pages = {ROOT: UNAVAILABLE, CHILD: priced("100,00")}
        variations = [amazon_parser.AmazonProductVariation("Gümüş", ROOT), amazon_parser.AmazonProductVariation("Turuncu", CHILD)]
        with (self.serve(pages), patch.object(amazon_parser, "extract_product_variations", return_value=variations),
              patch.object(amazon_reader.time, "monotonic", return_value=100)):
            for price in ("100,00", "101,00"):
                pages[CHILD] = priced(price)
                self.provider.begin_cycle()
                offers = self.read(rule)
            self.assertEqual(self.fetched, [ROOT, CHILD, CHILD])
            self.assertEqual(offers[0].price, Decimal("101"))
            # The expiry is fixed: looking at the cached absence never postpones its probe.
            pages[ROOT] = pages[CHILD]
            with patch.object(amazon_reader.time, "monotonic", return_value=401):
                self.provider.begin_cycle()
                offers = self.read(rule)
        self.assertEqual(self.fetched, [ROOT, CHILD, CHILD, ROOT, CHILD])
        self.assertEqual({offer.url for offer in offers}, {ROOT, CHILD})
        self.assertFalse(self.client.unavailable_product_pages)

    def test_a_red_watchs_own_page_without_offer_is_looked_at_in_every_round(self):
        rule = watch(url=ROOT, priority="cycle")
        with self.serve({ROOT: UNAVAILABLE}):
            for _ in range(3):
                self.provider.begin_cycle()
                with self.assertRaises(OutOfStockHermesError):
                    self.read(rule)
        self.assertEqual(self.fetched, [ROOT, ROOT, ROOT])
        self.assertFalse(self.client.unavailable_product_pages)

    def test_missing_price_probe_is_bounded_but_never_becomes_fake_stock(self):
        rule = watch(url=ROOT, priority="3h")
        with self.serve({ROOT: '<span id="productTitle">iPhone</span>'}):
            for _ in range(2):
                self.provider.begin_cycle()
                with self.assertRaises(HermesError) as caught:
                    self.read(rule)
                self.assertNotIsInstance(caught.exception, OutOfStockHermesError)
        self.assertEqual(self.fetched, [ROOT])
        self.assertEqual(len(self.client.unavailable_product_pages), 1)

    def test_access_failure_never_enters_the_no_offer_cache(self):
        with self.serve({ROOT: BotProtectionHermesError("Amazon captcha")}):
            with self.assertRaisesRegex(HermesError, "captcha"):
                self.read(watch(url=ROOT))
        self.assertFalse(self.client.unavailable_product_pages)

    def test_all_unavailable_family_reports_its_next_useful_probe(self):
        outcome = WatchRead()
        with self.serve({ROOT: UNAVAILABLE}):
            with self.assertRaises(OutOfStockHermesError):
                self.read(watch(url=ROOT, priority="60m"), outcome)
        self.assertIsNotNone(outcome.retry_after)
        # A red watch has no probe to wait for: its page is looked at again in every round.
        red = WatchRead()
        self.client.unavailable_product_pages.clear()
        with self.serve({ROOT: UNAVAILABLE}):
            with self.assertRaises(OutOfStockHermesError):
                self.read(watch(url=ROOT, priority="cycle"), red)
        self.assertIsNone(red.retry_after)

    def test_walks_color_capacity_graph_and_yields_depot_immediately(self):
        rule = watch(url=ROOT, target="100000", include_variations=True)

        def page_for(url):
            index = int(extract_asin_from_url(url)[-1]) - 1
            color, capacity = divmod(index, 3)
            neighbors = {color * 3 + n for n in range(3)} | {n * 3 + capacity for n in range(3)}
            swatches = "".join(f'<li data-asin="B00000000{n + 1}" class="swatchUnavailable">Option {n}</li>' for n in sorted(neighbors))
            return (f'<span id="productTitle">iPhone color {color} capacity {capacity}</span>'
                    f'<div id="variation_size_name"><ul>{swatches}</ul></div>'
                    f'<div id="corePriceDisplay_desktop_feature_div"><span class="a-price"><span class="a-offscreen">{120000 + index},00 TL</span></span></div>'
                    f'<div id="usedBuySection">Kullanılmış ve yeni gibi Satıcı: Amazon Depo'
                    f'<span class="a-price"><span class="a-offscreen">{90000 + index},87 TL</span></span></div>')

        with (self.serve(page_for),
              patch.object(amazon_parser, "extract_product_variations", wraps=amazon_parser.extract_product_variations) as discover):
            stream = iter(self.provider.read(rule, context(), WatchRead()))
            first = next(stream)
            self.assertTrue(first.is_warehouse)
            self.assertEqual(len(self.fetched), 1)
            offers = [first, *stream]
        self.assertEqual(len(set(self.fetched)), 9)
        self.assertEqual(discover.call_count, 9)
        self.assertEqual(len(offers), 18)
        for offer in offers:
            index = int(extract_asin_from_url(offer.url)[-1]) - 1
            expected = Decimal(90000 + index) + Decimal(".87") if offer.is_warehouse else Decimal(120000 + index)
            self.assertEqual(offer.price, expected)

    def test_remembered_exclusions_lose_no_variant_of_a_color_capacity_grid(self):
        rule = watch(url=ROOT, target="100000", include_variations=True, excluded_terms=["capacity 2"])

        def page_for(url):
            index = int(extract_asin_from_url(url)[-1]) - 1
            color, capacity = divmod(index, 3)
            neighbors = {color * 3 + n for n in range(3)} | {n * 3 + capacity for n in range(3)}
            swatches = "".join(f'<li data-asin="B00000000{n + 1}" class="swatchUnavailable">Option {n}</li>' for n in sorted(neighbors))
            return (f'<span id="productTitle">iPhone color {color} capacity {capacity}</span>'
                    f'<div id="variation_size_name"><ul>{swatches}</ul></div>'
                    f'<div id="corePriceDisplay_desktop_feature_div"><span class="a-price"><span class="a-offscreen">{120000 + index},00 TL</span></span></div>')

        with self.serve(page_for):
            first = {offer.url for offer in self.read(rule)}
            first_fetches = len(self.fetched)
            self.provider.begin_cycle()
            second = {offer.url for offer in self.read(rule)}
        self.assertEqual(first_fetches, 9)
        # Capacity 2 is excluded: 3 of 9 pages, read once for their neighbours, then taken from memory.
        self.assertEqual(len(first), 6)
        self.assertEqual(second, first)
        self.assertEqual(len(self.fetched) - first_fetches, 6)
        self.assertEqual(self.client.access.counters["hariç_atlanan"], 3)

    def test_exclusions_skip_offer_read_but_still_expand_and_can_upgrade_cache(self):
        urls = [f"https://www.amazon.com.tr/dp/B00000000{number}" for number in range(1, 4)]
        labels = {urls[0]: "256 GB", urls[1]: "1 TB", urls[2]: "512 GB"}
        variations = [amazon_parser.AmazonProductVariation(labels[item], item) for item in urls]
        filtered = watch(url=ROOT, target="100000", include_variations=True, excluded_terms=["1 TB"])
        unfiltered = watch("iPhone full", url=ROOT, target="100000", include_variations=True)

        def offers_for(page_url, _html, _ctx, _outcome, soup=None):
            return [OfferResult(f"Apple iPhone {labels[page_url]}", Decimal("90000"))]

        LOG_LINES.clear()
        with (self.serve(lambda url: f'<span id="productTitle">Apple iPhone {labels[url]}</span>'),
              patch.object(amazon_parser, "extract_product_variations", return_value=variations) as discover,
              patch.object(self.provider, "page_offers", side_effect=offers_for) as offer_reader):
            self.assertEqual([offer.url for offer in self.read(filtered)], [urls[0], urls[2]])
            self.assertEqual(len(self.fetched), 3)
            self.assertEqual(offer_reader.call_count, 2)
            self.assertEqual([offer.url for offer in self.read(filtered)], [urls[0], urls[2]])
            self.assertEqual(len(self.fetched), 3)
            unfiltered_offers = self.read(unfiltered)
        self.assertEqual([offer.url for offer in unfiltered_offers], urls)
        self.assertEqual(self.fetched, [*urls, urls[1]])
        self.assertEqual(offer_reader.call_count, 3)
        self.assertEqual(discover.call_count, 4)
        self.assertTrue(any("hariç tut filtresi: 1 TB" in line for line in LOG_LINES))
        self.assertIn("hariç_nedeniyle_fiyat_okuması_atlandı=1",
                      next(line for line in LOG_LINES if "Amazon varyasyon taraması:" in line))

    def test_every_variant_page_is_inspected_even_with_a_collapsed_family_list(self):
        rule = watch(url=ROOT, target="100000", include_variations=True)
        urls = [f"https://www.amazon.com.tr/dp/B00000000{number}" for number in range(1, 4)]
        variations = [amazon_parser.AmazonProductVariation(str(number), url) for number, url in enumerate(urls)]
        html = ('<script type="a-state" data-a-state=\'{"key":"twister-plus-desktop-inline-twister-collapse-view-asins-data"}\'>'
                '{"asinsInCollapsedView":["B000000002","B000000003"]}</script>')
        with (self.serve(lambda _url: html),
              patch.object(amazon_parser, "extract_product_variations", return_value=variations) as discover,
              patch.object(amazon_parser, "selected_variation_label", return_value="Gümüş"),
              patch.object(self.provider, "page_offers", side_effect=lambda url, *_a, **_k: [OfferResult("iPhone", Decimal("90000"))]) as reader):
            offers = self.read(rule)
        self.assertEqual(self.fetched, urls)
        self.assertEqual(discover.call_count, 3)
        self.assertEqual(reader.call_count, 3)
        self.assertEqual([offer.url for offer in offers], urls)

    def test_excluded_variants_are_requested_once_then_remembered_with_their_neighbours(self):
        rule = watch(url=ROOT, target="100000", include_variations=True, excluded_terms=["1 TB"])
        variants = {"B000000001": "256 GB", "B000000002": "1 TB", "B000000003": "512 GB"}

        def page_for(url):
            asin = extract_asin_from_url(url)
            swatches = "".join(f'<li data-asin="{item}" class="swatchUnavailable">{label}</li>' for item, label in variants.items())
            return (f'<div id="variation_size_name"><ul>{swatches}</ul><span class="selection">{variants[asin]}</span></div>'
                    f'<span id="productTitle">iPhone {variants[asin]}</span>'
                    '<div id="corePriceDisplay_desktop_feature_div"><span class="a-price"><span class="a-offscreen">100.000,00 TL</span></span></div>')

        with self.serve(page_for):
            for _ in range(2):
                self.provider.begin_cycle()
                self.assertEqual(len(self.read(rule)), 2)
        asins = [extract_asin_from_url(url) for url in self.fetched]
        # The excluded 1 TB page is read in the first cycle only (for its neighbours); the second cycle skips it.
        self.assertEqual(asins, ["B000000001", "B000000002", "B000000003", "B000000001", "B000000003"])
        self.assertEqual(self.client.access.counters["hariç_atlanan"], 1)

    def test_selected_amazon_variants_keep_discovery_edges_and_reopen_after_filter_change(self):
        rule = watch(url=ROOT, include_variations=True, variant_filter={"Boyut": ["256 GB"]})
        sizes = {"B000000001": "256 GB", "B000000002": "1 TB", "B000000003": "256 GB"}
        edges = {"B000000001": ["B000000002"], "B000000002": ["B000000003"], "B000000003": []}

        def page_for(url):
            asin = extract_asin_from_url(url)
            swatches = "".join(f'<li data-asin="{edge}">{sizes[edge]}</li>' for edge in edges[asin])
            data = json.dumps({"dimensions": ["size_name"], "dimensionValuesDisplayData": {asin: [sizes[asin]]}})
            return (f'<span id="productTitle">iPhone {sizes[asin]}</span>'
                    f'<div id="variation_size_name"><ul>{swatches}</ul></div><script>{data}</script>'
                    '<div id="corePriceDisplay_desktop_feature_div"><span class="a-price"><span class="a-offscreen">100.000,00 TL</span></span></div>')

        with self.serve(page_for):
            self.assertEqual([extract_asin_from_url(o.url) for o in self.read(rule)], ["B000000001", "B000000003"])
            self.provider.begin_cycle()
            self.fetched.clear()
            self.assertEqual([extract_asin_from_url(o.url) for o in self.read(rule)], ["B000000001", "B000000003"])
            self.assertEqual([extract_asin_from_url(url) for url in self.fetched], ["B000000001", "B000000003"])
            self.provider.begin_cycle()
            rule.variant_filter = {"Boyut": ["1 TB"]}
            self.assertEqual([extract_asin_from_url(o.url) for o in self.read(rule)], ["B000000002"])

    def test_remembered_exclusion_expires_and_follows_the_watchs_terms(self):
        rule = watch(url=ROOT, include_variations=True, excluded_terms=["1 TB"])
        self.provider._remember_exclusion(CHILD, rule, [])
        self.assertIsNotNone(self.provider._remembered_exclusion(CHILD, rule))
        changed = watch(url=ROOT, include_variations=True, excluded_terms=["2 TB"])
        self.assertIsNone(self.provider._remembered_exclusion(CHILD, changed))
        self.provider._remember_exclusion(CHILD, rule, [])
        entry = self.client.excluded_pages[CHILD]
        self.assertGreater(entry["refresh_at"], time.monotonic() + 3 * 3600 - 1)
        self.assertLess(entry["refresh_at"], time.monotonic() + 9 * 3600 + 1)
        with patch.object(amazon_reader.time, "monotonic", return_value=entry["refresh_at"] + 1):
            self.assertIsNone(self.provider._remembered_exclusion(CHILD, rule))

    def test_parsed_product_page_is_shared_between_watches_in_one_cycle(self):
        rules = [watch(url=ROOT, target="100000", include_variations=True),
                 watch("Telefon fırsatı", url=ROOT, target="95000", include_variations=True)]
        offer = OfferResult("iPhone Gümüş", Decimal("90000"), is_warehouse=True)
        with (self.serve(lambda _url: "html"),
              patch.object(amazon_parser, "parse_product_page", return_value=object()) as parse,
              patch.object(amazon_parser, "extract_product_variations", return_value=[]) as variations,
              patch.object(amazon_parser, "selected_variation_label", return_value="Gümüş"),
              patch.object(amazon_parser, "extract_title", return_value="iPhone"),
              patch.object(self.provider, "page_offers", return_value=[offer]) as extract):
            results = [self.read(rule) for rule in rules]
        self.assertEqual(len(self.fetched), 1)
        self.assertEqual((parse.call_count, variations.call_count, extract.call_count), (1, 1, 1))
        self.assertEqual([len(result) for result in results], [1, 1])

    def test_all_enabled_color_variations_are_read_with_their_labels(self):
        rule = watch("Tablet", url="https://www.amazon.com.tr/dp/B000000001?th=1", target="20000", include_variations=True)
        urls = [rule.url, "https://www.amazon.com.tr/dp/B000000002?psc=1", "https://www.amazon.com.tr/dp/B000000003?psc=1"]
        variations = [SimpleNamespace(label=label, url=url) for label, url in zip(("Antrasit", "Mavi", "Pembe"), urls)]
        with (self.serve(lambda url: url), patch.object(amazon_parser, "extract_product_variations", return_value=variations),
              patch.object(amazon_parser, "extract_offers",
                           side_effect=lambda html, source_url, soup=None, **_kwargs: [OfferResult("Örnek tablet", Decimal("18999"), "Amazon", source_url)])):
            offers = self.read(rule)
        self.assertEqual([offer.url for offer in offers], urls)
        self.assertEqual([offer.title for offer in offers],
                         ["Örnek tablet / Antrasit", "Örnek tablet / Mavi", "Örnek tablet / Pembe"])
        self.assertEqual(self.fetched[0], rule.url)
        self.assertEqual(len(self.fetched), 3)

    def test_variant_scan_stops_after_a_protection_page(self):
        with self.serve({ROOT: BotProtectionHermesError("Amazon captcha")}):
            with self.assertRaisesRegex(HermesError, "captcha"):
                self.read(watch(url=ROOT, include_variations=True))
        self.assertEqual(len(self.fetched), 1)

    def test_partial_family_keeps_yielded_offers_and_reports_the_block(self):
        variations = [amazon_parser.AmazonProductVariation("Gümüş", ROOT), amazon_parser.AmazonProductVariation("Turuncu", CHILD)]
        outcome = WatchRead()
        with (self.serve({ROOT: priced(), CHILD: BotProtectionHermesError("Amazon captcha")}),
              patch.object(amazon_parser, "extract_product_variations", return_value=variations)):
            offers = self.read(watch(url=ROOT, include_variations=True), outcome)
        self.assertEqual(len(offers), 1)
        self.assertIsInstance(outcome.blocked, BotProtectionHermesError)

    def test_variations_are_only_followed_when_enabled(self):
        variations = [amazon_parser.AmazonProductVariation("Gümüş", ROOT), amazon_parser.AmazonProductVariation("Turuncu", CHILD)]
        with self.serve({ROOT: priced(), CHILD: priced()}), \
                patch.object(amazon_parser, "extract_product_variations", return_value=variations):
            self.read(watch(url=ROOT))
        self.assertEqual(self.fetched, [ROOT])


class AmazonSearchTests(AmazonTestCase):
    def test_depot_no_results_notice_ignores_all_category_fallback(self):
        html = ('<div id="search"><h2>Tüm Kategoriler içindeki sonuçlar gösteriliyor</h2><h3>Amazon Depo içinde <b>juo 240w</b> '
                'için sonuç bulunamadı</h3><div class="s-main-slot"><div data-component-type="s-search-result" data-asin="B000000001">'
                '<h2><a href="/dp/B000000001"><span>Juo 240W</span></a></h2><span class="a-price"><span class="a-offscreen">100,00 TL</span>'
                '</span><span>Kullanılmış Amazon Depo</span></div></div></div>')
        rule = watch("Juo 240W", "https://www.amazon.com.tr/s?k=juo+240w&i=warehouse-deals")
        with self.serve({rule.url: html}), patch.object(self.provider, "_detail_offers") as detail:
            with self.assertRaises(EmptySearchResultsHermesError) as caught:
                self.read(rule)
        self.assertTrue(caught.exception.no_results_notice)
        detail.assert_not_called()

    def test_excluded_cards_are_skipped_before_detail_requests(self):
        rule = watch(url="https://www.amazon.com.tr/s?k=iphone", target="100000", excluded_terms=["1 TB"])
        candidates = [AmazonSearchCandidate("iPhone 1 TB", ROOT, Decimal("100000")),
                      AmazonSearchCandidate("iPhone 256 GB", CHILD, Decimal("90000"))]
        with (self.serve(lambda _url: "html"), patch.object(amazon_reader, "extract_result_candidates", return_value=candidates),
              patch.object(self.provider, "_detail_offers", return_value=[]) as detail):
            offers = self.read(rule)
        self.assertEqual([offer.title for offer in offers], ["iPhone 256 GB"])
        self.assertEqual(detail.call_count, 1)
        self.assertEqual(detail.call_args.args[0].title, "iPhone 256 GB")

    def test_read_card_is_kept_but_details_stop_on_captcha(self):
        rule = watch(url="https://www.amazon.com.tr/s?k=iphone", target="100000")
        candidates = [AmazonSearchCandidate("iPhone 256 GB", ROOT, Decimal("90000")),
                      AmazonSearchCandidate("iPhone 512 GB", CHILD, Decimal("120000"))]
        outcome = WatchRead()
        with (self.serve(lambda _url: "html"), patch.object(amazon_reader, "extract_result_candidates", return_value=candidates),
              patch.object(self.provider, "_detail_offers", side_effect=BotProtectionHermesError("Amazon captcha")) as detail):
            offers = self.read(rule, outcome)
        self.assertEqual([offer.title for offer in offers], ["iPhone 256 GB"])
        detail.assert_called_once()
        self.assertIsInstance(outcome.blocked, BotProtectionHermesError)

    def test_deep_scan_always_adds_a_verified_used_price(self):
        search_url = "https://www.amazon.com.tr/s?k=edifier+m60"
        search_html = ('<div class="s-main-slot"><div data-component-type="s-search-result" data-asin="B0D95QG8W4">'
                       '<h2><a href="/dp/B0D95QG8W4"><span>Edifier M60 Compact Masa Hoparlörü - Siyah</span></a></h2>'
                       '<span class="a-price"><span class="a-offscreen">8.899,00 TL</span></span></div></div>')
        detail_html = ('<html><head><title>Edifier M60 Compact Masa Hoparlörü - Siyah</title></head><body>'
                       '<div id="corePriceDisplay_desktop_feature_div"><span class="a-price"><span class="a-offscreen">8.899,00 TL</span></span></div>'
                       '<a href="/gp/offer-listing/B0D95QG8W4?condition=used">Yeni & İkinci El Ürün</a></body></html>')
        listing_html = ('<html><head><title>Edifier M60 Compact Masa Hoparlörü - Siyah</title></head><body><div class="aod-offer">'
                        '<span>İkinci El - Çok İyi</span><a>Amazon Depo</a><span class="a-price"><span class="a-offscreen">8.787,77 TL</span></span>'
                        '</div></body></html>')
        rule = watch("Edifier M60", search_url, target="9000")

        def pages(url):
            return search_html if url == search_url else listing_html if "offer-listing" in url else detail_html

        with self.serve(pages):
            offers = self.read(rule)
        self.assertEqual([offer.price for offer in offers], [Decimal("8899.00"), Decimal("8787.77")])
        self.assertEqual([offer.is_warehouse for offer in offers], [False, True])

    def test_warehouse_search_keeps_only_used_results(self):
        rule = watch("Edifier M60", "https://www.amazon.com.tr/s?k=edifier+m60&i=warehouse-deals", target="9000")
        candidates = [AmazonSearchCandidate("Edifier M60", ROOT, Decimal("8787.77"), is_warehouse=True),
                      AmazonSearchCandidate("Edifier M60 yeni", CHILD, Decimal("8899"))]
        outcome = WatchRead()
        with self.serve(lambda _url: "html"), patch.object(amazon_reader, "extract_result_candidates", return_value=candidates):
            offers = list(self.provider.read(rule, context(), outcome))
        self.assertEqual([(offer.title, offer.is_warehouse) for offer in offers], [("Edifier M60", True)])
        self.assertEqual({key: outcome.search_counts[key] for key in
                          ("sayfa_okundu", "aday", "depo_adayi", "baslik_eslesmesi", "fiyatli_eslesme")},
                         {"sayfa_okundu": 1, "aday": 2, "depo_adayi": 1, "baslik_eslesmesi": 1, "fiyatli_eslesme": 1})

    def test_overlapping_models_go_to_the_most_specific_configured_card(self):
        rule = watch("Apple iPhone 17 Pro", "https://www.amazon.com.tr/s?k=iphone+17+pro")
        candidates = [AmazonSearchCandidate("Apple iPhone 17 Pro 256 GB", ROOT, Decimal("100")),
                      AmazonSearchCandidate("Apple iPhone 17 Pro Max 256 GB", CHILD, Decimal("110"))]
        ctx = context({"amazon": ["Apple iPhone 17 Pro", "Apple iPhone 17 Pro Max"]})
        with (self.serve(lambda _url: "html"), patch.object(amazon_reader, "extract_result_candidates", return_value=candidates),
              patch.object(self.provider, "_detail_offers", return_value=[])):
            offers = self.read(rule, ctx=ctx)
        self.assertEqual([offer.url for offer in offers], [ROOT])


class AmazonSellerFilterTests(unittest.TestCase):
    def test_own_seller_option_keeps_amazon_new_offers_and_every_depot_offer(self):
        provider = AmazonProvider.__new__(AmazonProvider)
        rule = watch(url=ROOT, target="100000", official_seller_only=True)
        offers = [OfferResult("Üçüncü taraf", Decimal("90000"), "Başka Satıcı", ROOT),
                  OfferResult("Bilinmeyen", Decimal("91000"), None, ROOT),
                  OfferResult("Amazon sıfır", Decimal("100000"), "Amazon.com.tr", ROOT),
                  OfferResult("Depo", Decimal("89000"), "Amazon Depo", ROOT, True)]
        self.assertEqual([offer.title for offer in offers if provider.keeps_offer(rule, offer)], ["Amazon sıfır", "Depo"])
        rule.official_seller_only = False
        self.assertEqual(len([offer for offer in offers if provider.keeps_offer(rule, offer)]), 4)

    def test_search_results_without_matches_are_a_normal_empty_result(self):
        with self.assertRaises(EmptySearchResultsHermesError):
            amazon_reader.offers_from_search_results([SearchResultItem("Başka ürün", ROOT, Decimal("1"))], "iPhone")


class OtherSiteTests(unittest.TestCase):
    def test_zara_product_page_is_not_misread_as_a_challenge(self):
        html = ('<script type="application/ld+json">{"@type":"Product","name":"Zara ürün"}</script>'
                '<script>{"customerSettings":{"requireCaptchaValidation":true},"label":"robot"}</script>')
        self.assertFalse(zara_interstitial(html))
        self.assertTrue(zara_interstitial("bm-verify _sec/verify"))

    def test_hm_batch_drops_known_unselected_swatch_ids_and_keeps_unknowns(self):
        from hermes.providers import hm
        url = "https://www2.hm.com/tr_tr/productpage.12345001.html"
        root = {"id": "12345001", "swatches": [{"articleId": "12345002"}, {"articleId": "12345003"}]}
        unselected = {"id": "12345002", "colorName": "Beyaz"}
        unknown = {"id": "12345003"}
        responses = [[root], [root, unselected, unknown], [root], [root, unknown]]
        with patch.object(hm, "_api_get", side_effect=[{"articles": {"productList": rows}} for rows in responses]) as get:
            memory = {}
            hm.fetch_hm_page(Mock(), url, 5, selected_colors={"mavi"}, color_memory=memory)
            hm.fetch_hm_page(Mock(), url, 5, selected_colors={"mavi"}, color_memory=memory)
        self.assertEqual(get.call_args_list[1].args[1], hm._api_url(["12345001", "12345002", "12345003"]))
        self.assertEqual(get.call_args_list[3].args[1], hm._api_url(["12345001", "12345003"]))

    def test_hepsiburada_security_page_is_a_challenge(self):
        self.assertTrue(hepsiburada_challenge("<html>HBBlockAndCaptcha</html>"))
        self.assertFalse(hepsiburada_challenge("<html>Sepete ekle</html>"))

    def test_hepsiburada_search_titles_are_completed_from_the_variant_page(self):
        page = ("<html><body><h1>Samsung Galaxy Tab S10 FE+ 8GB 128GB SM-X620</h1><span>Kapasite:</span><strong>128 GB</strong>"
                "<span>Renk:</span><strong>Mavi</strong><div>18.299,00 TL</div><section>Ürün Bilgileri</section></body></html>")
        provider = HepsiburadaProvider()
        offer = OfferResult("Samsung Galaxy Tab S10 FE+ 8GB 128GB SM-X620", Decimal("18049"), "Hepsiburada",
                            "https://www.hepsiburada.com/samsung-tablet-p-HBCV00008E1SXR")
        with patch.object(provider, "_page", return_value=page):
            enriched = provider._with_variant_titles(context(), [offer])
        self.assertEqual(enriched[0].title, "Samsung Galaxy Tab S10 FE+ 8GB 128GB SM-X620 / 128 GB / Mavi")

    def test_hepsiburada_skips_excluded_variants_and_yields_each_offer_as_read(self):
        from hermes.providers.hepsiburada import parser as hb_parser
        main, keep, drop = ("https://www.hepsiburada.com/x-p-MAIN", "https://www.hepsiburada.com/x-p-KEEP",
                            "https://www.hepsiburada.com/x-p-DROP")
        labels = {main: "256 GB / Abis", keep: "256 GB / Gümüş", drop: "512 GB / Abis"}
        provider = HepsiburadaProvider()
        watch = SimpleNamespace(url=main, name="iPhone", excluded_terms=["512 GB"], max_items_to_scan=10)
        offer = OfferResult("Apple iPhone", Decimal("100"), "Hepsiburada", main)
        opened = []
        with patch.object(hb_parser, "extract_variant_urls", return_value=[main, keep, drop]), \
                patch.object(hb_parser, "extract_embedded_variant_label", side_effect=lambda _html, url: labels[url]), \
                patch.object(hb_parser, "extract_embedded_variant_offer", return_value=offer), \
                patch.object(hb_parser, "extract_offer", return_value=offer), \
                patch.object(hb_parser, "extract_selected_variant_label", return_value=""), \
                patch.object(provider, "_page", side_effect=lambda _ctx, url: opened.append(url) or "<html></html>"):
            stream = provider._product_offers(context(), watch, "<html></html>")
            first = next(stream)
            self.assertEqual(opened, [])  # the main page's offer comes before any other page is read
            rest = list(stream)
        self.assertEqual([first.url] + [item.url for item in rest], [main, keep])
        self.assertEqual(opened, [keep])  # the 512 GB variant was never opened

    def test_hepsiburada_reads_selected_and_unknown_skus_without_opening_unselected_variants(self):
        base = "https://www.hepsiburada.com/iphone-p-"
        properties = {
            "HBCV0001": {"Kapasite": "256 GB", "Renk": "Abis"},
            "HBCV0002": {"Kapasite": "512 GB", "Renk": "Abis"},
            "HBCV0003": {"Kapasite": "256 GB", "Renk": "Siyah"},
            "HBCV0004": {"Kapasite": "256 GB", "Renk": "Gümüş"},
        }
        family = [
            {"sku": sku, "properties": [
                {"displayName": name, "valueObject": {"actualValue": value}}
                for name, value in values.items()
            ]}
            for sku, values in properties.items()
        ]
        links = "".join(f'<a href="{base}{sku}">Renk seçeneği</a>' for sku in [*properties, "HBCV0005"])
        html = f'<div class="variant">{links}</div><script>{json.dumps({"variants": family}, ensure_ascii=False)}</script>'
        provider = HepsiburadaProvider()
        # A stale value must not prevent reading a SKU absent from the current family data.
        provider.families["HBCV0005"] = {"Kapasite": "512 GB"}
        rule = watch(url=base + "HBCV0001", variant_filter={"Kapasite": ["256 GB"], "Renk": ["Abis", "Gümüş"]})
        offer = OfferResult("Apple iPhone", Decimal("100"), "Hepsiburada", rule.url)
        with patch.object(provider, "_page", return_value=html) as page, \
                patch.object(provider, "_variant_offer", return_value=(offer, "")) as read_offer:
            offers = list(provider.read(rule, context(), None))
        page.assert_called_once_with(ANY, rule.url)
        expected = [base + sku for sku in ("HBCV0001", "HBCV0004", "HBCV0005")]
        self.assertEqual([call.args[-1] for call in read_offer.call_args_list], expected)
        self.assertEqual([item.url for item in offers], expected)

    def test_hepsiburada_main_title_never_excludes_another_variant(self):
        from hermes.providers.hepsiburada import parser as hb_parser
        main, wanted = "https://www.hepsiburada.com/x-p-MAIN", "https://www.hepsiburada.com/x-p-512"
        labels = {main: "256 GB", wanted: "512 GB"}
        provider = HepsiburadaProvider()
        watch = SimpleNamespace(url=main, name="iPhone 512", excluded_terms=["256 GB"], max_items_to_scan=10)
        offer = OfferResult("Apple iPhone 17 Pro 256 GB", Decimal("100"), "Hepsiburada", main)
        opened = []
        with patch.object(hb_parser, "extract_variant_urls", return_value=[main, wanted]), \
                patch.object(hb_parser, "extract_embedded_variant_label", side_effect=lambda _html, url: labels[url]), \
                patch.object(hb_parser, "extract_embedded_variant_offer", return_value=offer), \
                patch.object(hb_parser, "extract_offer", return_value=offer), \
                patch.object(hb_parser, "extract_selected_variant_label", return_value=""), \
                patch.object(provider, "_page", side_effect=lambda _ctx, url: opened.append(url) or "<html></html>"):
            list(provider._product_offers(context(), watch, "<html></html>"))
        self.assertEqual(opened, [wanted])  # the 512 GB variant is read although the main title says 256 GB

    def test_amazon_excluded_pages_are_remembered_across_a_restart(self):
        import tempfile
        from pathlib import Path
        from hermes.providers.amazon import pagecache

        class Holder(pagecache.PageCacheMixin):
            def __init__(self):
                self.client = SimpleNamespace(excluded_pages={})

        rule = SimpleNamespace(excluded_terms=["512 GB"])
        neighbours = [amazon_parser.AmazonProductVariation("256 GB", "https://www.amazon.com.tr/dp/B000000001")]
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(pagecache, "EXCLUDED_PAGES_PATH", Path(folder) / "excluded.json"), \
                patch.object(pagecache, "PERSIST_EXCLUDED_PAGES", True):
            before = Holder()
            self.assertIsNone(before._remembered_exclusion("page-512", rule))
            before._remember_exclusion("page-512", rule, neighbours)
            after = Holder()  # a restarted Hermes starts with empty memory
            remembered = after._remembered_exclusion("page-512", rule)
            self.assertEqual(remembered["variations"], neighbours)
            self.assertIsNone(after._remembered_exclusion("page-512", SimpleNamespace(excluded_terms=["1 TB"])))
        from hermes.constants import AMAZON_EXCLUDED_PAGE_REFRESH_SECONDS
        self.assertEqual(AMAZON_EXCLUDED_PAGE_REFRESH_SECONDS, 6 * 3600)

    def test_beymenclub_fetch_uses_its_browser_shaped_headers(self):
        response = SimpleNamespace(status_code=200, headers={"content-type": "text/html; charset=utf-8"},
                                   text="<script>BEYMEN.productMain = {}</script>", raise_for_status=lambda: None)
        response.content = response.text.encode("utf-8")
        session = Mock()
        session.get.return_value = response
        self.assertIs(fetch_beymenclub_page(session, "https://www.beymenclub.com/tr/p_test", 10), response)
        headers = session.get.call_args.kwargs["headers"]
        self.assertIn("Chrome/124", headers["User-Agent"])
        self.assertEqual(headers["Accept-Language"], "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7")

    def test_beymenclub_size_summary_uses_browser_session_headers(self):
        response = SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                                   json=lambda: {"result": {"sizes": [{"sizeName": "XL", "inStock": True}]}})
        session = Mock()
        session.post.return_value = response
        payload = fetch_beymenclub_size_summary(session, "https://www.beymenclub.com/tr/p_test", 1941298, 10)
        self.assertEqual(payload["result"]["sizes"][0]["sizeName"], "XL")
        url, kwargs = session.post.call_args.args[0], session.post.call_args.kwargs
        self.assertEqual(url, "https://www.beymenclub.com/sf-api/api/product/1941298/productsummary")
        self.assertEqual(kwargs["headers"]["Origin"], "https://www.beymenclub.com")
        self.assertEqual(kwargs["headers"]["Sec-Fetch-Site"], "same-origin")

    def test_amazon_paket3_lane_responses_rhythm_and_warehouse_search_guards(self):
        provider = AmazonProvider(AmazonClient())
        try:
            provider._lane_local.caches = {"responses": {"k": "v"}, "pages": {}, "details": {}}
            self.assertEqual(provider.responses, {"k": "v"})
            provider._lane_local.caches = None

            w1 = watch("Kart A", ROOT, variant_filter={"Renk": ["Abis"]})
            w2 = watch("Kart B", ROOT, variant_filter={"Renk": ["Gümüş"]})
            self.assertNotEqual(provider._rhythm_key(w1), provider._rhythm_key(w2))

            rule = watch("Edifier", "https://www.amazon.com.tr/s?k=edifier", target="9000", official_seller_only=True)
            candidates = [AmazonSearchCandidate("Edifier M60", ROOT, Decimal("7500"), is_warehouse=True)]
            detailed = [SearchResultItem("Edifier M60", ROOT, Decimal("8899"), is_warehouse=False, seller="Amazon.com.tr")]
            with patch.object(provider, "fetch", return_value="<html></html>"), \
                    patch.object(amazon_reader, "extract_result_candidates", return_value=candidates), \
                    patch.object(provider, "_detail_offers", return_value=detailed):
                with self.assertRaises(EmptySearchResultsHermesError):
                    list(provider.read(rule, context(), WatchRead()))

            wh_rule = watch("Edifier", "https://www.amazon.com.tr/s?k=edifier&i=warehouse-deals", target="9000")
            no_price = [AmazonSearchCandidate("Edifier M60", ROOT, None, is_warehouse=False)]
            wh_detail = [SearchResultItem("Edifier M60", ROOT, Decimal("7100"), is_warehouse=True, seller="Amazon Depo")]
            with patch.object(provider, "fetch", return_value="<html></html>"), \
                    patch.object(amazon_reader, "extract_result_candidates", return_value=no_price), \
                    patch.object(provider, "_detail_offers", return_value=wh_detail) as detail_mock:
                wh_offers = list(provider.read(wh_rule, context(), WatchRead()))
            detail_mock.assert_called_once()
            self.assertEqual([(o.price, o.is_warehouse) for o in wh_offers], [(Decimal("7100"), True)])
        finally:
            provider.close()

    def test_paket4_beymen_and_zara_session_and_host_guards(self):
        from hermes.providers import beymenclub, zara

        with self.assertRaises(HermesError):
            beymenclub._get_size_summary(Mock(), "https://evil.example/tr/p_test", 1, 5)

        session = Mock()
        session.post.return_value = SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: {"result": {}})
        with patch.object(beymenclub, "count_curl") as count_mock:
            beymenclub._get_size_summary(session, "https://www.beymenclub.com/tr/p_test", 1, 5)
        count_mock.assert_not_called()

        closed = []

        class ClosingSession:
            def get(self, *_args, **_kwargs):
                return SimpleNamespace(
                    status_code=200,
                    headers={"content-type": "text/html"},
                    text='<script type="application/ld+json">{}</script>',
                    content=b'<script type="application/ld+json">{}</script>',
                    encoding="utf-8",
                    raise_for_status=lambda: None,
                )

            def close(self):
                closed.append(True)

        bad_first = SimpleNamespace(
            status_code=200, headers={"content-type": "text/html"}, text="<html>empty</html>",
            content=b"<html>empty</html>", encoding="utf-8", raise_for_status=lambda: None,
        )
        first_session = Mock()
        first_session.get.return_value = bad_first
        with patch.object(zara, "CountedSession", ClosingSession):
            zara.fetch_zara_page(first_session, "https://www.zara.com/tr/tr/p", 5)
        self.assertEqual(closed, [True])


if __name__ == "__main__":
    unittest.main()
