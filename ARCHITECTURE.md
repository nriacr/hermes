# Hermes mimarisi

Hermes tek Supervisor uygulaması ve tek Python sürecidir. Ayrıntılı modül ve sağlayıcı sözleşmesi [mimari kayıtta](docs/ARCHITECTURE.md), geliştirme kuralları [AGENTS.md](AGENTS.md) içinde.

| Katman | Kaynak ve görev |
|---|---|
| Giriş ve yapılandırma | [ha-addon/config.yaml](ha-addon/config.yaml), [Dockerfile](ha-addon/Dockerfile), [run.sh](ha-addon/run.sh), `app.py`, `config.py`, `supervisor.py`. Python 3.12, Supervisor uygulama seçenekleri ve tek `python -m hermes` süreci. |
| Tarama planı | [monitor/](ha-addon/app/hermes/monitor/). Ana döngü ve komut bariyeri `runner.py`, dönem ve değerlendirme `cycle.py`/`results.py`, zamanlama, gecikme, anlık tablo ve arıza takibi ayrı modüller. Site sıraları kendi içinde seri, ortak durum kilitli. |
| Site sağlayıcıları | [providers/](ha-addon/app/hermes/providers/). Ortak arayüz `base.py`, kayıt `registry.py`, HTTP `http.py`. Amazon ve Hepsiburada ayrı paket, diğer siteler kendi modülü. Siteye özel kural ortak monitöre taşınmaz. |
| Kalıcılık | [database.py](ha-addon/app/hermes/database.py), [storage.py](ha-addon/app/hermes/storage.py), [history.py](ha-addon/app/hermes/history.py). `/data/hermes.db` SQLite ana kaynaktır. `/data/state.json` uyumlu dışa aktarım olarak kalır. Gözlemler, kalıcı işler, olaylar ve gönderim niyeti korunur. |
| Gönderim ve dış entegrasyon | [delivery.py](ha-addon/app/hermes/delivery.py), [notifier.py](ha-addon/app/hermes/notifier.py), [telegram/](ha-addon/app/hermes/telegram/), [homeassistant.py](ha-addon/app/hermes/homeassistant.py). Pushover, Telegram dinleme/hızlı ekleme ve HA sensörleri/`hermes_firsat` olayı. Teslim onayı ve yeniden deneme kalıcı iş kuyruğuna bağlıdır. |
| Panel ve sağlık | [web/](ha-addon/app/hermes/web/). Tek yönlendirici, 8099 HA ingress ve 8100 yetkilendirilmiş public panel, `/health` monitör/watchdog durumu. PIN/oturum ve public yol sözleşmesi korunur. |
| Ölçüm | [diagnostics.py](ha-addon/app/hermes/diagnostics.py), [traffic.py](ha-addon/app/hermes/traffic.py), [writestats.py](ha-addon/app/hermes/writestats.py), [pricestats.py](ha-addon/app/hermes/pricestats.py). Sağlayıcı hatası, modem kesintisi, yazım ve istatistik kanıtı ayrılır. |

Desteklenen sağlayıcıları `registry.py` üzerinden bul. Amazon Depo, Hepsiburada kampanyası, IKEA mağaza durumu, moda sitelerinin beden seçimi ve TOGG gece modu aynı semantiğe sahip değildir. Varyant, fiyat, stok ve satıcı kimlikleri korunur. Ayrıntılı fiyat/tespit kuralları [sağlayıcı bölümlerinde](docs/ARCHITECTURE.md#8-sites).

## Alfred ile bağlantı

- HA `homeassistant_api` durum ve olay yayınında, `hassio_api` Supervisor kendi uygulama ayarları ve yeniden başlatmada kullanılır. [HA uyumluluğu](AGENTS.md#home-assistant-compatibility).
- [H162 modem](https://github.com/nriacr/alfred/tree/main/deploy/custom_components/h162_modem) erişim kesintisi kanıtı sağlar. Doğrulanmış yerel kesinti, sağlayıcı hatası ve TOGG planlı gece durumu farklı kayıtlardır.
- [Hermes Tarayıcı](https://github.com/nriacr/alfred/tree/main/deploy/addons/hermes_browser), yalnız yetkili Amazon okuma/sepete ekleme köprüsüdür. Kullanıcı tarayıcıda giriş yapar. Ödeme ve sipariş yoktur. Vadee finans verisine ve Alfred AI pilotuna Hermes’in mevcut üretim bağımlılığı yoktur.
- Uygulama Pi’nin CPU, RAM, SSD ve bağlantısını diğer HA işlevleriyle paylaşır. Tek site kuyruğu, önbellek ve yazma azaltma kuralları kapasite ve tutarlılık içindir. Gerçek Pi üzerinde profiler ve tanılama kullan. [Alfred altyapısı](https://github.com/nriacr/alfred/blob/main/ARCHITECTURE.md).
