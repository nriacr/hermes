# Arayüz ve kullanıcı deneyimi sözleşmesi

## Önkoşul

- Panel, ayar sayfası, mobil görünüm veya kullanıcıya görünen metin değişirken oku. Arayüz kararları: [docs/arayuz-kararlari.md](../docs/arayuz-kararlari.md).

## Adımlar

- Ingress, genel masaüstü ve genel mobil aynı işlevi sunar. Yerleşim ekran boyutuna uyabilir; eylemler ve veri aynı davranır.
- Ortak çizici ve işleyicileri kullan; ingress ile genel erişim için aynı sayfanın bağımsız kopyalarını tutma.
- Görsel dil koyu kömür/gri, yüksek karşıtlıklı metin ve ayırt edilebilir yumuşak sağlayıcı vurgularıdır; mavi ağırlıklı tema geri gelmez.
- Kullanıcıya görünen Türkçe doğru karakter ve dilbilgisiyle yazılır.
- Fiyatlar tam lira gösterilir: `1.500 TL`. Ayrıştırıcılar kuruşu içeride tutabilir; arayüz kuruşsuz gösterir.
- Mobil ürün kartları kompakt ve okunur kalır; bilgiyi kaybetmeden fazla dikey alandan kaçın.
- Yıkıcı eylem onay ister. Ayar değişiklikleri kayıt/yeniden başlatma durumunu açıkça gösterir ve Hermes hazır olunca kullanılabilir sayfaya döner.
- Hedefin üstündeki çok sonuçlu/varyantlı satırlar izleme adı altında kapalı durur; fırsat satırları hemen görünür. Aynı URL tekrarları kaldırılır; yeni ve depo teklifleri ayrı kalır.

## Kabul

- Ingress, genel masaüstü ve genel mobil aynı işlevi gösterir; Türkçe metin doğru karakterlerle yazılmıştır; yıkıcı eylem onay ister.

## Durma koşulu

- İki yüzey için ayrı kopya gerekiyorsa dur; ortak çizici ve işleyici kullan. Mavi ağırlıklı tema geri getirilmez.
