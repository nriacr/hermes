# Home Assistant uyumluluğu

## Önkoşul

- Eklenti ayarı, port, Supervisor erişimi, sağlık yolu, sensör veya olay adı değişiyorsa oku.

## Adımlar

- Açık geçiş onayı olmadan eklenti slug'ı `hermes`, ingress portu `8099`, genel port `8100` ve `/health` yolu korunur.
- `hassio_api: true` korunur: ayar yazma ve yeniden başlatma, eklentinin kendi `/addons/self/...` uç noktası üzerinden Supervisor erişimine dayanır (`hassio_role: manager` 4.2.5'te kaldırıldı; çalışmazsa onu ve 4.2.4'ün slug tabanlı yolunu geri getir). `homeassistant_api: true`, Hermes sensörlerini ve `hermes_firsat` olayını yayımlar; adları kullanıcı otomasyonlarının genel arayüzüdür.
- Her site kendi sıralı kuyruğunda okur; bir site içinde paralel istek ekleme. Ortak tur durumu yalnız izleme kilidi altında değişir.
- Kapsayıcı tek süreçtir (`python -m hermes`): izleme döngüsü ana iş parçacığında; ingress (8099), genel (8100) sunucular ve Telegram ayrı iş parçacıklarında. Tek koordinatör bağımsız site turlarını ve tek kalıcı bildirim tüketicisini zamanlar. Ortak durum, teslim onayı dahil, izleme kilidi altında değişir. Panel sıfırlamaları etkin turlar arasındaki bir bariyerde kuyruğa alınır.
- `/health` izlemeyi bildirir: döngü durduysa veya tur takıldıysa başarısız olur ve Supervisor bekçisi Hermes'i yeniden başlatır. Geçersiz ayarda panel açık kalır (sağlık ok) ve hatayı gösterir.
- Kalıcı çalışma verisi `/data` altında, kod `/app` altında durur.
- Genel paneli jeton yolu ve kullanıcının ters vekil/tünel denetimi olmadan açma.

## Kabul

- Eklenti adı `hermes`, portlar 8099/8100 ve `/health` korunur; sensör ve `hermes_firsat` olayı adları değişmez.

## Durma koşulu

- Açık bir geçiş onayı olmadan bu genel arayüzler değiştirilmez. Halka açık panel jetonsuz ve kullanıcının ters vekil/tünel denetimi olmadan açılmaz.
