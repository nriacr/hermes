# Hermes erişim, kurulum ve geri alma

## Ön koşullar

- Özel `nriacr/hermes` erişimi, Alfred yerel ağı ve izinli Mac SSH/HA erişimi. Kanonik [Alfred yayın akışı](https://github.com/nriacr/alfred/blob/main/docs/YAYIN_AKISI.md) ve [depo erişim denetimi](docs/RELEASE_ACCESS.md).
- Ayrı `konu/` kopyası ve güncel `origin/main`. Kurulum aracı temiz ağaç, tam `HEAD == origin/main` ve 36 saat içinde Hermes’i kapsayan yedek ister. [Kurucu](tools/install_rpi.sh) ve kod geri alma aracı Alfred yolunu ortak Git dizininin iki üstünden hesaplar. Standart düzen `Alfred/hermes-work/.git` ve konu worktree’leridir. Ayrı bir kök klonu aynı yolu sağlamıyorsa önce kanonik düzeni doğrula. `HA_SSH_HELPER` yalnız SSH yardımcı yolunu değiştirir.
- Python ve test gereksinimleri için [requirements-dev.txt](requirements-dev.txt), ARM64 derleme ve kilitli runtime bağımlılıkları için [Dockerfile](ha-addon/Dockerfile) ve [requirements.txt](ha-addon/app/requirements.txt). Uygulama mağazası imajı HAOS Supervisor üzerinde üretir.

## Onaylı runtime yayını

1. Hedef davranış testi ve `sh tools/check.sh` çalıştır. Bir site için sentetik regresyonu ve Hermes/Pi gerçek okuma kanıtını ayrı kaydet.
2. Çok adımlı işlem için Alfred’in `bin/ha-exclusive` kilidini al. `bin/ha-version --repo <çalışma-kopyası> --change patch` ile runtime sürümü ayır. `ha-addon/config.yaml`, runtime sürümü ve [uygulama changelog’u](ha-addon/CHANGELOG.md) tutarlı olsun. Yalnız belge değişikliğinde sürüm ayırma.
3. Kendi değişikliğini commit et, güncel GitHub main ile birleştir, son pull ve push yap. [Pre-push kancası](.githooks/pre-push) gerçek GitHub/workflow erişimini denetler. Ret durumunda izinleri gevşetme.
4. `sh tools/install_rpi.sh` çalıştır. Betik kendi başına da kilidi alır. Kaynak, yedek, HA kontrolü, sürüm ve sağlık doğrulaması yükleme kapısıdır.
5. Kurulu sürüm, `/health` ve istenen gerçek davranışı doğrula. Örneğin sağlayıcı logundaki yeni okuma, ilgili panel durumu ve gerçekten yetkiliyse teslim/trace. Herhangi bir gizli ayarı, fiyat geçmişi verisini veya Telegram oturumunu tanı çıktısına yazma. Sonucu [durum listesine](changelogs/DURUM.md) ekle.

## Geri alma

- Kod için `sh tools/prepare_code_rollback.sh <iyi-commit>`. Önceki uygulama kodunu yeni patch olarak hazırlar. Push ve `sh tools/install_rpi.sh` ardından canlı sağlık ve hedef davranış doğrulanır. SQLite, JSON, kartlar ve bildirim belleğini koru.
- `sh tools/rollback_rpi.sh` Hermes verisini de geri yükler. Yedek tarihinden sonraki bilgi kaybı olabilir. Kullanıcının ayrı açık restore yetkisi ve belgelenmiş onay değişkeni gerekir. [Geliştirme sözleşmesi](AGENTS.md#change-workflow).
- Tarayıcı köprüsü ve modem, Alfred deposunda ayrı yayınlanır. Hermes kurulumundan bağımsız yedek ve doğrulama gerekir. [Alfred yayın kılavuzu](https://github.com/nriacr/alfred/blob/main/DEPLOYMENT.md).
