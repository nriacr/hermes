# Arayüz ve ayar kararları (Ekim–Kasım 2026 geçmişi)

Kullanıcı kararlarının kaydıdır; kod yolları belirtilen dosyalardadır. Yeni arayüz önerisi önce önizlemeyle
gösterilir, kullanıcı "canlıya al" demeden kurulmaz. Eski tablodaki her veri (satıcı, fiyat, hedef, fark,
min/max, yaş, stok listesi, Telegram, hatalar) ana sayfadan erişilebilir kalır.

## Ana sayfa (3.13.0, 8 Ekim 2026)

- Koyu tema, Sora/Inter yazı tipleri (`web/fonts/`, dış bağlantı yok), neon site renkleri. Kartta az ayrıntı:
  ad sondan kesilir, fiyat, fiyat çizgisi, % değişim, "yeni", son güncelleme yaşı; gerisi dokunulunca açılan
  panelde ve panel kaydırma çubuğu gerektirmez.
- Fırsat kartları küçük, sabit kenarlıklı (dönen çerçeve yok), yalnız site adı (FIRSAT bandı yok), "hedefe en
  yakın" rakamı yok. Varyant farkları (512 GB, renk) çok sonuçlu bölümlerde küçük etiket. Güncelleme zamanı
  stok satırları dahil her öğede görünür. İstatistik ve Ayarlar sayfaları ayrı kalır.
- Kod: `web/dashboard.py` (çizim), `web/pricechart.py` (fiyat çizgisi, `hermes.db` + `state.json`),
  `OVERVIEW_CSS`/`OVERVIEW_SCRIPT` (`web/assets.py`).

## Üst satır ve imza (4.33.0, 31 Ekim 2026)

- Üstte "Özet Tablo" başlığı yok; solda WindSong "imza" logosu (alternatif harfler korunur, HarfBuzz ile
  şekillendirilir; düz çizim farklı görünür). Işık 8 sn'de bir 3 sn'de geçer. Çevrim ve rakam kutuları sabit
  genişlikte tek satır, Ayarlar en sağda, telefonda kutular ikinci sıra. Fırsatlar başlığı yalnız fırsat varken;
  aktif fırsat kartlarında satıcı renginde eşzamanlı dönen ışık. Metin yolu `web/wordmark.py`.

## Takip listesi (4.43–4.44, 16–17 Kasım 2026)

- Tek ızgara: masaüstünde 3 eşit sütun, telefonda alt alta. Satırlar "Düşüştekiler" ve "Yükseliştekiler"
  (her biri 3 ürün), başlıktan başlayan ince çerçevede (`fieldset`+`legend`), pastel mint/gül; ışık yok.
  Çerçeve–kart boşluğu 13 px, radius 33, telefonda yalnız kartlar 8 px dar.
- Seçim son fiyat değişimine değil gidişata bakar (4.44.0): 14 günlük günlük fiyatlara doğrusal eğilim
  (haftalık %), R² ile ağırlıklı sıralama; R²<0,3, son 7 günde değişmeyen, 14 günde net <%0,5 veya yönü ters
  (geri dönen kampanya) elenir. Kartta "▼ haftada %x". 5 günlük basit karşılaştırma yetersiz bulundu.
  "En düşük fiyatta" kolonu istenmedi; "yeni" yalnız ilk kayıttan 3 gün, sonra "sabit". Ürün ana sayfada bir kez;
  site seçilince o sitenin ürünleri, yoksa satır gizli. Hedef altı Fırsatlar en üstte kalır.
- Kod: `web/dashboard.py` (`mover_columns`, `pick_movers`, `render_watch_pane`), `overview.js`.

## Site ikonları ve renkleri (4.41.0, 8 Kasım 2026)

- Kartlarda sitenin iOS uygulama ikonu gösterilir; ikonlar kullanıcı tarafından tek tek verildi ve
  `ha-addon/app/hermes/web/static/site-icons/<site>.png` (156 px, zemin + yuvarlak köşe korunur). Otomatik
  indirme, arka plan silme ve Pillow kaldırıldı; kullanıcı otomatik güncelleme istemedi. Togg'un uygulaması
  "Trumore" olduğundan Togg ikonu odur (4.41.18). Yeni site eklenirse ikonu kullanıcıdan iste.
- Site renkleri logodan (`overview.css --c`): Amazon #F0BE86, Hepsiburada #FF6000, Trendyol #F27A1A,
  MediaMarkt #DF0000, H&M #E50010, IKEA #FFDB00, Togg #00B5E2, Network #C9CCD6, Zara #FFFFFF, Beymen Club #D4B896.

## Arama kartı ve ayarlar (4.26–4.30, 28 Ekim 2026)

- Yeni takip: bağlantı + "Kontrol et" (`POST settings/check` → `Provider.inspect`; arka plan işi, `url→job`,
  `job→sonuç`); yalnız sitenin kutuları (`Provider.card_options`). Ortak alanlar: Hedef fiyat (büyük), Öncelik;
  Aktif anahtarı kart sağ üstünde (yeni takipte yok), 24 saat sustur hep açık.
- Ürün adı + Hedef fiyat min yalnız Amazon/Hepsiburada ARAMA bağlantısında. Amazon: Amazon.com.tr satıcısı,
  otomatik sepet, hariç tut, varyant seçimi. Hepsiburada: Hepsiburada satıcısı, hariç tut; Kontrol et sayfadaki
  `variants` JSON'undan (3 sn), Kapasite/Renk SKU ile. Network/Zara/H&M/Beymen: beden (çoklu "M; L", her beden
  ayrı `WatchRule`); H&M renk; Togg model; IKEA yalnız İnternet/Bayrampaşa/Kartal/Ümraniye. Trendyol/Togg
  için ek kutu yok. Kaldırılanlar: gruplar, günlük özet, Bildirim zamanı, 90 gün, toplu seç düğmeleri.
  Tükenen varyantlar da seçilebilir. Sonraki aşama gerekirse Trendyol varyant seçimi.

## Öncelik süreleri (3.12.0, 8 Ekim 2026) ve sonrası

- Öncelikler yalnız süreyle adlandırılır: `cycle` (Her çevrim), `30m`, `60m`, `3h`, `6h`; eski
  yüksek/orta/düşük, eksik veya bilinmeyen değer `6h` okunur (tüm kartları en alta almanın yolu). Eski adlar
  yeniden getirilmez. Eski bir sürüme dönülürse yeni anahtarları tanımayan sürüm her çevrim okur. Kart başına
  eski `check_interval_minutes` yok sayılır. Güncel aralıklar `constants.CARD_PRIORITIES` (1 dk–12 sa).
- Sessiz bildirim (4.41.12): bildirim gelir ama ses çalmaz (Pushover öncelik −1); bastırma değildir. Kart
  başlığında Aktif anahtarının solunda hoparlör simgesi, `silent: true` yalnız açıkken saklanır. **Togg'a
  hiç eklenmez** (`allows_silent = False`, gece modu yeter).
- Togg'a özel öncelikler 10/15/20/30/45 sn, 1 dk, 5 dk (`TOGG_PRIORITIES`, 4.41.14). Togg "Test modu"
  (4.41.15): hata → bir üst aralık, başarıda geri inmez; kapalıyken veya aralık elle değişince yok sayılır
  (`scheduling.effective_priority`).
