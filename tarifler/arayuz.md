# Arayüz ve kullanıcı deneyimi sözleşmesi

## Önkoşul

- Panel, ayar sayfası, mobil görünüm veya kullanıcıya görünen metin değişirken oku. Arayüz kararları: [docs/arayuz-kararlari.md](../docs/arayuz-kararlari.md).

## Adımlar

- Ingress, public desktop, and public mobile must have feature parity. Layout may
  respond to screen size, but actions and data must behave identically.
- Reuse shared renderers and handlers. Do not maintain independent copies of the
  same page for ingress and public access.
- The visual language is dark charcoal/gray with high-contrast text and muted,
  distinguishable provider accents. Do not reintroduce a blue-dominant theme.
- Turkish user-facing text must use correct Turkish characters and grammar.
- Prices are displayed as whole Turkish lira: `1.500 TL`. Parsers may retain
  decimals internally, but UI display omits kuruş as currently designed.
- Mobile product cards stay compact and readable. Preserve all information while
  avoiding excessive vertical space.
- Destructive actions require confirmation. Settings changes clearly indicate
  saving/restart status and return to a usable page when Hermes is ready.
- Above-target multi-result/variant rows are collapsed under their watch name;
  opportunity rows remain immediately visible. Exact duplicate URLs are removed,
  while new and warehouse offers remain distinct.

## Kabul

- Ingress, genel masaüstü ve genel mobil aynı işlevi gösterir; Türkçe metin doğru karakterlerle yazılmıştır; yıkıcı eylem onay ister.

## Durma koşulu

- İki yüzey için ayrı kopya gerekiyorsa dur; ortak çizici ve işleyici kullan. Mavi ağırlıklı tema geri getirilmez.
