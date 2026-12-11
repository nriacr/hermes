# Değişiklik, yayın ve kurulum akışı

## Önkoşul

- Geliştirme, test, sürüm, yayın veya Pi kurulumu istenmişse oku. Yalnız analiz isteği kurulum yetkisi vermez. Ortak işlem kilidi: [Alfred tarifleri](https://github.com/nriacr/alfred/blob/main/tarifler/dizin.md).
- **Açık yetki (Nuri, 2026-11-02):** Nuri'nin açıkça istediği geliştirme ve hata düzeltmelerinde ajan tanı kodu, test amaçlı ara sürüm ve yeni özellikleri hazırlama, test etme, GitHub main'e yayımlama, Pi'ye kurma ve canlı doğrulama yetkisine sahiptir; gerekli Hermes yeniden başlatmaları dahildir ve aynı iş kapsamında her kurulumda yeniden onay istenmez. Yedek, kaynak eşitliği, test ve kullanıcı verisi korumaları geçerlidir; veri silme ve yedekten geri yükleme ayrı açık yetki ister. Gerçek site okuma testleri Pi'de Hermes üzerinden yapılır. Bu yetki platformun erişim ve onay kararlarını geçersiz kılmaz.

## Adımlar

1. Uygulamayı ve ilgili testleri incele; çalışma kopyasını ve `ha-addon/config.yaml` sürümünü doğrula.
2. Ayrıştırıcı veya iş kuralı hatası için önce regresyon testi ekle; en küçük tutarlı mimari değişikliği yap, eski mantığı kaldır.
3. Yinelerken odaklı testleri (`python -m unittest`) çalıştır; yayından önce `sh tools/check.sh` geçmeli.
4. Ayrı konu çalışma kopyasında çalış; güncel origin/main üzerine, başkasının işini ezmeden birleştir; commit'e yalnız kendi konunu koy.
5. Çok adımlı yayın/kurulum işlemini tek `bin/ha-exclusive` altında yap (kurucu ve geri alma betikleri kilidi kendisi alır). Çalışma zamanı sürümünü `bin/ha-version --repo KOPYA --change patch` ile ayır; ayrılmış numarayı yeniden kullanma. Her çalışma zamanı sürümünde `ha-addon/CHANGELOG.md` kısaca güncellenir. Belge/araç değişikliği sürüm artırmaz.
6. Yayın koordinatörü kaldırıldı (14 Ekim 2026): Codex, Claude ve yetkili ajanlar kendi değişikliklerini mevcut insan talimatıyla yayımlar, kurar ve doğrular; sohbet kimliği, `HA_RELEASE_OPERATOR` veya kuyruk onayı gerekmez.
7. `.githooks/pre-push` kancasını koru (gerçek erişim/workflow denetimi; sohbet sahipliği yok). Gerçek erişim retini aşma, kimlik bilgisi yazdırma. Kurulum testleri, günlük yedek doğrulaması, tam kurulu sürümü, çalışma sağlığını ve davranışa özgü canlı doğrulamayı korur.
8. İş sonunda yalnız ilgili `changelogs/durum.md` satırlarını güncelle ([kayıt kuralları](kredi-ve-kayit.md)); yapılmayan test/kurulumu yapıldı diye yazma.

**Yedek:** kural tek yerde, [Alfred yedek ve kullanıcı verisi tarifi](https://github.com/nriacr/alfred/blob/main/tarifler/yedek-ve-kullanici-verisi.md) (HA'nın günlük tam yedeği yeterli; ek adlandırılmış yedek koşulu orada). `tools/install_rpi.sh` kirli çalışma ağacında, HEAD `origin/main` değilse veya Hermes'i kapsayan en yeni kullanılabilir yedek 36 saatten (`HERMES_BACKUP_MAX_AGE_HOURS`) eskiyse başlamaz.

**Geri alma:** kötü sürümden dönüş kod geri almasıdır: `sh tools/prepare_code_rollback.sh <iyi-commit>` önceki kodu yeni patch sürümü olarak `bin/ha-exclusive` altında hazırlar (yalnız commit; push ve `tools/install_rpi.sh` sonra). `tools/rollback_rpi.sh` Hermes `/data` verisini yedekten geri yükler; yalnız Nuri'nin açık onayı ve `HERMES_CONFIRM_DATA_RESTORE=evet` ile çalışır.

## Kabul

- Bildirilen davranış kökünden düzelmiş ve regresyon testiyle kapsanmış; diğer sağlayıcıların testleri geçiyor; `sh tools/check.sh` geçiyor.
- Ingress/genel/mobil eşitliği korunmuş; sır veya çalışma durumu commit'lenmemiş.
- Çalışma zamanı değişikliğinde sürüm artmış, GitHub'a yayımlanmış, Pi'de kurulu sürüm ve durum doğrulanmış; ilgili `durum.md` kaydı yazılmış.

## Durma koşulu

- Çalışma kopyası kirliyse, HEAD `origin/main` değilse veya yedek 36 saatten eskiyse kurulumu başlatma; atlatma. Yapılandırma kontrolü başarısızsa yeniden başlatma. Emin değilsen dur ve Nuri'ye sor. Veri geri yükleme ayrı açık insan yetkisi ister.
