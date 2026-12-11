# Sağlayıcı ve mimari kuralları

## Önkoşul

- Değişiklik bir ticaret sitesinin okuması, ayrıştırması veya izleme döngüsüyle ilgiliyse oku. Yapı ve site davranışı için [docs/mimari.md](../docs/mimari.md).

## Adımlar

### Ürün ve kullanıcı

- Hermes, ürün, arama sayfası, varyant, beden, stok ve Telegram anahtar kelimelerini izleyen bir Home Assistant eklentisidir.
- Asıl kullanıcı teknik değildir: işi uçtan uca bitir, sonucu sade Türkçe anlat.
- Kanonik depo `nriacr/hermes`; Home Assistant güncellemeleri buradan kurar.
- Eski ürün adlarını, eski eklenti adlarını ve kaldırılmış seçenek modellerini geri getirme.

### Değiştirilemez mimari kurallar

- Her site `ha-addon/app/hermes/providers/` altında yalıtılmış bir sağlayıcıdır (`<site>.py`; Amazon ve Hepsiburada için `<site>/` paketi). Sağlayıcı kendi sitesinin hem çekmesini hem ayrıştırmasını yapar ve `providers/base.py` içindeki `Provider` arayüzünü uygular. Bir sitenin düzeltmesi başka sitenin ayrıştırıcısını veya fiyat anlamını değiştirmez.
- Yeni site, yeni sağlayıcı ve odaklı testlerle gelir; `providers/registry.py`'ye kaydedilir. `monitor/` içine siteye özgü mantık eklenmez; izleyicinin ihtiyaç duyduğu fark sağlayıcı özelliğidir (ör. `backs_off_on_protection`, `notifies_stock_return`, `keeps_offer`).
- Yerleşim: site turu `monitor/cycle.py`, fırsat değerlendirme `monitor/results.py`, kalıcı işlemler `database.py`, teslim `delivery.py`, tanı `diagnostics.py`, döngü ve panel komutları `monitor/runner.py`, zamanlama/durum/özet/uyarılar `monitor/` modülleri, ortak HTTP `providers/http.py`, kalıcılık `storage.py`, bütün panel sayfaları tek yönlendirici arkasında `web/`.
- Sorunu monkey patch, yinelenen ayrıştırıcı, sarmalayıcı betik, çalışma zamanı kaynak yeniden yazımı veya ilkinin yanında kalan ikinci uygulamayla çözme.
- Davranış değişince eski kodu sil. Soyutlama yanlışsa hızlı yama yerine tutarlı yeniden tasarımı seç.
- Açık geçiş onayı olmadan genel arayüzler korunur: seçenek anahtarları, `/data` dosyaları, portlar, ingress/public yollar, durum kimliği.

### Sağlayıcı sözleşmesi

- Yalnız mevcut ürün/arama sonucu kapsamını ayrıştır. Öneriler, yorumlar, taksit tutarları, kupon değerleri, üstü çizili liste fiyatları ve ilgisiz bölümler ödenecek fiyat sayılmaz.
- Sağlayıcı destekliyorsa açıkça gösterilen ödenebilir kampanya fiyatını (`Sepete özel`, `Premium ile`, `2 ve üzeri`) tercih et.
- Varyantlar kendi URL, başlık/varyant değeri, fiyat, stok durumu ve kimliğini korur; en ucuz varyantın fiyatı kardeşlere kopyalanmaz.
- Eksik ürün, boş arama, mevcut olmayan beden ve olağan stok bitişi işletim hatası değildir. CAPTCHA, HTTP hatası, geçersiz işaretleme, zaman aşımı ve ayrıştırma hatası işletim hatasıdır.
- Başarısız okumadan sonra eski fiyat yayımlama. Stok/yok tablosu bir ürünü yalnız sağlayıcı onu açıkça mevcut değil olarak tanıdıysa tutar.
- Amazon depo etiketi, ikinci el kanıtı ile Amazon Warehouse/`Amazon Depo` satıcı işareti ister; yalnız arama sayfası türü yetmez. Aynı ASIN'in yeni ve ikinci el teklifleri ayrı satırdır.
- Amazon arama ayrıştırması `All Departments içindeki sonuçlar gösteriliyor` başlığından önce durur; altındakini yok sayar.
- Çalışacağı yerde sına (proje sahibi 2026-11-02): Hermes Pi'de bağımsız çalışır; bir sitenin, uç noktanın veya kupon API'sinin ilk ve sonraki bütün okuma testleri Hermes üzerinden Pi'de (kendi kodu, oturumu, ağı, kütüphaneleriyle) yapılır. Yalnız tarayıcıda, Mac'te veya Hermes'in kullanmadığı araçla çalışan okuma kanıt değildir; çalışıyor diye bildirilmez, sağlayıcı tasarımına temel olmaz.
- Arama adı eşleşmesi sözcük torbası değil ifade eşleşmesidir. Hariç terimler virgülle ayrılmış VEYA filtreleridir.

## Kabul

- Kapsamdaki sağlayıcı ve diğer sağlayıcıların testleri geçer; `sh tools/check.sh` geçer.

## Durma koşulu

- Bir site düzeltmesi başka sitenin ayrıştırıcısını veya fiyat anlamını değiştirecekse dur ve sağlayıcıları ayır. Pi dışında yapılmış bir okuma kanıt sayılmaz.
