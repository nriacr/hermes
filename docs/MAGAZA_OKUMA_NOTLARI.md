# Mağaza okuma notları ve ayrılmış kararlar

Sağlayıcı davranışının ayrıntısı [ARCHITECTURE](ARCHITECTURE.md) içindedir. Bu belge orada bulunmayan
ölçüm, ret ve operasyon notlarını tutar. Ekim–Kasım 2026 geçmişinden taşındı; mağazalar yapılarını
değiştirir, güncel davranış için kod ve Pi'deki canlı okuma esastır.

## Hepsiburada

- Sayfadaki `variantListing` eski fiyatlı "hayalet satıcı" taşıyabilir; yalnız bazı önbellek kopyalarında
  görünür, Mac aynısını üretmeyebilir. 4.32.5'ten beri gösterilen dışındaki en ucuz satıcı
  `/api/v1/product/listings/<sku>` içinde (`isSalable`) doğrulanmalı ve fiyatı oradan alınmalı; liste
  okunamazsa yalnız gösterilen satıcı sayılır. Günlük işaretleri: "canlı listede doğrulanmadı",
  "canlı satıcı listesi okunamadı". Arama kartlarında bu denetim yok. Kural: doğru ve alınabilir fiyat,
  her teklifi yakalamaktan önce gelir.
- Kupon (4.35.0): `paymentTag` kupon etiketleri kupon bittikten sonra da kalır; fiyatı asla düşürmez. Sepet
  fiyatı `POST /api/v1/withoutAffordability` ile okunur (sayfa `productId`, `definitionId`, `definitionName`,
  `product_category_ids`, ilan etiketleri/kimlikleri ve x-gotham başlıkları gerekir; `providers/hepsiburada/cart.py`):
  `evaluateAsPremiumResult`, yoksa kampanya `discountedPrice` eksi, fiyatın eriştiği en yüksek `conditionAmount`lu
  Premium kupon (`isPremium`, bitmemiş). Premium olmayan satıcı kuponları sayılmaz. Hesap günlükte "hesap:" satırıdır.

## Trendyol

- Sayfa verisi `window["__envoy__SHARED_PROPS"].product` içindedir (ld+json artık `ProductGroup`, renkler ayrı
  URL; eski `.prc-dsc` seçicileri kalktı). Fiyat `merchantListing.winnerVariant.price`: `discountedPrice` ödenecek,
  `sellingPrice`, `originalPrice`, `tyPlusCouponApplicablePrice` (Plus fiyatı); beden `product.variants`. Kural:
  Plus fiyatı varsa o kullanılır, birim fiyat ("325 TL / Adet") yok sayılır, her renk/beden ayrı takip edilir.
- Kuponlar sayfada yok; istemci `apigw.trendyol.com/.../coupons/<contentId>/search` çağırır (başlık
  `x-web-req-source: StorefrontProductGateway`). Hermes'ten Cloudflare **403** döner; aşma denemeleri yapılmaz.
  4.39.1 kuponsuzdur (`COUPONS_ENABLED=False`), kupon hesabı ileride için kodda durur. 4.38.1 brotli sayfa
  çözümlemesini düzeltti.

## Amazon

- 3.6.x (5 Ekim 2026): her engel site geneldir (15→30→60 dk duraklama, 15 dk istemci beklemesi), chrome146
  Linux parmak izi, bekleme sonrası yeni çerez kimliği, hedefin %15'inden pahalı izlemelerin ana sayfaları 10 dk'da bir.
  Aynı listeden varyant fiyatı okumak imkânsız (kardeş fiyatları ajax ile gelir, arama sayfası 13 varyanttan
  ~2'sini gösterir). Kullanıcı hedefe uzak varyant taramasını 15 dk'ya yavaşlatmayı üç kez reddetti
  ([kapatılmış fikirler](https://github.com/nriacr/alfred/blob/main/hafiza/kapatilan-fikirler.md)); jitter de seçilmedi.
  Engel verisi bunu açıkça gerektirmedikçe yeniden önerilmez, önce dalgalar ölçülür.
- 4.45.2 (6 Aralık 2026): moladan sonra "yeni anonim ziyaretçi" kuralı kaldırıldı, aynı çerezlerle dönülür.
  Gerekçe: tek gerçek engelden sonra 10 mola üst üste ilk istekte captcha; çerezler korunarak da ilk istek
  captcha verdi, yani sorun büyük olasılıkla çıkış IP'sidir. Sonraki captcha döngüsünde önce IP düşünülür.
- Otomatik sepet (4.22.0, 24 Ekim 2026; 4.27.0'dan beri kart kutusu yok, uyarılan her Amazon Depo teklifi sepete
  gider, `Provider.adds_deals_to_cart`; yeni teklifler yalnız bildirilir; günde 5 sınırı sürer; asla ödeme/sipariş):
  akış (4.23.1) sepeti her zaman okur, fırsatı önce ekler, sonra diğerlerini "Daha sonra kaydet"e taşır (sıra
  önemsiz, en hızlısı kazanır; aynı ASIN önce kaydedilir); başarı bildirimi yok, yalnız sorun; oturum denetimi
  2 saatte bir. Ölçüm (4.23.0): bildirim 2,1 sn, sepete ~2,6 sn, bitiş 3,8 sn.
  Köprü `/share/hermes-cart/bridge.json`, `POST http://local-hermes-browser:8098/fetch`; Chromium çerezleri
  Pi'de kalır. Ekleme `POST /cart/add-to-cart/ref=…` ve `items[0.base][asin|offerListingId|quantity]` + `clientName`;
  csrf sepet sayfasındaki `form.add-to-cart-data` veya teklifin kendi formundan gelir (`activeCartViewForm`
  jetonu 403 verir); anonim `offerListingId` çalışır; sepet satırları satıcı/durum göstermez, Depo fiyatla
  doğrulanır. Tam Amazon sayfalarını Pi'de Hermes'e taşıma (GIL/CPU 12–15 sn); köprü `view=cart|offer` (0.2.5)
  Chromium'da özetler (toplam 4,9 sn, ekleme ~3 sn). Sınırlar: 60 sn iş yaşı, 24 saatte 5 ekleme, yarım kalan
  POST yeniden denenmez. Kullanıcı önbellekli sepet kısayolunu ve daha hızlı taramayı reddetti.
  Canlı test: geçici kart + yeni kart kimliği, sonra kaldır.
- Depo yeniden bildirim (4.26.1, 28 Ekim): Depo teklifi hedef altında her fiyat değişiminde (yükselse bile)
  yeniden bildirir; normal teklifte "son bildirilenden yüksek = 24 sa sessiz" sürer (`monitor/state.py
  should_alert(warehouse=...)`). Neden: yeni Depo birimi daha pahalı fiyatla sessiz kalmıştı.

## Telegram ile hızlı ekleme (4.37.0, 2 Kasım 2026)

Telefondan ürün eklemek Paylaş → Telegram → Kayıtlı Mesajlar ile yapılır; bağlantı `check_link` ile okunur,
ad + bağlantıdaki beden/renk karta yazılır, fiyat düz mesajla da kabul edilir. Tailscale, Nabu Casa veya evde
olmayı gerektiren yollar kullanıcı kararıyla reddedildi.

## Geliştirme notları

- Canlı Hermes verisini okumak: ha-ssh eklentisinde docker/python yok. Eklenti yalnız yedeği alınır
  (`ha backups new --app <hermes> ...`), tar Mac'e alınıp `data/hermes.db` okunur (durum anlık görüntüsü
  `b"HZ1"+zlib`); kart seçenekleri `ha apps info <hermes> --raw-json`. İşi bitince yedek silinir.
- `.venv` dosyaları iCloud'a boşaltılırsa (`ls -lO` ile `dataless`) `tools/check.sh` ve `import hermes` sıfır
  CPU ile asılır; geçici venv (`requirements-dev.txt` + `ha-addon/app/requirements.txt`) ve `PYTHON`/`RUFF`
  değişkenleriyle çalıştırılır. `install_rpi.sh` yalnız `hermes-work` içinden çalışır. Kurulumda `ha store reload`
  ssh'ı asılı bırakabilir: Supervisor günlüğünde "Loading apps from store" görününce ssh sonlandırılır, yükleme
  arka planda biter, komut yeniden çalıştırılır.
- Disk yazma ölçümü için "Yazma özeti" günlük satırına bakılır; Ekim 2026'da Hermes diske ~0,77 MB/dk yazıyordu.
