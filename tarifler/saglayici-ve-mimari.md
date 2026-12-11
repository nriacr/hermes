# Sağlayıcı ve mimari kuralları

## Önkoşul

- Değişiklik bir ticaret sitesinin okuması, ayrıştırması veya izleme döngüsüyle ilgiliyse oku. Yapı ve site davranışı için [docs/mimari.md](../docs/mimari.md).

## Adımlar

### Ürün ve kullanıcı

- Hermes is a Home Assistant add-on that monitors products, search pages,
  product variants, clothing sizes, stock state, and Telegram keywords.
- The primary user is non-technical. Complete changes end to end and explain
  outcomes in clear Turkish.
- The canonical repository is `nriacr/hermes`. Home Assistant installs updates
  from this repository.
- Do not resurrect old product names, legacy add-on names, or removed option
  models.

### Değiştirilemez mimari kurallar

- Each commerce site has an isolated provider under
  `ha-addon/app/hermes/providers/` (`<site>.py`, or a `<site>/` package for
  Amazon and Hepsiburada). The provider owns both fetching and parsing for its
  site and implements the `Provider` interface in `providers/base.py`. A fix
  for one site must not change another site's parser or pricing semantics.
- New sites receive a new provider and focused tests. Register them in
  `providers/registry.py`; never add site-specific logic to `monitor/`.
  Site differences the monitor needs are provider attributes (for example
  `backs_off_on_protection`, `notifies_stock_return`, `keeps_offer`).
- Each site's monitoring round lives in `monitor/cycle.py`, offer evaluation in
  `monitor/results.py`, durable transactions in `database.py`, delivery in
  `delivery.py`, diagnostics in `diagnostics.py`, and the loop and panel commands in
  `monitor/runner.py`, scheduling/state/summary/alerts in their `monitor/`
  modules, shared HTTP helpers in `providers/http.py`, persistence in
  `storage.py`, and every panel page in `web/` behind one router.
- Do not solve problems with monkey patches, duplicate parsers, wrapper scripts,
  runtime source rewriting, or a second implementation left beside the first.
- Remove obsolete code when replacing behavior. Prefer a coherent redesign over
  a quick patch when the current abstraction is wrong.
- Preserve public interfaces unless a migration is explicitly approved:
  option keys, `/data` files, ports, ingress/public routes, and state identity.

### Sağlayıcı sözleşmesi

- Parse only the current product/search-result scope. Never use recommendations,
  reviews, installment amounts, coupon values, crossed-out list prices, or
  unrelated page sections as the payable price.
- Prefer an explicitly displayed payable campaign price when the provider
  supports it (for example `Sepete özel`, `Premium ile`, or `2 ve üzeri`).
- Product variants must retain their own URL, title/variant values, price,
  stock state, and identity. Never copy the cheapest variant's price to siblings.
- A missing product, empty search result, unavailable requested size, or normal
  out-of-stock state is not an operational error. CAPTCHA, HTTP failure, invalid
  markup, timeout, and parser failure are operational errors.
- Never publish stale prices after a failed read. The stock/unavailable table may
  keep an item only when the provider positively identified it as unavailable.
- Amazon warehouse labeling requires positive second-hand evidence and an
  Amazon Warehouse/`Amazon Depo` seller signal. Search-page type alone is not
  enough. New and used offers for the same ASIN are separate rows.
- Amazon search parsing stops before the section headed
  `All Departments içindeki sonuçlar gösteriliyor` and ignores everything below.
- Test where it will run (Nuri 2026-11-02): Hermes runs autonomously on the Pi,
  so every first and every later read test of a site, endpoint or coupon API runs
  through Hermes on the Pi (its own code, session, network and libraries). A read
  that worked only in a browser, on the Mac or with tools Hermes does not use is
  not evidence and must not be reported as working or used to design a provider.
- Search-name matching is phrase based, not an unordered bag of words. Excluded
  terms are comma-separated OR filters.

## Kabul

- Kapsamdaki sağlayıcı ve diğer sağlayıcıların testleri geçer; `sh tools/check.sh` geçer.

## Durma koşulu

- Bir site düzeltmesi başka sitenin ayrıştırıcısını veya fiyat anlamını değiştirecekse dur ve sağlayıcıları ayır. Pi dışında yapılmış bir okuma kanıt sayılmaz.
