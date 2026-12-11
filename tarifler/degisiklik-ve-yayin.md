# Değişiklik, yayın ve kurulum akışı

## Önkoşul

- Geliştirme, test, sürüm, yayın veya Pi kurulumu istenmişse oku. Yalnız analiz isteği kurulum yetkisi vermez. Ortak işlem kilidi: [Alfred tarifleri](https://github.com/nriacr/alfred/blob/main/tarifler/dizin.md).
- **Açık yetki (proje sahibi, 2026-11-02):** proje sahibinin açıkça istediği geliştirme ve hata düzeltmelerinde ajan tanı kodu, test amaçlı ara sürüm ve yeni özellikleri hazırlama, test etme, GitHub main'e yayımlama, Pi'ye kurma ve canlı doğrulama yetkisine sahiptir; gerekli Hermes yeniden başlatmaları dahildir ve aynı iş kapsamında her kurulumda yeniden onay istenmez. Yedek, kaynak eşitliği, test ve kullanıcı verisi korumaları geçerlidir; veri silme ve yedekten geri yükleme ayrı açık yetki ister. Gerçek site okuma testleri Pi'de Hermes üzerinden yapılır. Bu yetki platformun erişim ve onay kararlarını geçersiz kılmaz.

## Adımlar

1. Uygulamayı ve ilgili testleri incele; çalışma kopyasını ve `ha-addon/config.yaml` sürümünü doğrula.
2. Ayrıştırıcı veya iş kuralı hatası için önce regresyon testi ekle; en küçük tutarlı mimari değişikliği yap, eski mantığı kaldır.
3. Yinelerken odaklı testleri (`python -m unittest`) çalıştır; yayından önce `sh tools/check.sh` geçmeli.
4. Ayrı konu çalışma kopyasında çalış; commit'e yalnız kendi konunu koy; başkasının işini ezme.
5. **Yayın sırası** (çok adımlı işlemin tamamı tek `bin/ha-exclusive` altında; kurucu ve geri alma betikleri kilidi kendileri alır):
   1. `bin/ha-version --repo KOPYA --change patch` ile çalışma zamanı sürümünü ayır (ayrılmış numara yeniden kullanılmaz); `ha-addon/config.yaml` ve kısa `ha-addon/CHANGELOG.md` kaydını güncelle. Belge/araç değişikliği sürüm artırmaz.
   2. Commit et, güncel `origin/main` ile birleştir, `sh tools/check.sh` çalıştır.
   3. Son `git pull`, ardından `git push` (`.githooks/pre-push` gerçek erişim/workflow denetimidir; sohbet sahipliği yok; erişim retini aşma, kimlik bilgisi yazdırma).
   4. `sh tools/install_rpi.sh` çalıştır: testleri, yedek doğrulamasını, yapılandırma kontrolünü, tam kurulu sürümü ve çalışma sağlığını doğrular.
   5. Davranışa özgü canlı doğrulamayı yap; ilgili `changelogs/durum.md` satırlarını güncelle ([kayıt kuralları](kredi-ve-kayit.md)). Yapılmayan test veya kurulumu yapıldı diye yazma.
6. Yayın koordinatörü kaldırıldı (14 Ekim 2026): yetkili ajanlar kendi değişikliklerini mevcut insan talimatıyla yayımlar; sohbet kimliği, `HA_RELEASE_OPERATOR` veya kuyruk onayı gerekmez.

**Yedek ve geri alma:** politika tek yerde, [Alfred yedek ve kullanıcı verisi tarifi](https://github.com/nriacr/alfred/blob/main/tarifler/yedek-ve-kullanici-verisi.md#hermes-kurulum-ve-geri-alma). Kod geri alma komutu: `sh tools/prepare_code_rollback.sh <iyi-commit>`; `tools/rollback_rpi.sh` veri geri yükler, yalnız açık onayla.

## Kabul

- Bildirilen davranış kökünden düzelmiş ve regresyon testiyle kapsanmış; diğer sağlayıcıların testleri geçiyor; `sh tools/check.sh` geçiyor.
- Ingress/genel/mobil eşitliği korunmuş; sır veya çalışma durumu commit'lenmemiş.
- Çalışma zamanı değişikliğinde sürüm artmış, GitHub'a yayımlanmış, Pi'de kurulu sürüm ve durum doğrulanmış; ilgili `durum.md` kaydı yazılmış.

## Durma koşulu

- Çalışma kopyası kirliyse, HEAD `origin/main` değilse veya yedek 36 saatten eskiyse kurulumu başlatma; atlatma. Yapılandırma kontrolü başarısızsa yeniden başlatma. Emin değilsen dur ve proje sahibine sor. Veri geri yükleme ayrı açık insan yetkisi ister.
