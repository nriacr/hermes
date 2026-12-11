# Hermes Tarayıcı

Yerel Home Assistant uygulaması: gerçek, ekranlı Chromium Raspberry Pi üzerinde
çalışır. Home Assistant ingress oturumundan noVNC ile erişilir; host üzerinde
VNC, web veya hata ayıklama portu açılmaz. Tarayıcıya yönelik yerel kumanda
yalnız kendi kapsayıcısı içinde çalışır; ağ üzerinden tıklama veya tuş komutu
kabul etmez. Amazon girişi kullanıcı tarafından
tarayıcıda yapılır. Profil `/data/browser/profile` altında kalıcıdır ve yalnız
tarayıcı kullanıcısının erişimine açıktır. Uygulama yedekleri oturum içerebilir;
profil ve yedekler kaynak depoya eklenmemelidir.

0.2.0: giriş oturumu Chromium içinde kalır; Hermes için sınırlı Amazon sepet
istekleri kapsayıcı ağı içinde 8098 üzerinden taşınır. Bu port hosta açılmaz.
Köprü her başlangıçta yeni anahtar üretir (/share/hermes-cart/bridge.json, 0600);
kimlik bilgisi, oturum çerezi veya girişli HTML loglara/Git'e yazılmaz.
Yalnız Amazon ürün/ikinci el listesi/sepet okuma ve sepete ekleme adresleri kabul
edilir. Ödeme/sipariş/silme ve birden fazla adet parametreleri reddedilir.
Chromium hata ayıklama yalnız loopback üzerindedir; dışarı açılmaz.
Eski checkout_preview/empty_cart işçisi çalışmaz. Bu sürüm tek başına otomatik
sepet başlatmaz; Hermes'teki kart seçimi ve doğrulanmış fırsat gerekir.

Kurulum ve güncelleme: sürümü `config.yaml`'da artır, commit ve main'e it, `sh tools/install_tarayici.sh` (Alfred'in ortak kurucusu: yedek, test, `/local_apps/hermes_browser`, `ha store reload`, kur/güncelle, başlat). Eklenti adı `local_hermes_browser` kalır; profil verisi korunur. Ayrı yerel eklentidir, Hermes uygulamasından bağımsız sürümlenir. Home Assistant uygulama sayfasından Web Arayüzünü Aç düğmesiyle giriş yapın.

Kaynaklar: Home Assistant ingress belgeleri
https://developers.home-assistant.io/docs/apps/presentation/
ve noVNC https://novnc.com/noVNC/ .
