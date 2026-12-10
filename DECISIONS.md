# Hermes teknik kararları

| Karar | Gerekçe ve uygulama |
|---|---|
| Site sağlayıcıları bağımsız. | Fiyat ve stok seçimi sitenin kendi sayfa ve varyantına bağlı. Ortak kuyruk farklı semantiği tek kurala indirgemez. [Sağlayıcı sözleşmesi](AGENTS.md#provider-contract). |
| Gerçek okuma testi Pi’de Hermes ile yapılır. | Mac tarayıcısı ayrı ağ, oturum ve ayrıştırıcı kullanır. 2 Kasım 2026 Nuri kararı ilk ve sonraki bütün gerçek okumalar için bağlayıcı. [Çalışma sözleşmesi](AGENTS.md). |
| 4.0’dan beri SQLite tek otorite, JSON uyumlu dışa aktarım. | Geçmiş, bildirim susturma ve iş kuyruğu restart sonrası korunur. Panel tablo güncellemesi tamamlanmış duruma birleşir. [Kalıcılık tasarımı](docs/ARCHITECTURE.md#durable-data-and-migration). |
| Sıralı site okumaları ve kilitli ortak durum. | Tek siteye istek çoğalması, yarış, yanlış teslim ve Pi yükü engellenir. [Çalışma zamanı](docs/ARCHITECTURE.md#runtime-and-scheduling). |
| Sağlayıcı arızası, yok stok ve modem kesintisi ayrı. | Bayat fiyatı yeni teklif gibi yayınlamamak ve gereksiz uyarıyı önlemek gerekir. TOGG gece beklemesi kendi durumudur. [Hata kayıtları](docs/ERROR_RECORDS.md). |
| Önce fırsat bildirimi, sonra izinli Amazon sepeti. | Chromium’daki oturum Hermes paneline veya loga çıkmaz. Sınırlı sepet, ödeme ve sipariş içermez. [Sepet köprüsü](https://github.com/nriacr/alfred/tree/main/deploy/addons/hermes_browser). |
| Mümkünse yalnız kod geri alınır. | Eski sürüm yeni patch ile yayımlanır. Veri restore’u ve min/max/bildirim sıfırlamaları ayrı onaya bağlıdır. [Geri dönüş](DEPLOYMENT.md). |
| Public panel ve HA ingress ayrı sınır. | Portlar, yetki, tünel ve PIN sözleşmesi mevcut kullanıcı erişimini korur. Uygulama gizli verileri panel testinde veya örnekte kullanılmaz. [Erişim kuralları](AGENTS.md#home-assistant-compatibility). |
| Hepsiburada fiyatı canlı satıcı listesiyle doğrulanır; kupon etiketi fiyatı düşürmez. | Önbellekteki hayalet satıcı ve süresi bitmiş etiket yanlış fırsat üretir. Doğru ve alınabilir fiyat her teklifi yakalamaktan önce gelir. [Mağaza notları](docs/MAGAZA_OKUMA_NOTLARI.md#hepsiburada) |
| Trendyol kuponsuz okunur. | Kupon API'si Hermes'ten Cloudflare 403 verir, aşma denemesi yapılmaz; Plus fiyatı varsa kullanılır. [Mağaza notları](docs/MAGAZA_OKUMA_NOTLARI.md#trendyol) |
| Depo teklifi hedef altında her fiyat değişiminde yeniden bildirir. | Yeni Depo birimi daha pahalı fiyatla sessiz kalmıştı; Depo bildirimi kaçırılmaz. Normal teklif 24 saat kuralını korur. [Mağaza notları](docs/MAGAZA_OKUMA_NOTLARI.md#amazon) |
| Amazon: yavaş varyant taraması ve engel sonrası yeni anonim ziyaretçi kullanılmaz. | Kullanıcı varyant fiyatlarının taze kalmasını ister; engelin büyük olasılıkla çıkış IP'sinden geldiği ölçüldü (6 Aralık 2026). [Mağaza notları](docs/MAGAZA_OKUMA_NOTLARI.md#amazon) |
| Telefondan ekleme Telegram Kayıtlı Mesajlar ile; Tailscale/Nabu Casa/Safari akışları yok. | Kullanıcı evde olma veya ek hizmet şartı istemedi. [Mağaza notları](docs/MAGAZA_OKUMA_NOTLARI.md#telegram-ile-hızlı-ekleme-4370-2-kasım-2026) |
| Arayüz kararları kullanıcıya önizlemeyle gösterilir; site ikonları kullanıcı verdiği uygulama ikonlarıdır; Togg'da sessiz bildirim yoktur. | Tek kullanıcı, sade ve az ayrıntılı ekran ister; otomatik ikon indirme reddedildi. [Arayüz kararları](docs/ARAYUZ_KARARLARI.md) |
| Takip listesi 14 günlük doğrusal eğilimle sıralanır; öncelikler yalnız süreyle adlandırılır. | Kısa dönem fiyat oynamaları ve geri dönen kampanyalar yanıltıcıydı; eski yüksek/orta/düşük adları geri getirilmez. [Arayüz kararları](docs/ARAYUZ_KARARLARI.md) |
