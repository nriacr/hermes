# Veri, bildirim ve yapılandırma güvenliği

## Önkoşul

- Kullanıcı verisine (`/data`, `hermes.db`, min/max geçmişi, seçenekler) veya ayar modeline dokunan her değişiklikte oku.

## Adımlar

### Veri ve bildirim güvenliği

- `/data/options.json`, Telegram oturumları, Pushover kimlik bilgileri, tünel jetonları, genel panel jetonları ve kimliği doğrulanmış sayfa kayıtları depoya girmez.
- 4.0'dan beri `hermes.db` bildirim susturma, fiyat geçmişi, çalışma anlık görüntüleri ve gönderi kutusu için yetkili kaynaktır; `/data/state.json` uyumlu dışa aktarımdır. İkisini de koru; kullanıcı açıkça istemedikçe silme veya sıfırlama.
- Min/maks geçmişi kalıcıdır ve kullanıcıya aittir. Bildirim sıfırlama ile min/maks sıfırlama ayrı, onaylı ve açık işlemlerdir.
- `notify_once_in_24H` aynı fırsatı 24 saat susturur; daha düşük fiyat veya gerçek kaybolup yeniden belirme yine bildirir.
- Artımlı fırsat güncellemesi son tam özete birleşir; tabloyu yarım kalmış turla değiştirmez.

### Yapılandırma modeli

- Güncel model `takip_edilenler`; eski `products`, `search_pages`, `search_targets` modellerini geri getirme.
- Bir takip kartı desteklenen sitelerden en fazla beş karışık ürün/arama URL'si taşır; site ve bağlantı türü otomatik anlaşılır.
- Arama URL'si anlamlı `name` ister; ürün URL'sinde boş bırakılırsa sağlayıcı başlığı kullanılır.
- `max_items_to_scan` yalnız uyumluluk için durur; etkin arama sınırı 60'tır.
- Bütün URL'ler bağımsız doğrulanır; desteklenmeyen veya bozuk tek URL Hermes'in başlamasını ya da geçerli takipleri denetlemesini engellemez.
- Supervisor seçenekleri ve ayar arayüzü eşit kalır: arayüz kaydı ilgisiz alanları korur, uygulanabilir doğrulama hatası gösterir, yeniden başlatma ilerlemesini gösterir ve ingress ile genel erişimde çalışır. Takip ve Telegram düzenlemeleri kullanıcı bir kez uygulayana kadar sayfada kalır; bu tek kayıt Hermes'i yeniden başlatır.

## Kabul

- Sır, oturum veya çalışma durumu depoya girmez; arayüz kaydı ilgisiz alanları korur; geçersiz tek bağlantı başlangıcı engellemez.

## Durma koşulu

- Veri silme, sıfırlama veya yedekten geri yükleme ayrı ve açık insan yetkisi ister. Yetki yoksa dur.
