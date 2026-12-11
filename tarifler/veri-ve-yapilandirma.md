# Veri, bildirim ve yapılandırma güvenliği

## Önkoşul

- Kullanıcı verisine (`/data`, `hermes.db`, min/max geçmişi, seçenekler) veya ayar modeline dokunan her değişiklikte oku.

## Adımlar

### Veri ve bildirim güvenliği

- Never commit `/data/options.json`, Telegram sessions, Pushover credentials,
  tunnel tokens, public dashboard tokens, or captured authenticated pages.
- In 4.0, `hermes.db` is authoritative for notification suppression, price history,
  runtime snapshots and the outbox; `/data/state.json` is the compatible export.
  Preserve both.
  Do not delete or reset it unless the user explicitly requests that action.
- Min/max history is persistent and user-owned. Notification reset and min/max
  reset are distinct, confirmed, explicit operations.
- `notify_once_in_24H` suppresses the same opportunity for 24 hours, but a lower
  price or a genuine disappearance followed by reappearance can notify again.
- An incremental opportunity update must merge into the last complete summary;
  it must not replace the table with the partially completed current cycle.

### Yapılandırma modeli

- The current model is `takip_edilenler`; do not restore legacy `products`,
  `search_pages`, or `search_targets` models.
- One watch card can hold up to five mixed product/search URLs from supported
  sites. Site and link type are detected automatically.
- Search-page URLs require a meaningful `name`; product URLs may leave it blank
  and use the provider title.
- `max_items_to_scan` is retained only for compatibility and the effective
  search limit is fixed at 60.
- All configured URLs are validated independently. One unsupported or malformed
  URL must not prevent Hermes from starting or checking valid watches.
- Keep Supervisor options and the settings UI in sync. A UI save must preserve
  unrelated fields, display actionable validation errors, show restart progress,
  and work through both ingress and public access. Watch and Telegram edits stay
  on the page until the user applies them once; that single save restarts Hermes.

## Kabul

- Sır, oturum veya çalışma durumu depoya girmez; arayüz kaydı ilgisiz alanları korur; geçersiz tek bağlantı başlangıcı engellemez.

## Durma koşulu

- Veri silme, sıfırlama veya yedekten geri yükleme ayrı ve açık insan yetkisi ister. Yetki yoksa dur.
