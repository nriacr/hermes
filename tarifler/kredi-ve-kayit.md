# Kredi verimliliği ve ortak iş kaydı

## Önkoşul

- Her işin başında ve sonunda oku. Kayıt dosyası `changelogs/durum.md`, şablon `changelogs/sablon.md`.

## Adımlar

- Kredi/token verimliliği iki agent için de öncelikli kuraldır. Yeterli doğruluğu
  sağlayan en kısa yolu kullan; gereksiz araç çağrısı, tekrar okuma, uzun çıktı,
  ayrı rapor ve sonucu değişmeyecek test tekrarından kaçın. Güvenlik, yedek,
  gerekli test ve canlı doğrulamayı atlamak verimlilik sayılmaz.
- Her iş için yeni rapor dosyası açma. Her depoda tek changelogs/durum.md tutulur:
  yapılanlar, planlananlar, yapılamayanlar/engeller ve son kontroller. İş sonunda
  ilgili satırları güncelle; iş yarıda kalırsa sonraki somut adımı bırak.
- Kısa kayıt: tarih, Agent, ne değişti, gerçek test sonucu, yayın/kurulum durumu;
  canlı değişiklikte gerekli yedek/geri alma bilgisi. Yapılmayana yapıldı deme;
  engelin nedenini ve varsa gereken insan kararını açıkça belirt.
- Mevcut maddeyi güncelle; aynı bilgiyi ayrı dosyalara veya uzun anlatımlara
  çoğaltma. Geçmiş ayrıntı Git'te kalır; liste sınırsız günlük haline getirilmez.
  Başka agentın maddesini kaybetme; son pull ile eşzamanlı değişiklikleri birleştir.
- Eski changeloglar korunur, rutin olarak topluca okunmaz/yazılmaz. Ayrı ayrıntılı
  rapor yalnız kullanıcı açıkça istediğinde hazırlanır; şablon sablon.md'dir.
  Runtime sürümünün zorunlu CHANGELOG kaydı kısa tutulur; ikinci iş raporu üretilmez.
- Sohbette kısa ilerleme/sonuç ve önemli engel bilgisi yeterlidir. Ortak liste ve
  konuyla ilgili kaynakları hedefli oku; güncel kanıtı değişmedikçe yeniden üretme.

## Kabul

- İlgili madde güncellendi; yapılmayan iş yapıldı diye yazılmadı; başka agentın maddesi kaybolmadı.

## Durma koşulu

- Eşzamanlı liste değişikliğini kayıpsız birleştiremiyorsan dur ve çelişkiyi bildir.
