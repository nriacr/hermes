# Hermes proje durumu

**09 Aralık 2026 TSİ.** GitHub `main` temeli `900e0ee`, manifest ve çalışma zamanı kaynak sürümü 4.45.3. Aynı gün Supervisor `769724e3_hermes` için 4.45.3 ve `started` döndürdü. Tarayıcı 0.2.5 `started`. Bu belgeler sırasında tarama, sepet işlemi, bildirim, public oturum veya fiyat/veri karşılaştırma testi çalıştırılmadı.

## Son tamamlananlar

- 4.45.3, 4.45.2’deki Amazon çerez koruması denemesini geri aldı. Önceki deneme engel sonrası ilk CAPTCHA’yı çözmedi. Gerekçe ve davranış [sürüm notlarında](ha-addon/CHANGELOG.md).
- 4.45.0 standart arama kartlarına 3 dk ekledi. TOGG aralıkları ayrıdır. Kurulum kaydında 858 test ve sağlıklı tarama var. O oturumdaki son HA WebSocket ölçümü tamamlanmadı.
- 4.44.1–4.44.3, eski takip uyarılarını kart kimliğiyle eşledi, fiyat hareketlerinde yüzde ve kayan medyan hesabı getirdi, sessiz kart tercihini Supervisor şemasında kalıcılaştırdı. Bu sürümlerin geçmiş canlı kontrolleri [ortak kayıtta](changelogs/durum.md).

## Açık işler ve sınırlar

- Amazon bot koruması ve site HTML değişiklikleri dış bağımlılıktır. 4.45.3 sürümünün çalışıyor olması yeni Amazon okumasını veya CAPTCHA’nın tamamen kalktığını kanıtlamaz. Bir olay tekrarında önce Pi’deki hata türü, kart, log ve tarih karşılaştırılır.
- Trendyol, Hepsiburada, TOGG ve diğer sağlayıcıların gerçek fiyat/variant, panelin public erişimi ve Pushover/Telegram teslimi bu devirde yeniden sınanmadı. Bir sonraki sağlayıcı işi gerçek siteyi Hermes’in Pi üzerindeki olağan yolu ile doğrular.
- HA yedeğinin 9 Aralık 05.31 TSİ `06956025` kaydı Hermes ve Hermes Tarayıcıyı kapsıyordu. Yeni kurulumda günlük kapsam ve yaş tekrar denetlenir. İstatistik ya da bildirim durumu temizliği ayrı yetki ister.
- `hermes-work` kanonik Mac kopyasıdır. Eski Hermes konu kopyaları ve aynı origin’li önceki geliştirme klasörleri çakışan taslaklar taşıyabilir. Kaynak `main`, eski çalışma kopyasını otomatik güncelleme veya üzerine yazma gerekçesi değildir.

İşin güncel kaynağı [ortak durum](changelogs/durum.md), sürümlerin kaynağı [uygulama changelog’u](ha-addon/CHANGELOG.md). Erişilebilen “Hermes” ve ilgili takip sohbetleri kaynak ve tarihli sürüm kaydına karşı kontrol edildi.
