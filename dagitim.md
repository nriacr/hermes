# Hermes erişim, kurulum ve geri alma

## Ön koşullar

- Özel `nriacr/hermes` erişimi, Alfred yerel ağı ve izinli Mac SSH/HA erişimi. Kanonik [Alfred yayın akışı](https://github.com/nriacr/alfred/blob/main/tarifler/dizin.md) ve [depo erişim denetimi](docs/yayin-erisimi.md).
- Ayrı `konu/` kopyası ve güncel `origin/main`. Kurulum aracı temiz ağaç, tam `HEAD == origin/main` ve 36 saat içinde Hermes’i kapsayan yedek ister. [Kurucu](tools/install_rpi.sh) ve kod geri alma aracı Alfred yolunu ortak Git dizininin iki üstünden hesaplar. Standart düzen `Alfred/hermes-work/.git` ve konu worktree’leridir. Ayrı bir kök klonu aynı yolu sağlamıyorsa önce kanonik düzeni doğrula. `HA_SSH_HELPER` yalnız SSH yardımcı yolunu değiştirir.
- Python ve test gereksinimleri için [requirements-dev.txt](requirements-dev.txt), ARM64 derleme ve kilitli runtime bağımlılıkları için [Dockerfile](ha-addon/Dockerfile) ve [requirements.txt](ha-addon/app/requirements.txt). Uygulama mağazası imajı HAOS Supervisor üzerinde üretir.

## Onaylı runtime yayını ve geri alma

Yayın ve kurulum adımları, geri alma ve kapılar tek yerde tanımlıdır: [değişiklik ve yayın tarifi](tarifler/degisiklik-ve-yayin.md). Bu dosya yalnız önkoşulları gösterir; adımları burada tekrarlama.

- Tarayıcı köprüsü ve modem, Alfred deposunda ayrı yayınlanır. Hermes kurulumundan bağımsız yedek ve doğrulama gerekir. [Alfred yayın kılavuzu](https://github.com/nriacr/alfred/blob/main/dagitim.md).
