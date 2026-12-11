# Hermes çalışma sözleşmesi

Ortak çalışma tercihleri: [Alfred hafıza dizini](https://github.com/nriacr/alfred/blob/main/hafiza/dizin.md). Kişisel tercih bu depoya yazılmaz.

Hermes, ürün, arama, beden, stok ve Telegram anahtar kelimelerini izleyen bir Home Assistant eklentisidir. Kanonik depo `nriacr/hermes`; Home Assistant güncellemeleri buradan kurar. Bu dosya kısa girişidir; yordamlar [tarifler dizinindedir](tarifler/dizin.md). Yapı ve site davranışı: [docs/mimari.md](docs/mimari.md). Başlangıç ve kullanım özeti: [README](README.md); kayıt şablonu [changelogs/sablon.md](changelogs/sablon.md); eklenti mağaza sayfası [ha-addon/README.md](ha-addon/README.md).

## Temel kurallar

- Her işte iki kesin kural: modülerlik ve kompaktlık. [Kural](https://github.com/nriacr/alfred/blob/main/hafiza/moduler-ve-kompakt.md).
- Çalışma klasörleri ve iş akıbeti: [Alfred kuralı](https://github.com/nriacr/alfred/blob/main/tarifler/calisma-alanlari-ve-is-kaydi.md).
- Kullanıcı teknik değildir: işi uçtan uca tamamla, sonucu sade Türkçe anlat. Kısa ve sonuç öncelikli yaz.
- Her site kendi sağlayıcısında yaşar; bir site düzeltmesi başka sitenin ayrıştırıcısını veya fiyat anlamını değiştirmez. Yama, ikinci uygulama veya eski model geri getirilmez. [Sağlayıcı ve mimari](tarifler/saglayici-ve-mimari.md).
- Sır, `/data/options.json`, Telegram oturumu, jeton veya kimliği doğrulanmış sayfa depoya girmez. Veri silme, sıfırlama ve yedekten geri yükleme ayrı açık insan yetkisi ister. [Veri ve yapılandırma](tarifler/veri-ve-yapilandirma.md).
- Genel arayüzler (eklenti adı, portlar, `/health`, sensör ve olay adları, seçenek anahtarları) açık geçiş onayı olmadan değişmez. [Home Assistant uyumluluğu](tarifler/ha-uyumlulugu.md).
- Ingress, genel masaüstü ve mobil aynı işlevi gösterir. [Arayüz](tarifler/arayuz.md).
- Gerçek site okuma testleri Hermes üzerinden Pi'de yapılır; Mac veya tarayıcıdaki okuma kanıt sayılmaz.
- Yedek, işlem kilidi, kaynak eşitliği (HEAD == origin/main) ve yapılandırma kapıları geçmeden kurulum yapılmaz; emin değilsen dur ve proje sahibine sor. Yalnız analiz isteği kurulum yetkisi vermez. Geliştirme, yayın ve kurulum için [değişiklik ve yayın tarifi](tarifler/degisiklik-ve-yayin.md); yayından önce `sh tools/check.sh` geçmelidir.
- Kredi verimliliği önceliklidir; her iş için ayrı rapor açma, tek kayıt dosyası [changelogs/durum.md](changelogs/durum.md). [Kredi ve kayıt](tarifler/kredi-ve-kayit.md).

## Devralma

- Kök [mimari](mimari.md), [durum](changelogs/durum.md), [kararlar](kararlar.md), [kurulum](dagitim.md) ve [sürüm dizini](degisiklik-gecmisi.md) kaynak ve canlı kanıta yönlendirir. Site ve arayüz davranışları için ayrıntılı sözleşmeler geçerlidir.
- Bir belge devri çalışma zamanı değişikliği, site sorgusu, sepet eylemi veya kullanıcı verisi aktarımı yetkisi vermez. Başka depolar için kendi AGENTS ve yayın kuralları kullanılır.
