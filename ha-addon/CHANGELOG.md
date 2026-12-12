# Değişiklik günlüğü

## 4.49.6

- Amazon tarama gecikmeleri giderildi: seçilmeyen varyantların sayfa önbelleği 6 saate çıkarıldı, 5 dk+ kartların `%80` pencerede tıkanması önlendi (`%95`), proaktif fren eşiği `%80`e çekilip yumuşatıldı ve tek sayfalık 1 dk kartların tarama turu beklemesi kaldırıldı.

## 4.49.5

- Amazon dinamik hız ve proaktif frenleme kontrolü: 35 dakikalık pencere doldukça (`%65–%100`) engele çarpmadan önce kademeli fren uygulanır; engel sonrası pencere sınırı sürekli AIMD (`90–260`) ile uyarlanır ve hız kademesi daha yumuşak (`1,5×`, 15 dk) adımlanır.
- Düşük tarama süreli (`1 dk`, `3 dk`) Amazon kartları baskı altında hem pencere kotasında hem bekleme/aralık frenlemesinde yavaş kartlara göre önceliklendirilir.
- Mola sonrası boş/okunamayan sayfa hatalarının site koruma sayacını sıfırlaması ve bekleme merdivenini bozması giderildi.

## 4.49.4

- Amazon oturum çerezleri boşken yeni oturum ürün sayfasından önce ana sayfayı (`https://www.amazon.com.tr/`) açarak ziyaretçi çerezi alır.

## 4.49.3

- Amazon `IPv6 ↔ IPv4` geçişinde oturum parametresinin yanlış yere verilmesinden kaynaklanan okuma hatası giderildi ve gerçek oturum imzasını doğrulayan test eklendi.

## 4.49.2

- Amazon 35 dakikalık istek penceresi tavanı ölçülen blok eşiğinin altına çekildi (`240/250`, taban `180`).
- Amazon bloklarında otomatik `IPv6 ↔ IPv4` çıkış IP ailesi geçişi eklendi: temiz IP ailesi ile 60 sn sonra yeniden deneme yapılır; iki IP ailesi de engelliyse normal bekleme merdiveni uygulanır.
- Amazon erişim molası aktifken Ayarlar'daki `Link kontrolü` siteye istek atmadan mola bilgisini döndürür.

## 4.49.1

- Ana sayfa `Takipte` sıralama düğmeleri sadeleştirildi: `Varsayılan` kaldırıldı, açılışta `Hedefe en yakın` etkin gelir ve `En çok düşen` ile geçişte hem tekil kartlar hem çoklu gruplar iki yönde yeniden sıralanır; `data-drop` artık fiyat artışlarında `0`'a kesilmez.
- Canlı yenileme (`live.js`) sunucu sürümü değiştiğinde açık tarayıcı sekmesini/kısayolunu otomatik yeniler.

## 4.49.0

- **Paket 1 (Hızlı Düzeltmeler & Akıllı Bildirim):** Fırsat Geçmişi'nde akıllı düşüş etiketi ve süre hesabı düzeltildi, 1.000 TL altı grafik ekseni `TL` olarak gösterilmeye başlandı, Düşüştekiler/Yükseliştekiler bölümünde aynı kartın renkleri yerine kart çeşitliliği sağlandı, 7 ve 30 günlük İstatistik sayfası SQLite özetlemeyle hızlandırıldı ve Pushover bildirimlerine 90 günlük ortalama / tarihi dip bağlamı eklendi.
- **Paket 2 (Ana Sayfa & Ayarlar UI Cilası):** Detay grafiğine 90g ortalama, tarihi dip ve akıllı düşüş eşiği eklendi; Takipte sekmesine arama/sıralama, Stokta yok satırlarına son bilinen fiyat ve stok alarmı rozeti, Telegram sekmesine bağlantı durumu ve son 15 kayıt, PIN açıkken detay penceresine hızlı kontrol/ayar kısayolu eklendi; Ayarlar'da kapalı kart fiyat özeti, durum filtresi, hızlı yüzde hedef düğmeleri (`-%5`/`-%10`/`-%15`/`-%25`) ve açılır-kapanır Zamanlama/Yedekleme kutuları sunuldu.
- **Paket 3 (İstatistik & Görünürlük):** 30 gün dönem seçeneği, Fırsatlar & Amazon Depo Sepet/oturum özeti, aktif site erişim molası rozeti ve Pi CPU/RAM + `hermes.db` boyut satırı eklendi.
- **Paket 4 (Yeni Yetenekler):** Çok mağazalı kartlarda mağaza kıyaslama grafiği, "Satın aldım / Arşivle" + 14 gün iade koruması, isteğe bağlı hedefe yakın sessiz ön uyarı (`%1–20`), genel gece sessizliği, Telegram botuna `⚡ Şimdi kontrol et`, `/firsatlar` ve `/dusenler` komutları, Home Assistant `hermes_firsat` olayına `alarm_turu` ve `kart_id` eklendi.

## 4.48.0

- Yeniden başlatmadan tek kart "Şimdi kontrol et": Ayarlar sayfasındaki her takip kartına Hermes'i yeniden başlatmadan o kartı hemen kontrol sırasına alan "Şimdi kontrol et" düğmesi eklendi.
- Kart listesi yedekleme / geri yükleme: Ayarlar sayfasından yalnızca takip kartlarını (hiçbir şifre, PIN veya API anahtarı olmadan) JSON olarak indirme ve "Sadece eksikleri ekle (birleştir)" ya da "Mevcut listeyi değiştir" seçenekleriyle geri yükleme eklendi.

## 4.47.0

- Giyim mağazalarında stok geldi bildirimi: Zara, H&M, Trendyol, Network ve Beymen Club kartlarına isteğe bağlı "Stok geldi bildirimi" seçeneği eklendi; hem ürünün tamamen stoğa dönmesi hem de seçili renk/bedenlerin stoğa girmesi Pushover ile bildirilir.
- Akıllı düşüş alarmı: Togg dışındaki tüm mağazalarda kart bazlı "Son 30 gün ortalamasının %X altı" ve "Son 90 günün yeni dibi" alarmları eklendi.
- Togg yeni model desteği: Togg sağlayıcısı artık yalnızca T10X ile sınırlı kalmayıp `t10f` gibi yeni model bağlantılarını ve model adlarını otomatik tanır ve koleksiyon bazlı önbellekler.
- Aşırı düşüşte çift doğrulama: Bir ürünün fiyatı tek okumada %70 veya daha fazla düşmüş görünürse sahte alarm ve geçmiş kirlenmesini önlemek için ilk okumada bekletilir, 5 saniye sonra 1 kez daha doğrulanır.

## 4.46.0

- Telegram Bot kart yönetimi (`/list` ve `/kartlar`): Mevcut takip kartlarını sayfalı liste halinde görme, tek dokunuşla duraklatma/devam ettirme, sessize alma/sesi açma ve önerilen veya elle girilen yeni hedef fiyata güncelleme eklendi.
- Telegram Bot `"Tümü (filtreleme)"` ve akıllı hedef önerileri: Renk ve beden adımlarına filtrelemeden tüm seçenekleri izleme düğmesi eklendi; 500 TL altındaki ürünlerde 50 TL yerine 10 TL / 5 TL / 1 TL adımlı akıllı hedef fiyat önerileri sunulmaya başlandı.

## 4.45.8

- Telegram bot ve dinleyici düzeltmeleri: Bot sohbetine arama linki paylaşıldığında oluşan `KeyError` hatası giderildi ve tarama aralığı seçimiyle ekleme sağlandı; Togg linklerinde 10 sn–5 dk aralıklarının görünmesi ve korunması sağlandı; bir link incelenirken bot düğmelerinin dakikalarca kilitlenmesi önlendi ve yeni link atıldığında eski incelemenin yeni seçimi ezmesi engellendi; eski/süresi dolmuş Kayıtlı Mesajlar anketlerinin her 3 saniyede bir diski boşuna okuması durduruldu; kanal mesajlarında her mesajda diske durum/önbellek yazma yükü azaltıldı.
- Telegram güvenlik ve kararlılık: Sadece bot açıkken dinleme filtresinin tüm sohbetlere yayılmasını önleyen koruma eklendi; kısa link yönlendirmelerinde IPv4-eşlemeli IPv6 ve standart dışı port engelleri güçlendirildi; Telegram hata kayıtlarında gizli anahtarların maskelenmesi, boş anahtar kelimelerin yok sayılması, `MessageNotModifiedError`/önizleme hatalarının akışı bozmaması ve kapanışta arka plan görevlerinin temiz kapatılması sağlandı.

## 4.45.7

- Raspberry Pi 4 / SSD ve İstatistik hızlandırması: İstatistikler sayfasındaki 90 günlük çevrim taraması tek satırlık hızlı okumayla değiştirildi, okuma geçmişi tek seferde toplu okunur hale getirildi, sorun geçmişi okuması yazma kilidini beklemeyecek şekilde ayrıldı ve başlangıçta iki dönem arka arkaya hazırlanarak çakışması önlendi; SQLite için RAM geçici alanı, önbellek/WAL sınırı ve eksik indeksler eklendi; gereksiz SSD silme yazmaları azaltıldı.
- Bildirim ve izleme dayanıklılığı: Pushover geçici hız sınırı (429) ve zaman aşımı (408) hatalarının kalıcı hata sayılıp düşürülmesi yerine yeniden denenmesi sağlandı; bozuk kuyruk kaydı veya sürüm arası ek alanların bildirim akışını durdurması engellendi; kapanışta bekleyen JSON yedeklerinin diske yazılması ve günlük bakım hatasının izlemeyi durdurmaması sağlandı.

## 4.45.6

- Trendyol, H&M, Beymen Club, Network, Zara, MediaMarkt, IKEA ve Togg düzeltmeleri: Trendyol'da seçili bedenin kendi fiyatı eksikken ana fiyat/Plus fiyatının korunması, sıfır/yabancı para birimi fiyatların reddedilmesi ve seçilen tüm renkler stokta değilken doğru stok uyarısı verilmesi sağlandı; H&M, Beymen Club ve Network'te stoksuz ürünlerin stoktaymış gibi görünmesi, sıfır/hatalı sepet kampanyası eşleşmeleri, geçici bağlantı sızıntıları ve çift trafik sayımı giderildi; Zara'da boş/eksik sayfanın "stokta yok" sanılması önlendi ve yabancı para birimleri engellendi; MediaMarkt'ta kuruşsuz sepet indirimleri ve liste biçimli teklifler desteklendi; IKEA ve Togg'da alan adı, boş mağaza seçimi, geçersiz fiyat ve eşzamanlı okuma korumaları eklendi; çok kelimeli (`Siyah / Beyaz`) renk filtreleri ve boş hariç tutma/gece modu sınırları düzeltildi.

## 4.45.5

- Hepsiburada düzeltmeleri: Türkçe `İ` harfi içeren kampanya/sepet metinlerinde fiyatın kesilmesi, noktalı kuruş (`199.90 TL`), kargo eşiği ve kupon tutarlarının ürün fiyatı sanılması düzeltildi; sepet kuponlarında en yüksek indirim ve tarih karşılaştırması sağlamlaştırıldı; yalnızca Hepsiburada satıcısı seçiliyken daha ucuz 3. parti satıcıların resmi satıcıyı gizlemesi ve eski varyant fiyatının yeni sayfa fiyatını ezmesi engellendi; bağlantı sızıntıları kapatıldı.
- Amazon düzeltmeleri: ikinci el/Depo arama kartlarındaki fiyatın yanlışlıkla sıfır Amazon.com.tr fiyatı gibi yazılması önlendi; Depo aramalarında fiyatı görünmeyen kartların detaydan kontrol edilmesi sağlandı; aynı adresli farklı Amazon kartlarının birbirinin sırasını engellemesi giderildi; taksit/birim fiyatların ve müşteri yorumlarındaki ifadelerin yanlış alarm veya Depo linki tetiklemesi engellendi; engellenen oturumların hemen kapatılıp çerez zaman damgasının korunması ve eşzamanlı okumalar için kilit güvenliği eklendi.

## 4.45.4

- Güvenlik ve PIN sertleştirmesi: dış erişimde PIN kilitleme ve 1→5→30 dk katlama süresi sağlamlaştırıldı; dışarıdaki yoğunluğun Home Assistant içi oturumu düşürmesi engellendi; link ve gece modu saat alanları sıkılaştırıldı; gizli Telegram bilgileri maskelendi.
- Arayüz ve iPhone 17 Pro Max düzeltmeleri: İstatistikler sayfasındaki görünmez çubuklar, aktif dönem düğmesi ve üst Kilitle düğmesi düzeltildi; Togg Test modu ayar kaydı şema hatası giderildi; kuruşlu fiyat yapıştırmada 100× şişme engellendi; yeniden başlatma sonrası erken yönlendirme ve kaybolan onay mesajı düzeltildi; kısa ağ kesintilerinde Ayarlar formunun silinmesi önlendi; mobilde varyant tablosu, alt güvenli alan, sürükleme tutamacı ve grafik penceresi iyileştirildi.

## 4.45.3

- 4.45.2 geri alındı: Amazon moladan sonra yine yeni bir anonim ziyaretçiyle dönüyor. Çerezleri
  korumak da ilk istekteki captcha'yı engellemedi; sorunun kaynağı IP adresiydi.

## 4.45.2

- Amazon engelinden sonraki moladan dönüşte aynı ziyaretçi, çerezleriyle devam ediyor.
  6 Aralık'ta her moladan sonra çerezsiz yeni ziyaretçiyle dönülmesi, ilk istekte 10 kez
  üst üste yeniden captcha getirdi (iPhone 17 Pro Max, Galaxy Tab S12 Ultra, iPhone 18 Pro Max
  kartları 4 saat okunamadı). Mola süreleri, hız ve tarama düzeni değişmedi.

## 4.45.1

- Hepsiburada kart ikonu yeni uygulama ikonuyla değiştirildi.

## 4.45.0

- Standart arama kartlarına 3 dk tarama süresi seçeneği eklendi (Togg listesi değişmedi).

## 4.44.3

- Kartın sessiz bildirim tercihi Home Assistant yapılandırma şemasına eklendi; kaydetme ve yeniden başlatma sonrası korunur.

## 4.44.2

- Düşüştekiler ve Yükseliştekiler, son 3 günün ortanca fiyatını önceki 7 günle karşılaştırır. Sıralama ve kartta gösterilen değer yüzde farkıdır. Güncel fiyat aynı yönde en az %0,5 uzakta kalmalıdır.

## 4.44.1

- Pasif veya kaldırılmış takiplerin eski Home Assistant uyarıları kapatılır ve hata geçmişi korunur. Aktif kartın uyarısı yeni bir başarısız okumayla doğrulanır ve kart adı, site ve hata nedenini gösterir.

## 4.44.0

- Satır adları Düşüştekiler ve Yükseliştekiler oldu. Ürünler son 14 günün fiyat gidişatına göre seçilir: günlük fiyatlara bir eğilim çizgisi oturtulur; eğimi (haftalık yüzde) istikrarıyla (R²) ağırlıklandırılarak sıralanır. Bir günlük kampanya, zikzak, geri dönen düşüş/artış, 7 gündür değişmeyen fiyat ve 14 günde %0,5'ten az net değişim sayılmaz. Kartta "▼ haftada %…" görünür. 4.43.5'teki 5 günlük karşılaştırmanın yerini alır.

## 4.43.5

- Fiyatı En Çok Düşen / Artan satırları son 5 günlük değişime göre: bugünkü fiyat, 5 gün önce geçerli olan fiyatla (5 günden yeni üründe ilk kayıtla) yüzde olarak karşılaştırılır. 5 gündür değişmeyen ürünler bu satırlara girmez.

## 4.43.4

- Düşen/artan çerçevesi kartları her kenarda ve köşede aynı boşlukla sarar (köşe yuvarlaklığı kartla uyumlu).
- Telefonda Takipte kartları iki yandan 8 px daraldı; üst menü ve site düğmeleri aynı kaldı.

## 4.43.3

- Düşen/artan çerçevelerindeki ışık (bilgisayar ve telefon) kaldırıldı; bunun yerine çerçeve çizgisi ve başlık pastel renkte: düşenler açık mint yeşili, artanlar açık gül kırmızısı.

## 4.43.2

- Telefonda düşen/artan çerçevelerinin rengi üstten aşağı doğru kaybolan hafif renk oldu (geniş ışık dar kutuda şerit gibi kalıyordu). Bilgisayar görünümü değişmedi.

## 4.43.1

- Fiyatı En Çok Düşen çerçevesinin içi hafif yeşil, Fiyatı En Çok Artan çerçevesinin içi hafif kırmızı: üst ortadan yumuşak ışık ve çok hafif zemin rengi.

## 4.43.0

- Takipte listesi tek düzen oldu: bilgisayarda 3 kart yan yana, eşit aralık; telefonda alt alta. Kolonlar ve En düşük fiyatta kaldırıldı.
- Listenin ilk satırı Fiyatı En Çok Düşen 3 ürün, ikinci satırı Fiyatı En Çok Artan 3 ürün (önceki fiyata göre yüzde); her satır başlığından başlayan ince bir çerçeve içinde. Bu ürünler listede tekrar görünmez; site seçilince o sitenin ürünleriyle dolar, yoksa satır gizlenir. Hedef altı fırsatlar en üstte kalır.

## 4.42.1

- Takipte sekmesindeki En çok düşen / En çok artan / En düşük fiyatta kolonları 3 yerine 5 ürün gösterir.

## 4.42.0

- Takipte sekmesinde site seçimlerinin altına üç kolon eklendi: En çok düşen, En çok artan, En düşük fiyatta (telefonda alt alta). Değişim, ürünün bir önceki kayıtlı fiyatına göre yüzde olarak hesaplanır; En düşük fiyatta kolonu tüm kayıtların en düşüğündeki ürünleri, ilk kayıtlı fiyattan en çok düşenden başlayarak gösterir. Her kolonda en fazla 3 ürün; bir ürün yalnız bir kolonda çıkar ve aşağıdaki listede tekrar gösterilmez. Site seçilince kolonlar o sitenin ilk 3'ünü gösterir. Kolondaki karta tıklayınca aynı ayrıntı açılır.
- Fiyatı hiç değişmeyen ürünlerde "yeni" yalnız ilk kayıttan sonraki 3 gün görünür, sonra "sabit" yazar.

## 4.41.20

- Togg gece modunda beklerken 45 dakikalık okuma uyarısı gönderilmez. Gece modu bitince uyarı süresi yeniden başlar.

## 4.41.19

- Hermes, Home Assistant modem durumuyla doğrulanan kesintilerde okumaları bekletir ve son fiyatı korur. Panelde internet olayı site hatalarından ayrı görünür.
- Okuma tanısına bağlantı aşaması, süreler, hata kodları ve modem durumu eklendi. Amazon aramalarında aday, başlık, fiyat ve teklif sayıları kaydedilir.

## 4.41.18

- Togg kart ikonu proje sahibinin verdiği Trumore (Togg) uygulama ikonuyla değiştirildi.

## 4.41.17

- 4.41.16'daki koyu üst şerit kaldırıldı. Telefonda sayfa (logo dahil) saat/pil satırının altından başlar; sabitlenen sekme menüsü iOS'un bulanık alanının altında durur, böylece net kalır. Bilgisayar görünümü değişmedi.

## 4.41.16

- Telefonda sekme menüsünün iki ucu yarım daire oldu (önceden köşeleri yuvarlatılmış dikdörtgendi). Menü sabitlenince saat/pil satırının altındaki şerit sayfanın koyu rengiyle kapanır; iOS'un oraya kayan kartları bulanıklaştırması artık görünmez, menü o şeridin hemen altından başlar.

## 4.41.15

- Togg kartına "Test modu": açıkken bir okuma hatası olursa kart bir üst tarama aralığına geçer (15 sn → 20 sn → 30 sn → 45 sn → 1 dk → 5 dk), sonraki okuma yeni bağlantıyla yapılır. Başarılı okumada ulaşılan aralık korunur; kartta "Şu an …" olarak görünür. Gece modunda okuma yapılmadığı için hata sayılmaz. Test modu kapalıyken seçilen aralık hiçbir koşulda değişmez; aralığı elle değiştirmek adımı sıfırlar.

## 4.41.14

- Togg kartının tarama aralığı seçenekleri: 10, 15, 20, 30, 45 sn, 1 dk ve 5 dk. Diğer kartların seçenekleri değişmedi; toplu işlem ve Telegram hızlı ekleme saniyelik seçenek göstermez. Togg'da listede olmayan eski seçim en yakın seçeneğe (ör. 6 saat → 5 dk) döner.

## 4.41.13

- Kart başlığındaki hoparlör simgesine ve Aktif anahtarına tıklamak durumu değiştirmiyordu (tıklama iki kez çevrilip iptal ediliyordu). Kutunun kendisine tıklanınca artık yalnız tarayıcı çevirir; kart açılmaz.

## 4.41.12

- Takip kartının başlık satırında hoparlör simgesi: tıklanınca sessiz hoparlöre döner ve o kartın fiyat ve stok bildirimleri yine gelir ama sessiz (Pushover ses yok). Varsayılan kapalı; mevcut kartlar değişmez. Togg kartında bu seçenek yoktur (gece penceresi zaten var).

## 4.41.11

- Fırsat sayfası: sekme satırı üstte sabitlenince renkler yumuşak geçişle yer değiştirir (satır açık, seçili sekme koyu); boyutlar değişmez. Seçili sekmenin iki yanı telefonda da tam yarım daire.

## 4.41.10

- Fırsat sayfası: Takipte / Stokta yok / Telegram / Fırsat Geçmişi sekme satırı kaydırınca en üstte sabit kalır ve tıklanabilir. Sabitken sekme değişince yeni liste baştan açılır.

## 4.41.8

- Geri dönüş: eklenti kodu 4.41.6 sürümündeki (kayıt 1a3e7bb) haline döndürüldü.
- Fiyat geçmişi, takipler ve bildirim hafızası dahil Hermes verisine dokunulmadı; yedek geri yüklemesi yapılmadı.

## 4.41.7

- Amazon varyant seçicileri, büyük sayfalarda tüm liste öğelerini dolaşmadan ilgili ürün varyantı bölümlerinde arar. İstek ve okuma kuralları korunur.

## 4.41.6

- Hepsiburada aynı okuma içinde aynı sayfadan çıkarılan teklif adaylarını yeniden kullanır. Canlı satıcı ve sepet doğrulaması korunur.

## 4.41.5

- Hepsiburada tanısı yerel keşif, etiket, teklif adayı, satıcı doğrulama ve sepet hazırlığı sürelerini ayırır.

## 4.41.4

- Hepsiburada bir ürün okumasında aynı HTML ağacını ve gömülü metni yeniden kullanır. Ayrıştırma süreleri ölçülür.

## 4.41.3

- Hepsiburada ürün okumalarında mevcut sayfa, satıcı ve sepet işlemlerinin süreleri ölçülür. İstekler ve takip ritmi aynı kalır.

## 4.41.2

- Site ikonları paylaşılan bağlantıda da açılır: görsel adresi stil dosyasından verilir, her sayfa adresinde doğru yere gider.

## 4.41.1

- Amazon seçilmeyen ASIN’lerin teklifini atlar ve keşfedilen komşuları koruyarak sonraki istekleri önler. Trendyol ve H&M, doğrulanmış seçilmeyen renkleri sayfa ve toplu ürün isteklerinden çıkarır.

## 4.41.0

- Site ikonları artık sitelerin iOS uygulama ikonları; proje sahibinin seçtiği görseller Hermes'e gömülü, zemini ve yuvarlak köşeleriyle gösterilir. Togg için sitenin elmas ikonu aynı biçimde hazırlandı. İnternetten ikon çekme ve haftalık güncelleme kaldırıldı, Pillow çıkarıldı.
- Site renkleri logolardan: Amazon kum #F0BE86, Hepsiburada #FF6000, Trendyol #F27A1A, MediaMarkt #DF0000, H&M #E50010, IKEA #FFDB00, Togg #00B5E2, Network açık gri #C9CCD6, Zara beyaz, Beymen Club bej.

## 4.40.1

- Hepsiburada, ürün ailesinde rengi veya kapasitesi seçilmediği kesin olan varyantları sayfalarını açmadan eler. Bilgisi eksik varyantlar normal okunur.

## 4.40.0

- Ürün kartlarında sitenin harfi yerine sitenin kendi sekme ikonu: Hermes ikonu haftada bir sitenin kendi okuma sırasında çeker (alınamazsa ertesi gün yeniden dener), arka planını siler, koyu kutuda okunmayan logoyu site rengine boyar ve tüm logoları aynı görsel büyüklüğe getirir. İkonu alınamayan sitede harf kalır.
- Site kutusu koyu zemin ve site renginde çerçeve oldu (B tasarımı).
- Görsel işleme için Pillow eklendi.

## 4.39.20

- Yeni takip kutusuna "Temizle" butonu: link, ürün ve girilen değerleri hiçbir şey kaydetmeden sıfırlar.

## 4.39.19

- MediaMarkt kabul kontrolünde kullanılan geçici tanı yolu kaldırıldı.

## 4.39.18

- MediaMarkt Türkiye ürün linklerinde stok ve fiyat takibi. Ürüne özel, doğrulanmış sepet indirimi ödenecek fiyata yansır.

## 4.39.17

- MediaMarkt ürün sayfası tanısında teslimat ve sepet fiyatı alanları incelenir.

## 4.39.16

- MediaMarkt Türkiye ürün kaynağı için Home Assistant içinden geçici okuma tanısı.

## 4.39.15

- Ana sayfa: "Son güncelleme" artık saniye saniye artan canlı sayaç (42 sn önce, 3 dk 12 sn önce).

## 4.39.14

- Ürün detay grafiği: imleçle gezerken tarih son taramaya kadar ilerler; son fiyat değişiminde takılı kalmaz.

## 4.39.13

- Ürün detay grafiği: fiyat değişmese de çizgi ve tarih ekseni son tarama zamanına uzar; yeni eklenen, henüz fiyatı değişmemiş ürünlerde de yatay çizgili grafik çizilir.

## 4.39.12

- Ayarlar: kayıtlı takip açılınca sayfası okunur; yeni eklemedeki varyant tablosu, renk/kapasite tik kutuları ve beden kutuları düzenlemede de görünür, kayıtlı seçimler işaretli gelir. Sayfa okunamazsa kayıtlı seçimler kutu olarak kalır.

## 4.39.11

- Trendyol tarayıcısız kaynak tanısı HTML içindeki modül yükleme adreslerini de kapsar; kupon/ürün dosyaları önceliklenir, ölçüm/erişilebilirlik kaynakları dışlanır. API yolları, yöntem adayları ve açık istemci sabitleri çıkarılır; JavaScript yürütülmez ve gizli başlık değerleri alınmaz.

## 4.39.10

- İsteğe bağlı, yalnız mevcut Telegram hesabına açık Hermes bot sohbeti: renk/beden çoklu seçim düğmeleri, tekli tarama aralığı ve hedef fiyat, manuel fiyat. Seçili ürün fiyatının %5/10/15/25/40 altı üst 50 TL katına yuvarlanır; anahtar gizli ayar alanından girilir.

## 4.39.9

- Trendyol kupon kaynağı araştırması tarayıcısız sürer: ürün kontrolünde sayfanın servis yapısı ve birinci taraf statik istemci dosyaları metin olarak incelenir; JavaScript çalıştırılmaz. Kaynak/okuma sınırı uygulanır, yönlendirme takip edilmez ve istek değerleri kayda alınmaz. Tanı hatası ürün fiyatını bozmaz; eski 403 kupon çağrısı tekrarlanmaz.

## 4.39.8

- Trendyol kupon isteği belge gezintisi yerine API başlıkları kullanır; yerel HTTP istemcisinin kimliği tutarlıdır ve Pi ürün oturumunun anonim çerezleri yalnız bellekte aktarılır. Ürün kontrolündeki erişim tanısı kontrollü olarak tekrar sınanır; otomatik kupon uygulaması kapalıdır.

## 4.39.7

- Trendyol kupon kaynak tanısı ürünün diğer gömülü veri bloğunu ve seçili teklifin kampanya alanlarını inceler; hesap/oturum alanları kayda alınmaz. İki Pi istemcisinde 403 doğrulanan kupon servisine ürün kontrolünde tekrar istek gönderilmez.

## 4.39.6

- Trendyol ürün kontrolünde Pi üzerinden kupon kaynağı tanısı: ürünün fiyat/Plus alanları, gömülü kupon alanları ve kupon API yanıtı incelenir; 403 yanıtında Hermes’in mevcut yerel HTTP kütüphanesi bir kez denenir. Otomatik kupon uygulaması doğrulanana kadar kapalıdır.

## 4.39.5

- Telegram hızlı eklemede fiyat yalnız anketler tamamlandıktan sonra alınır; fiyat sorusuna Yanıtla desteklenir. Uzun anketlerde seçenek kaybolmaz, bölüm atlanabilir; anket gönderimi başarısızsa kayıt akışı durur. Kısa link çözümü Telegram olay döngüsünü bekletmez, soru ve seçim adımları izlenebilir.

## 4.39.4

- Trendyol renk adayları sırayla okunup ürün aile kimliğiyle doğrulanır; önizlemede her renk/bedenin kendi fiyatı ve stoku gösterilir. Beden fiyatı eksikse ana fiyat kopyalanmaz; seçili bedene ait Plus fiyatı başka bedene taşınmaz. Renk seçimi normal takipte de uygulanır.

## 4.39.3

- Telegram ile ekleme: telefonda verilen anket oyu Hermes'e bildirim olarak gelmezse açık anket 3 saniyede bir okunur; oy verilince sıradaki soruya geçilir.

## 4.39.2

- Trendyol ürün kontrolünde renk/beden kaynak yapısı Pi üzerinde tanılanır; fiyat ve takip davranışı korunur.

## 4.39.1

- Trendyol kupon isteği kapatıldı: kupon adresi Cloudflare bot korumasıyla Hermes'i reddediyor (403). Fiyat sayfadan (Plus fiyatı dahil) kuponsuz okunur, boş istek ve günlük uyarısı oluşmaz.

## 4.39.0

- Telegram ile ekleme: seçenek anketleri tek tek gelir; her cevap "... seçildi" diye onaylanır, sonra sıradaki soru ve en son hedef fiyat sorulur. Tarama aralığı tek seçimli, diğerleri çoklu.
- Sonuçta takibin eklendiği (ad, hedef fiyat, seçim, tarama) ya da eklenmediği ve nedeni yazılır.

## 4.38.1

- Hermes sitelerden brotli (br) sıkıştırması istemez; Trendyol bazı ürün sayfalarını bu sıkıştırmayla gönderdiğinde sayfa okunamıyor ve "fiyat doğrulanamadı" hatası veriyordu.

## 4.38.0

- Telegram ile ekleme: beden, renk, model ve tarama aralığı Kayıtlı Mesajlar'a anket olarak gelir (tükenenler işaretli); işaretlenmeyen grupta linkteki seçim, aralıkta 15 dk kalır.
- Hedef fiyat sorusu örneksiz sorulur.

## 4.37.2

- Telegram ile ekleme: Hermes'in açamadığı kısa linklerde (Hepsiburada app.hb.biz) ürün adresi Telegram'ın link önizlemesinden alınır. Adres bulunamazsa Hermes sessiz kalmaz, takip eklenmediğini yazar.

## 4.37.1

- Özet sayfasında fırsat glow'u ve nabız animasyonu otomatik yenilemede baştan başlamaz, kaldığı yerden döner.

## 4.37.0

- Telegram Kayıtlı Mesajlar ile ekleme yeni kartla aynı çalışır: link Kontrol et gibi okunur, ürün adı ve linkteki beden/renk seçimi karta yazılır, sayfa okunamazsa takip eklenmez.
- Hedef fiyat Yanıtla demeden düz mesajla yazılabilir (son soruya cevap sayılır).

## 4.36.0

- Trendyol yeniden okunuyor: fiyat sayfanın kendi ürün verisinden alınır (indirimli fiyat; liste fiyatı ve "TL / Adet" birim fiyatı kullanılmaz). Plus üyesi olduğun için Plus'a özel fiyat varsa o esas alınır.
- Trendyol kuponları sitenin kupon listesinden okunur; alt limiti tutan ve en çok indirim yapan tek kupon (yüzde ya da TL, en fazla indirim tavanıyla) düşülür. Kupon okunamazsa kuponsuz fiyat kullanılır ve günlüğe yazılır.
- Trendyol kartlarında Beden seçeneği: seçilen beden stokta değilse fiyat yerine stok durumu gösterilir. Kontrol et tüm bedenleri stok bilgisiyle listeler. Her okuma günlüğe fiyat hesabını yazar.

## 4.35.0

- Hepsiburada: kupon ve sepet indirimi etiketlerden değil, sitenin "şu an geçerli kampanya ve kuponlar" cevabından hesaplanır. Biten kuponlar düşülmez; geçerli Premium kuponlarında fiyatın geçtiği en yüksek alt limitli kupon düşülür.
- Fırsat bildirimi günlük satırına ve ürün kaydına fiyatın nasıl hesaplandığı yazılır (liste fiyatı, kampanya, kupon, sepet fiyatı).

## 4.34.4

- Fırsat kartı ışığı sol ve sağ sütun kenarında kesilmez, sayfanın kenarına kadar yayılır.

## 4.34.3

- Depo fırsat kartının çerçeve ışığı artık satıcı rengi yerine kartın kendi sarısında döner.

## 4.34.2

- Hepsiburada: alt limitli Premium kuponları fiyata yansır. Fiyatın geçtiği en yüksek alt limitli kupon düşülür, kuponlar toplanmaz; fiyat alt limitin altındaysa kupon sayılmaz.

## 4.34.0

- Telegram: takip edilen kanal tek başına 🔥 (yazı ya da çıkartma) paylaşınca, o kanalın bir önceki paylaşımı sessiz Pushover bildirimi olarak gelir (başlık "🔥 kanal adı", Telegram bağlantısıyla). Keyword gerekmez.
## 4.33.0

- Ana sayfa üst alanı yenilendi: Özet Tablo başlığı ve eski logo yerine ışık geçişli Hermes imzası geldi; Çevrim ve rakam kutuları aynı satırda, sabit genişlikte. Hermes ve Ayarlar her sayfada aynı yerde kalır.
- Fırsatlar başlığı yalnız fırsat varken görünür, "Yok" kutusu kaldırıldı. Aktif fırsat kartlarının çerçevesinde satıcı renginde, eşzamanlı dönen ışık var.

## 4.32.8

- SSD yazması azaltıldı: yalnız eski sürüme dönüş için tutulan JSON kopyaları 5 dk yerine 60 dk'da bir yazılır; asıl veri `hermes.db` içinde gecikmesiz kalır.

## 4.32.7

- Amazon sepete ekleme: hızlı yolda Amazon HTTP hata koduyla reddederse ürün sayfasından taze teklif ve jetonla bir kez daha denenir; ret mesajına HTTP kodu eklenir (31 Ekim Hue Go Depo ekleme hatası).

## 4.32.6

- İstatistik sayfasında Hata Sıfırla artık ana sayfadaki hata listesini de temizler; açık kayıt yeniden oluşursa listede tekrar görünür.

## 4.32.5

- Hepsiburada: sayfanın eski satıcı listesinde kalan satıcılar sayılmaz. Gösterilen satıcı dışındaki biri canlı satıcı listesinde satılıyorsa ve fiyatı oradan alınarak değerlendirilir; liste okunamazsa yalnız gösterilen satıcı sayılır.

## 4.32.4

- Ana sayfa sekmelerinde seçili sekmenin beyaz oblongu sekmeler arasında kayarak geçer.

## 4.32.3

- Tüm hata ve uyarı bildirimleri Telegram bildirimleri gibi sessiz iletilir; fiyat fırsatlarının sesi değişmez.

## 4.32.2

- İstatistik: iki farklı sitenin aynı anda zaman aşımı/bağlantı hatası aldığı internet kesintisi pencereleri hata sayılmaz; sayfada kısa not gösterilir.
## 4.32.1

- Gece modu saatleri tarayıcı saat kutusu yerine Hermes tasarımında saat/dakika seçiciyle seçilir.
## 4.32.0

- Togg kartına "Gece modu": işaretlenince Başlangıç/Bitiş saatleri açılır; o saatler arasında kart okunmaz (gece yarısını geçen aralıklar dahil).
## 4.31.2

- İstatistik geçmişini sil: taramanın bitmesini beklemeden kayıtları hemen siler ve Hermes'i yeniden başlatır (fiyat geçmişi ve takipler korunur).
## 4.31.1

- Amazon: varyant satırındaki ok düğmesi (javascript:void) varyant sayılmaz; Hue Flare taramalarındaki 404 tekrarları biter.
- Hepsiburada önce çalışan curl_cffi ile okur; engellenen python-requests ve ana sayfa denemeleri yalnız curl başarısızsa yapılır (24 saatte 456 adet 403 ölçülmüştü).
- Pushover her bildirimi yeni bağlantıyla gönderir (ilk denemedeki "bağlantı koptu" hataları biter).
## 4.31.0

- Kaldırılan kart bildirim ayarlarının (Bildirim zamanı, 90 günün en düşüğü, 24 saat sustur) izleme kodu ve kayıtlı değerleri silindi; her kart hedef altında bildirir, aynı fiyat için 24 saat susar.
- Amazon Kontrol et: sayfadaki Depo teklifi varyant satırında fiyatıyla gösterilir.
- Temizlik: Ayarlar'da kullanılmayan yardımcı ve stiller, Togg'da tekrar eden ürün listesi okuması.
## 4.30.0

- Hepsiburada: Kontrol et sayfadaki varyant listesini tek istekle okur (12 varyant ~3 sn); Kapasite/Renk seçimi yapılabilir, seçim varyantın SKU'su ile eşleşir (yanlış adlı varyantlar karışmaz).
- "Okunuyor" düğmesi yalnız dönen halka gösterir.
## 4.29.0

- Ayarlar Kontrol et arka planda çalışır, sayfa sonucu birkaç saniyede bir sorar; uzun okumalarda (Hepsiburada varyant ailesi) Home Assistant zaman aşımı hatası olmaz, düğmede geçen süre görünür.
- H&M: Kontrol et sayfadaki tüm renkleri bedenleriyle okur; Renk seçimi yapılabilir, yalnız seçilen renkler izlenir.
## 4.28.0

- Beden seçilen sitelerde birden çok beden: bir beden seçince sonraki beden kutusu açılır; her beden ayrı izlenir ("M; L" olarak kaydedilir).
- Togg: Kontrol et satıştaki modelleri fiyatlarıyla listeler, model seçilir; liste boşsa Model kutusu yazılır.
- Kontrol et okurken dönen simge; varyantsız üründe canlı fiyat büyük gösterilir; tek değerli varyant kutusu gizlenir.
- Sil onay sormadan kartı silme sırasına alır (Uygula ile silinir, Vazgeç ile geri alınır).
## 4.27.0

- Amazon Depo fırsatları kart ayarı olmadan otomatik sepete eklenir (sepetteki diğer ürünler "Sonra al"a taşınır, silinmez; günde en çok 5). Yeni teklifler yalnız bildirilir. "Otomatik sepete ekle" kutusu ve kayıtlı değeri kaldırıldı.
- Ayarlar: sıradaki yeni takibin adına tıklanınca form yeniden açılır, düzeltilip yerine geri eklenir.
- Kart sürükleme fareyi yalnız dikeyde takip eder, diğer kartlar kayarak yol açar, bırakınca yerine oturur.
- "Değişiklikleri uygula" değişiklik yokken pasif; solunda kaydetmeden geri dönen "Vazgeç".
## 4.26.3

- Ayarlar: Kontrol sonrası yeşil "Ekle" ile birden çok yeni takip biriktirilir, hepsi tek "Değişiklikleri uygula" ve tek yeniden başlatmayla kaydedilir.
- Takip edilenler satıcı grubunda en yeni üstte; tutamaktan sürükleyerek sıralanır, sıra kaydedilir.
- "Ayarlar açık" satırı yerine üstte dişlinin solunda kilit simgesi; Uygula alt düğme sırasının sağında, çerçevesiz.
## 4.26.2

- Ayarlar Kontrol et (Amazon): her renk/ölçü birleşiminin sayfası okunur; tablo her varyantı kendi fiyatı ve stoğuyla gösterir (en çok 24 sayfa, koruma sayfasında durur).
- Hedef fiyat yazarken anlık binlik ayırma (100.000). Hepsiburada varyant adları ortak ürün adı olmadan listelenir.
## 4.26.1

- Depo fırsatı: hedefin altındaki Depo fiyatı değişirse (artsa da) yeniden bildirim gönderilir; Depo'da fiyat değişimi çoğu zaman başka bir ürün demektir. Normal ürünlerde son bildirilen fiyattan yüksek fiyat yine 24 saat sessiz kalır. (Hue Go V2: 2.245 TL bildirildi, 2.369 TL'lik yeni Depo ürünü sessiz kalmıştı.)

## 4.26.0

- Ayarlar yeni takip: önce link ve "Kontrol et"; site tanınır, ürün, varyantlar (tükenenler dahil), fiyat ve stok canlı okunur, yalnız o sitenin kutuları açılır. Desteklenmeyen sitede hata verir.
- Kutular: ortak Hedef fiyat (büyük), Öncelik; Aktif kartın sağ üstünde anahtar. Amazon: satıcı, otomatik sepet, hariç tut, varyant seçimi (Renk/Ölçü…); Hepsiburada: Hepsiburada satıcısı (yeni filtre), hariç tut; Network/Zara/H&M/Beymen: sayfadaki bedenlerden seçim; IKEA: İnternet/Bayrampaşa/Kartal/Ümraniye mağaza seçimi. Ürün adı ve Hedef fiyat min yalnız Amazon/Hepsiburada arama linklerinde.
- Amazon "Varyasyonları ekle" kutusu kalktı: varyant seçimi yapılırsa yalnız seçilen değerler taranır ve bildirilir.
- 24 saat susturma her takipte otomatik açık; Bildirim zamanı ve 90 gün en düşük kutuları kalktı.
- Takip edilenler satıcıya göre alt alta açılır bölümlerde. Gruplar (ve kayıtlı grup bilgisi), günlük özet bildirimi, Görünenleri seç/Seçimi kaldır düğmeleri kaldırıldı.
## 4.25.0

- Yeni site: IKEA (ikea.com.tr ürün linki). Fiyat sayfadan; İnternet Mağazası veya IKEA Bayrampaşa "Stokta Var"/"Kritik Stok" ise stokta sayılır, stok gelince bildirim. Panel rengi bakır-kahve.

## 4.24.6

- Fiyat geçmişi grafiğine "24 saat" ve "3 gün" sekmeleri eklendi; 4 günden kısa aralıklarda eksen tarihine saat yazılır.

## 4.24.5

- Hepsiburada varyasyonları: ürünün "-pm-" aile sayfası ayrı varyasyon sayılmaz; aynı renk (ör. iPhone 17 Pro Max Kozmik Turuncu) fırsatlarda iki kez çıkmaz.

## 4.24.4

- Hepsiburada: ürün/satıcıya bağlı sabit Premium kuponu sayfanın kampanya etiketinden otomatik düşülür; açık Premium fiyatı ikinci kez indirilmez. Güncel ürün teklifi eski varyant fiyatının önüne geçer.

## 4.24.3

- Bugünkü Hepsiburada Premium değişiklikleri (4.23.3, 4.23.4, 4.24.1) proje sahibinin isteğiyle geri alındı; Hepsiburada okuma 4.23.2 ile aynı.

## 4.24.1

- 4.24.0'daki elle Premium indirimi ayarı geri alındı (kurulmamıştı).
- Hepsiburada tanı: Premium fiyatı bulunamayan sayfada gömülü veride de premium/indirim/kampanya geçen yerler günlüğe yazılır; ek istek yok.

## 4.23.4

- Hepsiburada tanı: Premium fiyatı bulunamayan ürün sayfalarında günlüğe (30 dk'da bir) sayfada "premium" geçen yerlerden kısa örnek yazılır; ek istek yok.

## 4.23.3

- Hepsiburada: sayfada "Premium'a Özel N TL İndirim" bandı varsa fiyattan N TL düşülür (iPhone 17 Pro Max 113.499 → 112.999). Giriş yapmadan okunan sayfa bu indirimi fiyata yansıtmıyordu.

## 4.23.2

- Otomatik sepet: teklif numarası bilinmeyen fırsatlarda (arama kartındaki yeni ürün) ürün sayfası Hermes Tarayıcı içinde özetlenir; Pi'de 1,6 MB sayfa işlenmez. Hermes Tarayıcı 0.2.5 gerekir.

## 4.23.1

- Otomatik sepet: hız için önce fırsat eklenir, sonra diğer ürünler "Daha sonra kaydet"e taşınır (proje sahibi: sıra önemsiz, hızlı olan). Aynı ürün sepetteyse önce o taşınır.

## 4.23.0

- Otomatik sepet sırası: sepet her zaman okunur, içindekiler önce "Daha sonra kaydet"e taşınır, sonra fırsat eklenir. Taşıma başarısızsa fırsat eklenmez.
- "Sepete eklendi" bildirimi kaldırıldı; yalnız sorun bildirilir.
- Otomatik sepet kartı varsa 2 saatte bir sepet okunur: oturum kapalıysa/doğrulama istenirse bir kez bildirim, düzelince sessiz. Okuma oturumu da canlı tutar.
- Bildirim süresi günlüğe adım adım yazılır (kuyruk, kontrol, Pushover, kayıt); teslim zamanı Pushover'ın kabul anıdır.

## 4.22.2

- Otomatik sepet: sepet sayfası Hermes Tarayıcı içinde özetlenir (satırlar ve form alanları); 1 MB'lık sayfa Hermes'e taşınmaz. Hermes Tarayıcı 0.2.4 gerekir.

## 4.22.1

- Otomatik sepet: sepet sayfası Pi'de tam HTML ayrıştırması yerine hedefli okunur (ilk canlı denemede iş 15,6 sn sürdü). Adım süreleri günlüğe yazılır.

## 4.22.0

- Kartta "Otomatik sepete ekle (Amazon)" kutusu (varsayılan kapalı). Fırsat bildirimi kuyruğa girdiği anda Alfred'deki Hermes Tarayıcı fırsatı 1 adet sepete ekler (Depo için o Depo teklifi), sonra sepetteki diğer her şeyi "Daha sonra al"a taşır. Satın alma/ödeme yok.
- Sonuç ayrı kısa bildirim: başarı sessiz, hata (oturum kapalı, teklif tükendi vb.) normal öncelikte. 60 sn'den eski iş çalışmaz, günde en çok 5 ekleme, yarıda kalan istek tekrarlanmaz.

## 4.21.2

- Fırsat Geçmişi ayrı sayfa yerine ana sayfada 4. sekme: diğer sekmelerle aynı görünüm, içerik Özet Tablo altında açılır; ayrı sayfa kaldırıldı.
- Sekmeler eşit ve sabit genişlikte; sekme değiştirince sayfa sağa sola kaymaz (sabit kaydırma çubuğu alanı, yatay taşma yok).
- Fırsat satırları Stokta yok listesiyle aynı kart düzeninde; uzun adlar 2 satırda kesilir, fiyat ve süre sabit sütunda.

## 4.21.1

- Fırsat Geçmişi: listeden çıkan teklif (ör. biten Depo) artık "hâlâ sürüyor" görünmez; son görüldüğü ana kadar "en az" süre yazılır. Depo ve yeni teklif aynı sayfada olsa da şimdiki fiyat kendi teklifinden okunur.

## 4.21.0

- Fırsat Geçmişi ana sayfaya taşındı: Takipte / Stokta yok / Telegram sekmelerinin yanındaki yeni butonla açılır (PIN gerekmez), Ayarlar'daki buton kaldırıldı.
- Her fırsatta tarih-saat, site, varsa satıcı ve Depo etiketi, yakalanan fiyat ve fırsat süresi görünür. Süre, kayıtlı fiyat değişimlerinden hesaplanır: fiyatın hedefin (90 günün dibinde bildirim fiyatının) üstüne çıktığı ilk ana kadar; çıkmadıysa "hâlâ sürüyor".

## 4.20.23

- Amazon Depo (ikinci el) teklif doğrulaması hızlandı: özellik seçicileri de dizinden yanıtlanır, kutular yapısal karşılaştırma yerine kimlikle ayırt edilir, ürün JSON verisi dizinli betik listesinden okunur. Kural aynı: yalnız en içteki ikinci el satırı okunur.

## 4.20.22

- Amazon ürün sayfası bir kez dizinlenir; fiyat, varyant, Depo ve stok aramaları tüm sayfayı her seferinde baştan taramaz (desteklenmeyen seçicide eski yöntem kullanılır, sonuçlar aynı).
- Hepsiburada: bir seçeneği açmadan atlama kararı yalnız seçeneğin kendi adına bakar; ana sayfa başlığındaki bir terim başka bir seçeneği yanlışlıkla atlatamaz.

## 4.20.21

- Amazon 'normalden yüksek fiyat' uyarısı kontrolü hızlandı: sayfada iki kez yerine bir kez ve tek geçişte yapılır (iç içe bölgeler bir kez okunur; gizli, ikinci el ve betik metinleri yine sayılmaz). Teklif çıkarma alt adımları günlüğe yazılır.

## 4.20.20

- Ölçüm: Amazon teklif çıkarma adımı alt adımlarıyla günlüğe yazılır (yalnız kayıt).

## 4.20.19

- lxml okuyucu geri alındı: Pi'de Amazon sayfasını çözmek 1,6 sn'den 14-15 sn'ye çıkardı (işlemci aynı, bekleme arttı). Eski okuyucuya dönüldü; hariç sayfa hafızası, özet günlüğü sınırı ve adım adım ölçüm kaldı.

## 4.20.18

- Düzeltme: lxml sayfayı 512 baytlık parçalarla okurken her parçada diğer okuyucuları bekliyordu (Amazon sayfası 14 sn). Sayfa artık tek parçada verilir.

## 4.20.17

- HTML okuyucu hızlı lxml'e geçti (yeni bağımlılık lxml 6.0.2; sayfa çözümleme ~1,6 sn → daha kısa). Amazon'un 'bu seçenek hariç' hafızası diske yazılır, yeniden başlatmadan sonra hariç seçenekler tekrar okunmaz. Değişen özet tablosu günlüğe en çok 5 dk'da bir yazılır. Amazon sayfa işleme süresi adım adım günlüğe yazılır (20 sayfada bir). Ek yedek: <yedek-kimliği> (kısmi, Hermes).

## 4.20.16

- Ölçüm: Amazon ürün sayfasının çözümlenme süresi 20 sayfada bir günlüğe yazılır (yalnız kayıt; hızlı okuyucuya geçiş öncesi doğrulama).

## 4.20.15

- Hepsiburada kartları hızlandı: kartın 'hariç tut' listesine düşen seçenekler (ör. 256 GB kartında 512 GB / 1 TB) artık hiç açılmaz; her seçenek okunur okunmaz tabloya yazılır (kartın bitmesi beklenmez). Bildirim kuralları aynı.

## 4.20.14

- Düzeltme: ana sayfa 1 dk'lık ürünlerde 8-10 dk eski okuma zamanı gösteriyordu. 4.20.9'daki 'durum verisini bellekteki son kayıttan oku' geri alındı; panel yine veritabanındaki güncel kaydı okur.

## 4.20.13

- Ana sayfa her açılışta o anki veriyle hazırlanır (0,5-1 sn); eski kopya gösterimi ve arka plan yenilemesi kaldırıldı. Yalnız aynı anda gelen iki istek 3 sn içinde tek hazırlığı paylaşır.

## 4.20.12

- Ana sayfa yavaşlığının asıl nedeni giderildi: ürünlerin fiyat ve hedef geçmişi veritabanından satır satır değil tek parça okunur (fiyat kontrolü sürerken panel her satırda sırasını bekliyordu, 5-9 sn). Gösterilen veri aynı.

## 4.20.11

- Yavaş özet hazırlığı günlük satırına adım süreleri eklendi (yalnız kayıt).

## 4.20.10

- Özet tablo 1 sn'den uzun hazırlanırsa süresi günlüğe yazılır (yalnız kayıt).

## 4.20.9

- Özet tablonun hazırlanması hızlandı: durum verisi diskten açılmak yerine bellekteki son kayıttan okunur (içerik aynı, daha güncel). Tarama ve bildirimlere dokunulmadı.

## 4.20.8

- Uzun boşta sonra ilk açılış yine yavaştı (durum verisini diskten açmak ~3-8 sn): panel kullanıldığı sürece (son 12 saat) özet bloğu arkada 90 sn'de bir yenilenir, ilk açılış anında gelir. Tarama ve bildirimlere dokunulmadı.

## 4.20.6

- "Değişiklikleri uygula" butonu grup filtresiyle aynı tasarıma (hap şekli, yazı, yeşil) getirildi.

## 4.20.5

- "Değişiklikleri uygula" butonu grup filtrelerindeki yeşil renge (referans renk) getirildi.

## 4.20.4

- Ayarlar sayfasında "Değişiklikleri uygula" butonu koyu zeminde görünmüyordu; yeşilimsi (lime-yeşil) renge çevrildi.

## 4.20.3

- Eski önbellek kopyası süresi 3 dk'dan 30 dk'ya çıkarıldı (uzun boşta kaldıktan sonraki ilk açılış da anında); canlı yenileme birkaç sn içinde güncel veriyi getirir.

## 4.20.2

- Telefondan açılışta 2-7 sn siyah ekran giderildi: anasayfanın özet bloğu kısa süre önbellekte tutulur (8 sn taze; 30 dk'ya kadar eski kopya anında verilir, arkada yenilenir; ayar/sıfırlama işlemleri önbelleği siler). Tarama, bildirim ve veri mantığı değişmedi; yalnız web görünümünün hazırlanışı.

## 4.20.1

- Telegram keyword bildirimleri sessiz gelir (Pushover öncelik -1: ses ve titreşim yok; ekranda görünür). Fiyat fırsatı bildirimleri aynı kaldı. Yalnız bu bildirimin ayarı değişti; tespit, sıra ve gönderim mantığı aynı.

## 4.20.0

- Fırsatlar/fiyatlar sayfası (anasayfa) yeni renk düzenine geçti (yalnız görünüm; veri, bildirim, tarama mantığı değişmedi; ayarlar ve istatistik sayfaları aynı). Kural: kırmızı ve yeşil yalnız fiyat artış/azalış okları ve değişim yüzdelerinde (▼ yeşil `#3ddc84`, ▲ kırmızı `#ff5c6c`; "hedefin altında" etiketi ve `ov-chg down/up` aynı). Sarı (`#ffd35c`) yalnız Depo (Depo kartı/etiketi, detay grafiğinde Depo çizgisi; eski `#ffb347` kalktı). Her site tek ana renkten bir palet kullanır (`--c` ana, `--hi` açık ton, `--lo` koyu ton): Amazon `#2f9bff` (mavi), Hepsiburada `#ff7a1a` (turuncu), Trendyol `#9a7bff`, Network `#19d3d3`, Beymen Club `#d4b896`, Zara `#e8ebf5`, H&M `#e56bff`, Togg `#8d9bb5`, diğer `#a7a3c8`. Fırsat kartı çerçevesi artık sitenin kendi rengi. Küçük çizgi grafik site renginde (yönü ok/yüzde söyler). Detay grafiğinde tek çizgi site rengi; Depo+Yeni çiftinde "Yeni" çizgisi ve açıklama kutusu site rengi, Depo sarı; hedef çizgisi beyaz kesik. Nötr (beyaz/gri/koyu mavi-gri): seçili sekme, "Ürüne git", çevrim noktası, fırsat sayısı, "açık sorun yok", sorun satırları, arka plan lekeleri, logo; tarama sıklığı noktaları anasayfada beyazdan griye tek ton (Ayarlar'daki renkler aynı kaldı). Kod geri dönüşü: `sh tools/prepare_code_rollback.sh dff3940` (4.19.5). Ayrıntı: `changelogs/2026-10-17-renk-duzeni.md`.

## 4.19.5

- Sayfa metinleri sadeleştirildi (yalnız metin; veri, bildirim ve tarama mantığı değişmedi). Kaldırıldı: anasayfa başlık altı cümlesi, fiyat geçmişi ipucu, Ayarlar'daki desteklenen siteler / öncelik / toplu işlem / zamanlama / günlük özet açıklamaları, istatistik giriş ve kutu altı açıklamaları, hata dönemleri ve internet kullanımı alt yazıları, Fırsat geçmişi giriş cümlesi, PIN ekranlarındaki yönlendirme cümleleri. Kısaltıldı: boş durum metinleri ("Yok." / "Henüz ölçüm yok."), HTTP uyarısı ("HTTP (şifresiz bağlantı)"), kaydetme ve yeniden başlatma metinleri, tüm onay pencereleri ("… Devam?"). Gerçek hatalar (ayar hatası, eskimiş sayfa, açık sorunlar) ve silme/sıfırlama/yeniden başlatma onayları korundu. Kod geri dönüşü: `sh tools/prepare_code_rollback.sh 92cafbb` (4.19.4).

## 4.19.4

- Hepsiburada gereksiz başarısız istekleri atlar. 4.19.3 ölçümü (10 dk, 28 okuma): ana sayfa 403 x28, python-requests 403 x84, requests_fresh 403 x84, curl_cffi başarılı x28; yani her okuma 7 reddedilen istekten sonra curl ile okunuyordu (okuma başına 8 istek). Artık curl_cffi bir adresi başarıyla okuduysa aynı adresin sonraki okumaları doğrudan o adresle curl'dan başlar; curl'da herhangi bir hata olursa adres unutulur ve önceki tam sıra (ana sayfa ısınma, requests, requests_fresh, curl) aynen çalışır, yani hiçbir okuma kaybolmaz. Başlıklar, kimlik, okuma sayısı ve sıklığı değişmedi. Günlükteki "Hepsiburada deneme özeti" satırı `curl_first` yöntemini de gösterir. Kod geri dönüşü: `sh tools/prepare_code_rollback.sh 48e380d` (4.19.3 + 4.19.2 kayıt).

## 4.19.3

- Hepsiburada ağ denemeleri ölçülür (yalnızca ölçüm, davranış aynı): her deneme (ana sayfa, requests, requests_fresh, curl) yöntem ve sonuca (200, 403, ... veya hata türü) göre sayılır ve 10 dakikada bir günlüğe "Hepsiburada deneme özeti" satırı yazılır. Amaç, okuma başına neden 5-6 istek yapıldığını görmek. Okuma sayısı, sıra, başlıklar ve kimlik değişmedi. Kod geri dönüşü: `sh tools/prepare_code_rollback.sh fd76e83` (4.19.2).

## 4.19.2

- SSD yazması biraz daha azaltıldı: geri dönüş için tutulan JSON kopyaları (state.json, latest_price_summary.json vb.) en çok 5 dakikada bir yazılır (önceden dakikada bir; durdurma ve çıkışta son hali yine yazılır, değişmeyen içerik zaten yazılmıyor). Asıl kayıt `hermes.db` içinde anında yazılmaya devam eder; bildirim, fiyat geçmişi ve tablo davranışı değişmedi. Yalnız eski sürüme acil dönüşte kullanılan JSON kopyası en çok 5 dk eski olabilir.

## 4.19.1

- Hepsiburada artık her ürün okumasından önce ana sayfaya ısınma isteği atmaz: ana sayfa bir okuma oturumunda (her çevrimde site başına bir oturum) yalnızca ilk okumadan önce istenir, çerezleri oturumda kalır. Ana sayfa isteği başarısız olursa veya bir sayfa okuması başarısız olursa bir sonraki okuma yine ısınma ile başlar; yedek yollar (taze oturum, curl) ve tüm başlıklar/kimlik aynı. Okuma sayısı ve sıklığı değişmez, yalnızca gereksiz ağ isteği azalır (4.18.0 internet sayacıyla ölçülür). Kod geri dönüşü: `sh tools/prepare_code_rollback.sh f64cd64` (4.19.0).

## 4.19.0

- SSD yazması azaltıldı (davranış değişmedi). Takip hafızası (`state.json`, yaklaşık 740 KB) ve fiyat özeti gibi büyük kayıtlar artık `hermes.db` içinde sıkıştırılarak (zlib) saklanır; yazılan değer hemen açılıp orijinalle bayt bayt karşılaştırılır, eşit değilse eski düz metin yöntemiyle yazılır. 4 KB altı kayıtlar ve eski düz metin kayıtlar aynen okunur. Son yazılandan farksız bir kayıt tekrar yazılmaz (işlem başarısız olursa "yazıldı" sayılmaz), geri dönüş için tutulan JSON kopyaları da içerik değişmediyse yeniden yazılmaz. Bildirim kuyruğu, bastırma kayıtları, `synchronous=FULL`, JSON dışa aktarımı ve fiyat geçmişi değişmedi. Teşhis çıktısında `state_snapshot_stored` (diskteki bayt) eklendi.
- Dikkat (geri dönüş): 4.19.0'dan önceki sürümler sıkıştırılmış kaydı okuyamaz ve takip hafızasını bozuk sayar. `prepare_code_rollback.sh` bu yüzden 4.19.0 öncesi bir sürüme dönmeyi varsayılan olarak reddeder; acil durumda Hermes durdurulup `snapshots` tablosundaki `state.json` ve `latest_price_summary.json` satırları silinirse eski sürüm en çok 60 sn eski JSON kopyalarından açılır. Normal geri dönüş için günlük yedek kullanılır.

## 4.18.0

- Yeni: Hermes'in kendi internet kullanımı ölçülür. Her HTTP yanıtı için site bazında istek sayısı, ağdan inen (sıkıştırılmış) bayt, açılmış bayt ve gönderilen bayt sayılır (Amazon, Hepsiburada, H&M, Zara, Trendyol, Beymen Club, Togg, Pushover ve Telegram kısa link açma). Sayaçlar hermes.db içindeki yeni `traffic` tablosuna gün+site başına tek satır olarak dakikada bir yazılır (30 gün saklanır) ve 10 dakikada bir günlüğe "İnternet kullanımı" satırı düşer. İstatistik sayfasında yeni "İnternet kullanımı · Son 7 gün" bölümü: Bugün, Son 7 gün, Günlük ortalama, En çok kullanan, site başına MB/gün çubuğu ve günlük tablo. İstek sayısı, sıklığı, başlıklar, Amazon kimliği ve tekrar denemeler değişmedi; sayaç hata verirse istek etkilenmez. TLS el sıkışması, DNS ve Telegram'ın kendi (Telethon) bağlantısı sayılmaz. Kod geri dönüşü: `sh tools/prepare_code_rollback.sh ee0bdb4` (4.17.1).

## 4.17.1

- Hariç tut filtresi artık anasayfada, listelerde ve özet kartta eski kayıtlara da uygulanır: kartın filtresine uyan başlıklar (ör. Hepsiburada iPhone 17 Pro Max kartında "2 TB") önbellekteki son sonuçlardan, stok tablosundan ve açılışta yayımlanmış tablodan düşer. Fiyat geçmişi ve takip hafızası silinmez; filtre kaldırılınca kayıtlar geri gelir. Filtre yazıldığı gibi çalışır, büyük/küçük harfe duyarsızdır ("2 TB" ile "2048 GB" eşitlenmez). Amazon önbellek ve istek yolları değişmedi.

## 4.17.0

- SSD'ye gereksiz yazma azaltıldı. Bir okumada yalnız zaman damgaları değiştiyse tüm takip hafızası (yaklaşık 740 KB) artık her okumada veritabanına yazılmaz; en çok dakikada bir ve her çevrim sonunda yazılır. Fiyat satırı, fiyat/hata/uyarı değişiklikleri ve bildirim kuyruğu yine anında kaydedilir. Geri alma için tutulan JSON kopyaları (state.json, latest_price_summary.json vb.) her okumada değil en çok dakikada bir yazılır (durdurma ve çıkışta son hali yazılır).
- Yeni: Hermes'in diske verdiği veri 10 dakikada bir günlüğe "Yazma özeti" olarak yazılır (dosya/tablo bazında MB ve adet), böylece asıl yazıcı sayılarla görülür. Takipler, fiyat geçmişi ve bildirim davranışı değişmedi.

## 4.16.1

- İstatistik sayfası artık anında açılır: sayfa arka planda hazırlanıp bellekten gösterilir (dakikada bir yenilenir, uygulama açılışında önceden hazırlanır; bölüm zaman aşımı olursa 10 sn sonra yeniden denenir; "İstatistik geçmişini sil" önbelleği temizler). İstek sayıları satır satır Python'a çekilmek yerine SQLite içinde toplanır; kullanılmayan istek süre ortancası kaldırıldı. Sayfa içeriği, veri ve bildirimler değişmedi.

## 4.16.0

- Nordbron ve Ben Gurme siteleri desteklenen siteler listesinden kaldırıldı: bu sitelerin linkleri artık "desteklenmeyen site" olarak reddedilir (diğer linkler ve kartlar etkilenmez). Bu sitelere ait okuyucular ve test örnekleri silindi. Ayarlarda bu sitelere ait kart yoktu; veritabanında (hermes.db) ve durum dosyasında kalmış eski satırlara dokunulmadı, uygulama bunları sorunsuz taşır. Arama sayfası takibi Amazon ve Hepsiburada için aynen çalışır. Kod geri dönüşü: `sh tools/prepare_code_rollback.sh 47d8687` (4.15.1); kurulum yedeği <yedek-kimliği> (16 Ekim 2026 18:50 UTC, tam).

## 4.15.1

- İstatistik sayfası takılırsa artık açılır: okumalar, istekler, özet kutuları ve Sorun geçmişi ayrı çalışır, her biri en fazla 8 saniye bekler; biri bitmezse o bölüm boş/uyarı olarak gösterilir, sayfanın geri kalanı yine açılır. Yavaş (1 sn üstü) veya bitmeyen bölümler günlüğe "İstatistik bölümü ..." satırıyla yazılır; böylece takılmanın nedeni günlükten okunabilir. Veri, takipler ve bildirimler değişmedi.

## 4.14.0

- Fiyat grafiğindeki hedef çizgisi artık hedef fiyat değiştikçe basamak yapar: Hermes her kartın hedefini değiştiği anda kaydeder ve yeşil kesikli çizgi o tarihte iner/çıkar. Geçmiş hedef değişiklikleri kayıtlı değildir; kayıt bu sürümle başlar, öncesi için ilk kayıtlı hedef düz devam eder. Hiç değişmeyen hedefte çizgi eskisi gibi düzdür. Takipler, bildirimler ve fiyat verisi değişmedi.

## 4.13.0

- Ürün ayrıntı penceresindeki fiyat grafiği: aynı üründe hem Yeni hem Depo teklifi takipteyse iki ayrı çizgi çizilir (Yeni mavi, Depo turuncu, açıklamalı); zaman aralığı düğmeleri ikisini birlikte keser, üzerine gelince balon iki fiyatı birden gösterir. Tek teklifli ürünlerde grafik aynı kalır. Veri ve bildirimler değişmedi.

## 4.12.0

- Tüm Hermes verisi artık veritabanında (hermes.db) asıl kaynak: Amazon erişim durumu ve çerezleri ile Telegram durumu, görülen mesajlar, hata olayları, hızlı ekleme ve giriş durumu da takip hafızası ve fiyat özeti gibi tek işlemle veritabanına yazılır; fiyat geçmişi, okumalar ve bildirim kuyruğu zaten oradaydı. İlk açılışta mevcut JSON dosyaları veritabanına alınır. JSON dosyaları eski sürüme geri dönüş için yedek olarak yazılmaya devam eder. Takipler, fiyatlar ve bildirim davranışı değişmedi.

## 4.11.3

- İç düzenleme: Amazon sağlayıcı dosyası (676 satır) okuma ritmi (rhythm.py), sayfa önbelleği (pagecache.py) ve arama sonucu eşleştirmesi (matching.py) olarak bölündü. Kod satırları aynen taşındı; Amazon okuma zamanlaması, istek sayıları ve takipler değişmedi.

## 4.11.2

- İç düzenleme: ayar kaydetme işlemleri (silme, güncelleme, toplu kaydetme, ekleme) ve kart doğrulaması küçük fonksiyonlara ayrıldı. Davranış, mesajlar ve veri aynı; ayarlar tarafındaki karmaşıklık uyarıları kapandı.

## 4.11.1

- Tanı için dönen günlük dosyası: /data/hermes.log.jsonl (JSON satırları, 5 × 1 MB). Pi günlüğündeki satırlar aynı gizleme kuralıyla (anahtar/token/parola yok) buraya da yazılır; günlük 100 satırı aşınca eski kayıtlar dosyada kalır. Görünür davranış, takipler ve bildirimler değişmedi.

## 4.11.0

- Son satır içi betik (onay penceresi) statik confirm.js dosyasına taşındı; sayfalarda satır içi betik kalmadı. Görünüm ve davranış aynı; ileride sıkı güvenlik başlığı (CSP) için ön koşul tamamlandı.

## 4.10.0

- Ayarlar'da "Yeni takip ekle" bölümü desteklenen siteleri listeler. Desteklenmeyen bir siteden link içeren kart artık sessizce kaydedilmez: kaydetme durur ve hangi kartta, hangi sitenin desteklenmediği ile desteklenen liste gösterilir. Takip verisi ve okuma davranışı değişmedi.

## 4.9.0

- Kart başına "Bildirim zamanı" (Ayarlar): Her zaman (varsayılan), Yalnız gündüz (08–22), Yalnız akşam (18–23), Yalnız hafta sonu. Pencere dışında fiyat hedefin altında olsa da bildirim gönderilmez ve gönderildi diye işaretlenmez; pencere açılınca ilk okumada fiyat hâlâ uygunsa gider. "90 günün en düşüğü" bildirimi de aynı kurala uyar. Stok dönüşü bildirimi ve sistem uyarılarının sessiz saatleri değişmedi; mevcut kartlar "Her zaman" kalır.

## 4.8.0

- Ayarlar'da toplu kart işlemleri: her kartın başında seçim kutusu; "Toplu işlem" bölümünden seçili kartlar için aktif/pasif yapma, öncelik ve grup atama. İşlem yalnız kart alanlarını doldurur, kalıcı olması için "Değişiklikleri uygula" gerekir (tek yeniden başlatma). Gizli (filtrelenmiş) kartlar seçilmez. Veri ve kayıt yolu değişmedi.

## 4.7.0

- Kart detayındaki fiyat grafiğine zaman aralığı düğmeleri: 7 gün, 30 gün, 90 gün ve Tümü (yalnız geçmişten kısa aralıklar gösterilir). Hedef fiyat çizgisi her aralıkta durur; pencere açılırken geçerli olan fiyattan başlar. Veri ve bildirimler değişmedi.

## 4.6.0

- Yeni "Fırsat geçmişi" sayfası (Araçlar > Fırsat geçmişi): son 30 günde gönderilen bildirimler, yeniden eskiye; her biri için zaman, fiyat ve ürünün bugünkü fiyatı / hâlâ geçerli olup olmadığı. Veri mevcut bildirim kaydından okunur, yeni tablo yoktur; takipler, fiyat geçmişi ve bildirim davranışı değişmedi.

## 4.5.0

- Docker imajından Chromium, chromium-driver, yazı tipi paketi ve Selenium kaldırıldı (imaj küçüldü, güncelleme daha hızlı iner, bellek baskısı düşer). Amazon'un tek seferlik "tarayıcıyla yeniden oku" yedeği kalktı; curl ile okuma başarısız olursa hata olduğu gibi yükselir ve sonraki çevrimde normal akışla yeniden denenir.
- CAPTCHA/429/503 davranışı, Amazon kimliği (curl_cffi Chrome TLS), takipler, fiyat geçmişi ve bildirim hafızası değişmedi.

## 4.4.0

- Günlük özet bildirimi: her gün 09:00'dan sonra (22:00'den önce) bir kez tek Pushover mesajı: son 24 saatte okuma ve hata sayısı, en çok hata veren site, hedefte/altında ürün sayısı ve en iyi 3 ürün. Ayarlar > "Günlük özet" kutusundan kapatılabilir (varsayılan açık).
- CAPTCHA ve HTTP 503/429 molaları özette hata olarak sayılmaz ve anılmaz (bilerek sessiz kalan davranış korunur).
- Takipler, fiyat geçmişi ve bildirim hafızası değişmedi.

## 4.3.0

- Kart detayında "Son 90 gün en düşük" ve "Son 90 gün ortalaması" (süreye göre ağırlıklı, en az 7 günlük geçmiş varken) ve fiyatın bu ortalamanın yüzde kaç altında/üstünde olduğunu söyleyen etiket; fiyat dönemin dibindeyse "dip" yazar. Veri mevcut fiyat geçmişinden gelir.
- Yeni isteğe bağlı kart seçeneği "90 günün en düşüğünde de bildir" (varsayılan kapalı, ayar sayfasında): fiyat hedefin üstünde olsa bile son 90 günün (en az 7 gün geçmişle) en düşüğüne inerse tek bir bildirim gelir; aynı veya daha yüksek fiyatta tekrar etmez. Hedef fiyat bildirimlerinin susturma kayıtlarına ve `hermes_firsat` olayına dokunmaz.
- Takipler, fiyat geçmişi ve bildirim hafızası değişmedi; mevcut kartlarda seçenek kapalıdır.

## 4.2.8

- Site başına takılma uyarısı: bir site 45 dakika (veya en uzun takip aralığının 3 katı) boyunca hiç başarılı okuma yapamazsa Pushover (sessiz saatler dışında) ve Home Assistant kalıcı bildirimi bir kez uyarır; site yeniden okuyunca uyarı kapanır. Önceki sağlık denetimi yalnız hiç ilerlemeyen okuyucuyu (Amazon için 3 saat) yakalıyordu.
- CAPTCHA/HTTP 503 molaları bilerek sessiz kalır; bu uyarıyı tetiklemez. Yeniden başlatma eşiği değişmedi.
- Takipler, fiyat geçmişi ve bildirim hafızası değişmedi.

## 4.2.7

- Amazon: DNS/bağlantı hatasında (ağ kesintisi) Chromium yedek okuması artık denenmez; aynı ağ sorunu tarayıcıda da yaşanır ve sadece CPU/süre harcıyordu. Zaman aşımı ve diğer hatalarda tek seferlik tarayıcı yedeği aynen sürer.
- Hepsiburada: "Premium metni bulundu ama fiyat ayrıştırılamadı" uyarısı ürün başına 30 dakikada bir yazılır (günde ~3.000 satır gürültü). Fiyat okuma davranışı değişmedi.
- Takipler, fiyat geçmişi ve bildirim hafızası değişmedi.

## 4.2.6

- Ayar kaydı veya "Hermes'i yeniden başlat" sonrası, Hermes yeniden başlayınca artık PIN kilit ekranı yerine anasayfa açılır (yeniden başlama bellekteki PIN oturumunu sildiği için eski davranış ayarlar sayfasında kilit gösteriyordu).
- "Yeniden başlatılıyor" ilerleme sayfası PIN istemez (içinde hassas veri yok); Ayarlar ve İstatistik yine PIN ister.
- Ingress ve herkese açık adres aynı davranır. Takipler, fiyat geçmişi ve bildirim hafızası değişmedi.

## 4.2.5

- Ayarlar: silme ve güncelleme artık formdaki takip kimliğiyle eşleşir; sayfa eskimişse (liste başka yerde değişmişse) işlem reddedilir ve "sayfayı yenile" denir. Eski sayfa yanlış takibi silemez veya ezemez.
- Ayar kaydı tek kilit altında yapılır (iki kayıt birbirini ezmez); Telegram hızlı ekleme de aynı kilidi kullanır. Takip kartı sayısı en çok 500.
- PIN doğrulamasının yavaş hesabı kilit dışına alındı; deneme sınırı ve kilit davranışı aynı kaldı.
- Herkese açık adres anahtarı için seçenek dosyası en çok 5 saniyede bir okunur (ayar kaydında hemen yenilenir).
- Telegram kısa bağlantıları: yönlendirme her adımda denetlenir; özel/yerel ağ adreslerine yönlenen bağlantı reddedilir.
- Home Assistant: `hassio_role: manager` kaldırıldı; Hermes artık yalnız kendi `/addons/self/...` ucunu kullanır.
- Veritabanı: açılışta `PRAGMA quick_check`; bozuksa dosya silinmez, log'a net uyarı yazılır. WAL dosyası saatte bir `wal_checkpoint(TRUNCATE)` ile küçültülür.
- Çalışma ölçümü: /runtime çıktısına `storage_bytes` (durum, veritabanı, WAL) ve `database_integrity` eklendi.
- Ölü kod temizliği (/settings/restart.js çift yolu, kullanılmayan session_name alanı) ve ruff bulguları (try-except-pass, zip strict, raise from).
- Panel görünümü, fiyat geçmişi, takipler ve bildirim hafızası değişmedi.

## 4.2.4

- PIN deneme sınırı yüzeye göre ayrıldı: public adresteki yanlış denemeler Home Assistant içinden girişi kilitlemez.
- Public adreste kilit süresi kademeli artar (60 sn, 5 dk, 30 dk); doğru PIN sayacı sıfırlar. Ekrandaki bekleme süresi doğru gösterilir.
- Public ayarlar ekranı HTTP ise sarı uyarı gösterir (Home Assistant içinde gösterilmez).
- Docker temel imajı sabit sürüme alındı (python 3.12.15-slim).
- Fiyat geçmişi, takipler ve Amazon davranışı değişmedi.

## 4.2.3

- Güvenlik: requests kütüphanesi 2.34.2 sürümüne güncellendi.
- Kullanılmayan kod temizlendi.
- Site tespiti yalnız alan adından yapılıyor.
- Herkese açık panelin başka bir sayfaya gömülmesi engellendi (X-Frame-Options ve CSP frame-ancestors).
- Fiyat geçmişi, bildirim hafızası ve Amazon davranışı değişmedi.

## 4.2.2

- Takip kartı silindiğinde, kapatıldığında veya bir bağlantısı kaldırıldığında, o karta ait eski fiyat ve stok satırları Hermes açılışında anasayfa tablosundan temizleniyor. Ayarlardan silmek Hermes'i zaten yeniden başlattığı için tablo bu açılışta güncelleniyor.
- Neden: Eski tablo dosyası açılışta olduğu gibi okunuyor ve her turda yeniden birleştiriliyordu; silinen ürünün satırı hiçbir kart onu sahiplenmediği halde kalıyordu.
- Kalan satırların okuma saati, fiyat geçmişi, min/maks ve bildirim hafızası olduğu gibi korunuyor. Her aktif kartın açılışta bir kez okunması (4.1.1) değişmedi.
- Dosyalar: monitor/summary.py (drop_unconfigured_summary_rows), monitor/cycle.py (açılışta çağrı), tests/test_deleted_watch_rows.py, tests/test_monitor.py.
- Geri alma: önceki sürüme dönüldüğünde tablo dosyası bir sonraki turda kendini yeniden kurar; veri kaybı yok.

## 4.2.1

- Tarama sıklığı 8 kademe oldu: 1 dk, 5 dk, 15 dk, 30 dk, 60 dk, 3 saat, 6 saat ve 12 saat.
- Her çevrim kaldırıldı; mevcut seçimler 1 dk’ya taşınıyor. Diğer süreler, takipler, fiyat geçmişi ve bildirim hafızası korunuyor.
- Renkler en sık taramada kırmızıdan en seyrek taramada yeşile ilerliyor; web ve mobil aynı tanımı kullanıyor.

## 4.2.0

- Anasayfa mevcut haliyle açık kalıyor; ayarlar, istatistikler ve tüm değişiklik işlemleri 4 haneli PIN ile korunuyor.
- Dördüncü rakam girilince PIN otomatik kontrol ediliyor. Yanlış denemeler sınırlanıyor; 15 dakika işlemsizlikte ayarlar kilitleniyor.
- PIN ilk kez ve unutulduğunda yalnız Home Assistant içinden belirleniyor; PIN değişikliği ve yeniden başlatma açık ayar oturumlarını kapatıyor.
- Fiyat geçmişi, takipler ve bildirim hafızası korunuyor. Amazon davranışı değişmedi.

## 4.1.3

- Stokta yok listesi her kartın tamamlanan okumasıyla hemen yenileniyor; eski ve artık geçerli olmayan varyant satırları birikmiyor.
- Sırası gelmeyen kartların stok bilgisi ve gerçek kontrol saati, diğer siteler, fiyat geçmişi ve bildirim hafızası korunuyor.
- Amazon davranışı değişmedi.

## 4.1.2

- Hermes her yeniden açılışta bütün aktif takip kartlarını öncelik süresini beklemeden bir kez tarıyor; sonraki kontroller normal öncelik düzeninde devam ediyor.
- Açılış taramasının başlatılan, tamamlanan ve bekleyen kart sayıları ölçülüyor; fiyat geçmişi ve bildirim hafızası korunuyor.
- Amazon davranışı değişmedi.

## 4.1.1

- İstatistik geçmişini sil butonu başarılı ve başarısız okumaları, ağ ölçümlerini, tur sürelerini ve kapanmış sorun geçmişini birlikte temizliyor.
- Fiyat geçmişi, takipler, bildirim hafızası ve açık sorunlar korunuyor; yeni istatistikler sıfırdan birikiyor.
- Amazon davranışı değişmedi.

## 4.1.0

- Açık sorunlar tek satırda kısa ürün adı, varyant, kısa hata türü ve ürün bağlantısıyla gösteriliyor.
  Kapanan sorunlar ve tekrar sayıları İstatistik sayfasındaki Sorun geçmişinde saklanıyor.
- Kısmi okumalar tam başarıdan ayrılıyor; normal stok yokluğu hata sayılmıyor.
  Uzun süren ürün/varyant sorunları Home Assistant üzerinden bildiriliyor.
- Kapanış bütün çalışanlar için ortak süreyle yönetiliyor; yeni istekler duruyor, bekleyen bildirimler korunuyor.
- Tekrarlanan varyant hata günlükleri özetleniyor; ayrıntılı olay kayıtları korunuyor.
- Amazon davranışı değişmedi.

## 4.0.3

- Uygulamanın bildirdiği sürüm kurulum sürümüyle eşitlendi; canlı kurulum doğrulaması tamamlanabiliyor.

## 4.0.2

- Amazon ürününün satın alma alanında "Normalden yüksek fiyat" uyarısı varsa ürün stokta yok kabul ediliyor.
  Fiyat ve Depo teklifleri okunmuyor; bu durum okuma hatası oluşturmuyor. Diğer varyantların taraması devam ediyor.
- Uyarı kalktığında ürün sonraki planlı kontrolde yeniden fiyat takibine giriyor.

## 4.0.1

- Hata kayıtları ürünün tam adını, kapasite/renk seçeneğini ve doğrudan hatalı varyant bağlantısını koruyor.
  Panel bu bilgileri son hata zamanı ile gösteriyor; hangi ürünün etkilendiği açıkça anlaşılabiliyor.
- Aynı hata çalışma hafızası ve teşhis kaydında bulunuyorsa panelde iki kez gösterilmiyor.
  Eski kayıtlar korunuyor; bilinmeyen ürün adı başka bir varyanttan tahmin edilmiyor.
- Amazon davranışı değişmedi.

### 4.0.1 yayın araçları

- Güncellemeler yeni yedek oluşturmuyor; Home Assistant'ın günlük, tam kapsamlı yedeği doğrulanıp kullanılıyor.
  İstenirse ayrıca yedek alınabilir. Geri dönüş aracı şifreli günlük yedekleri de destekliyor.

## 4.0.0

- İzleme çekirdeği; site planlama, ürün değerlendirme, kalıcı kayıt, bildirim gönderimi ve teşhis olarak ayrıldı.
  Bir sitenin uzun turu diğer sitelerin sonraki kontrolünü bekletmiyor; aynı siteye sıralı erişim korunuyor.
- Fiyat, stok ve Telegram bildirimleri ortak kalıcı kuyrukta gönderiliyor. Geçici kesintiler sınırlı tekrar deneniyor;
  gönderilmeden önce fırsatın güncelliği kontrol ediliyor. Bildirim hafızası servis kabul ettikten sonra işleniyor.
- Çalışma hafızası, fiyat gözlemi ve bildirim niyeti tek SQLite işleminde tutuluyor. Eski geçmiş/kimlikler korunuyor;
  JSON dosyaları geri dönüş için dışa aktarılıyor. Bozuk kritik kayıt sessizce boş hafızaya çevrilmiyor.
- Kartlara kalıcı kimlik veriliyor; ad/hedef düzenlemesi geçmişi ayırmıyor. Bir hatalı kart geçerli takipleri durdurmuyor.
- Ürünle ilişkisi doğrulanmamış genel script fiyatı yolları kaldırıldı; öneri/kampanya bölümleri doğru kapsamda okunuyor.
  Belirsiz fiyat tahmin edilmiyor; kaynak, para birimi, koşul ve okuma zamanı kaydediliyor.
- İş/istek ilişkisi, sürüm, planlanan başlangıç, gecikme, süreler ve toparlanma sonucu kaydediliyor;
  kritik gönderim/çalışma sorunları panelde ve Home Assistant kalıcı bildiriminde görünür.
- Ortak web/mobil arayüzün stil, script ve sayfa şablonu ayrı dosyalara taşındı; kullanılan görünüm korundu,
  kullanılmayan eski stil sınıfları temizlendi. Sistem yükü ölçümü doğru adlandırıldı.
- Yayın aracı tam yedek, kalite/config kontrolü, kurulum, yeni sürümde tamamlanan okuma ve geri dönüşü doğruluyor.
  Bağımsız Home Assistant durma uyarısı tanımı eklendi.
- Yayın öncesi GitHub/otomatik kontrol ve Home Assistant yönetim/yedek yetkileri denetleniyor;
  otomatik kontroller derlenen görüntünün açılışını da doğruluyor.
- Amazon davranışı değişmedi.

## 3.15.4

- Takipteki Depo kartları da (fırsat olmayanlar) tamamen sarı; yazılar, etiketler, fiyat çizgisi ve değişim
  yüzdesi koyu antrasit zeminde/yazıda okunaklı kalır.

## 3.15.3

- Depo fırsat kartları tamamen sarı (DEPO etiketiyle aynı sarı); yazılar, fiyat çizgisi ve etiket koyu antrasit,
  böylece Depo fırsatları diğerlerinden bir bakışta ayrılır.

## 3.15.2

- Ayrıntı penceresindeki fiyat grafiğinde fare (telefonda parmak) bir noktanın üstüne gelince o andaki fiyat
  ve tarih-saat bir balonda görünür; grafikte dikey çizgi ve nokta izler.
- "DEPO" etiketi sarı kalır; varyant etiketleri (512 GB, renk) karışmasın diye arka plana yakın koyu gri
  antrasit tonda ve daha sönük.

## 3.15.1

- Amazon Depo teklifleri artık kartların üzerinde de "DEPO" etiketiyle görünür (fırsat kartlarında site adının
  yanında, takipteki küçük kartlarda fiyatın üstünde); eskiden etiket yalnız açılan pencerede vardı.

## 3.15.0

- Tüm sayfalar aynı tasarım dilinde: İstatistik ve "yeniden başlatılıyor" sayfaları da Özet Tablo ve
  Ayarlar gibi koyu, cam görünümlü bölümler, Sora/Inter yazı tipleri ve neon vurgularla çiziliyor
  (kartlar, grafik, site sağlık çubukları, tablolar, hata dönemleri). Veriler ve işlevler aynı.

## 3.14.0

- Ayarlar sayfası Özet Tablo ile aynı görünümde: koyu tema, Sora/Inter yazı tipleri, cam görünümlü bölümler,
  neon vurgulu düğmeler, canlı arka plan. Form alanları, kartlar ve kaydetme akışı aynı; yalnız görünüm değişti.
  İstatistik sayfası şimdilik eski görünümde.
- Hermes logosu önizlemedeki gibi: dönen renkli halka içinde "H".
- Ayrıntı penceresinde "Tarama sıklığı" kısa yazılır ("Her çevrim", "30 dk", "60 dk", "3 saat", "6 saat").
- Fiyat değişimi yüzdesi ilk kayıtlı fiyata göre hesaplanır; pencerede "İlk kayıtlı fiyat" ve takip başlangıcı
  görünür, yüzdenin üzerine gelince tarih de yazar.

## 3.13.0

- Özet Tablo baştan tasarlandı (koyu tema, yeni yazı tipleri ve renkler, hareketli geçişler; telefonda ve
  bilgisayarda aynı düzen). Tablo yerine kartlar: hedef fiyatın altındaki ürünler üstte "Fırsatlar" kartlarında,
  altında Takipte, Stokta yok ve Telegram sekmeleri. Eski tablodaki tüm veri korunuyor.
- Her kartta site rengi, kısa ad, fiyat, fiyat geçmişi çizgisi, geçmişe göre yüzde değişim ("yeni" yeni
  takip) ve son güncelleme zamanı. Ürün adı sığmayınca sondan kısalır. Aynı takibin birden çok sonucu
  (renk, hafıza) kendi başlığı altında toplanır ve ayıran kısımlar küçük etiketlerle gösterilir.
- Karta dokununca ayrıntı penceresi: güncel fiyat, hedefe yakınlık çubuğu, en düşük/en yüksek, satıcı, stok,
  tarama sıklığı (öncelik noktası), son güncelleme, takip başlangıcı ve fiyat geçmişi grafiği (hedef çizgisiyle).
  Pencere ekrana sığar, kaydırma çubuğu çıkmaz.
- Sitelere göre süzme düğmeleri (yalnız ürünü olan siteler). Sayfa kendiliğinden yenilenirken seçili sekme,
  süzgeç ve açık pencere korunur; giriş animasyonu yalnız ilk açılışta oynar.
- Yazı tipleri (Sora, Inter) uygulamanın içinde; panel dış bağlantı kullanmaz. İstatistik ve Ayarlar sayfaları
  değişmedi. Fiyat geçmişi mevcut `hermes.db` kayıtlarından okunur, veri yapısı değişmedi.

## 3.12.2

- Yeniden başlatırken (düğme veya ayar kaydı) logda çıkan yanıltıcı "yeniden başlatılamadı: timed out" satırı
  kalktı: Home Assistant Hermes'i cevap vermeden kapattığı için bu zaman aşımı beklenen durum; yerine
  "Yeniden başlatma isteği Home Assistant'a iletildi; Hermes kapanıyor." yazılıyor. Gerçek hatalar yine yazılır.

## 3.12.1

- Ayarlar'ın altındaki düğme satırına "Hermes'i yeniden başlat" eklendi (Home Assistant içinde ve public
  sayfada aynı). Onaydan sonra Hermes, Home Assistant üzerinden uygulama olarak yeniden başlar; ayarlar
  değişmez, "yeniden başlatılıyor" sayfası Hermes hazır olunca Ayarlar'a döner.

## 3.12.0

- Öncelikler artık adla değil süreyle: "Her çevrim", "30 dk", "60 dk", "3 saat", "6 saat"
  (her çevrimde, 30 dk'da, 60 dk'da, 3 saatte, 6 saatte bir taranır). Yüksek/orta/düşük kalktı.
- Öncelik rengi beş kademe: kırmızı (her çevrim), turuncu (30 dk), sarı (60 dk), sarı-yeşil (3 saat),
  yeşil (6 saat). Özet Tablo satırlarında ve Ayarlar'daki her kartın başında yuvarlak işaret.
- Bu sürüme geçişte mevcut tüm takip kartları en düşük önceliğe (6 saat) geçer; yeni kartlar
  (Ayarlar ve Telegram hızlı ekleme) "Her çevrim" ile başlar. Kart bir sonraki kayıtta yeni değerle yazılır.
- Kartlardaki eski "kontrol aralığı (dakika)" alanı artık kullanılmıyor; sıklığı yalnız öncelik belirler.

## 3.11.0

- Ayarlar sayfasının en altında "Zamanlama" bölümü: "Çevrim aralığı", "Bekleme süresi min" ve
  "Bekleme süresi maks" (Home Assistant yapılandırmasındaki interval_seconds ve request_delay_*
  ayarları). Değişiklikleri uygula ile diğer ayarlarla birlikte kaydedilir; sınırlar Home Assistant
  ile aynı, min değer maks değerden büyük olamaz.
- Ayarlar'ın altındaki düğmeler tek satırda: Pushover testi, Bildirim Sıfırla, Min/Maks Sıfırla,
  İstatistik (telefonda 2x2).
- Bağlantı testi ("Test" düğmesi, sayfası ve Amazon'un yalnız-tarayıcı okuma seçeneği) tamamen kaldırıldı.

## 3.10.0

- İstatistik sayfasında "Hata dönemleri": bir sitenin birbirine 15 dakikadan yakın engel ve hataları tek
  satırda (saat aralığı, kaç okuma, hangi tür, en sık neden, o sıradaki Pi yükü). 65 ayrı hata yerine
  "19:01–19:56 · Amazon · 65 okuma · Zaman aşımı" görünüyor.
- Başarısız her okuma veritabanına hata metniyle ve o anki işlemci kullanımı ile boş bellekle kaydediliyor;
  aynı bilgi log satırına da yazılıyor. Pi logu kısa olsa da neden kaybolmuyor.
- Tarayıcının sayfa yükleme zaman aşımı artık "Sayfa okunamadı" değil "Zaman aşımı" olarak sayılıyor.
- Hata sayısı sensörü ve Özet Tablo'daki hata kartı, Hermes yeniden başlamadan önce kalan hataları
  göstermiyor; ürün yeniden okunup yine hata verirse hemen görünür.
- İstatistik sayfasının altında "Hata kayıtlarını sıfırla" düğmesi: onay sorusundan sonra tüm engel ve hata
  okumalarını siler, sayaçlar sıfırdan başlar. Başarılı okumalar, sitelerin ağ isteği sayıları (Amazon'un
  bekleme süresi buradan hesaplanıyor) ve ürünlerin güncel hata durumu yerinde kalır.

## 3.9.5

- Özet Tablo'da "Güncel fiyat" ve "Hedef" sütunları artık tüm tablolarda aynı yerden başlıyor:
  Stokta Olmayanlar tablosundaki Hedef, fiyat tablosundaki Güncel fiyat ile aynı hizada.
  Bilgisayar görünümünde sütun genişlikleri sabit; telefon görünümü değişmedi.

## 3.9.4

- "Stokta Olmayanlar" tablosuna "Son güncelleme" sütunu eklendi: ürünün stokta olmadığının en son
  ne zaman doğrulandığı (ör. "12 dk önce", "2 gün önce") görünüyor. Ingress ve herkese açık
  yüzeyde aynı; eski kayıtlarda süre, kayıtlı son stok/okuma zamanından alınıyor.

## 3.9.3

- Pushover testi, Bildirim Sıfırla ve Min/Maks Sıfırla düğmeleri Özet Tablo'dan kalktı; Ayarlar
  sayfasının en altında (onay soruları aynı). Sonuç mesajı Ayarlar sayfasında görünüyor.
- Ayarlar'daki alt düğmelerden "Özet Tablo" kaldırıldı; Hermes logosu zaten oraya gidiyor.

## 3.9.2

- Üst çubukta artık yalnız Hermes logosu ve yanında dişli simgesi var; logo Özet Tablo'ya,
  dişli Ayarlar'a gidiyor (her sayfada, ingress ve herkese açık yüzeyde aynı).
- Özet Tablo, İstatistik ve Test düğmeleri üst çubuktan kalktı; Ayarlar sayfasının en altında duruyor.

## 3.9.1

- Amazon'da istekler arası rastgele bekleme (ayardaki min/max) artık iki isteğin arasındaki süre
  olarak sayılıyor: önceki sayfanın işlenmesi (Pi'de ortalama 3,5 sn) bu süreye dahil. Eskiden bekleme,
  işlemenin üstüne ekleniyordu ve iki istek arası ortalama 6 sn oluyordu. İstekler arasındaki boşluk
  hiçbir zaman çekilen rastgele değerin altına inmiyor.

## 3.9.0

- Amazon'da kırmızı kartın tüm sayfaları (ana sayfa, ikinci el listesi ve her varyant) her arama
  turunda bir kez okunuyor. Tur, listedeki ilk üründen başlayıp son ürünü bitirip yeniden ilk
  ürüne dönene kadar geçen süre; sarı (saatte bir) ve yeşil (3 saatte bir) kartlar sıraları
  geldiği turu uzatıyor. Hızlı ana sayfa döngüsü kalktı: ana sayfalar isteklerin yarısını
  alıyor, varyantlar ise 8-14 dakika bekliyordu. Her kırmızı sayfa şimdi ~5-6 dakikada bir
  güncelleniyor (1-4 sn bekleme ile).
- Tek sayfalık ürünler (varyantsız) Depo şeridinde turda bir kez, varyantlı aileler tarama
  şeridinde okunuyor; iki şerit sırayla istek atıyor. Varyantların eski fiyatını hafızadan
  gösterme kalktı: her tur hepsi yeniden okunuyor.
- Ölçüm satırındaki "ana sayfa aralığı" artık "kart okuma aralığı (tur)": aynı kartın iki okuması
  arasındaki süre.

## 3.8.3

- 3.8.1'de kırmızı kartlar her turda okunmaya başlayınca Depo şeridi istek sırasını sürekli
  kazanıyor ve varyant taraması 5 dakika yerine 10-39 dakikada bir yapılabiliyordu (iPhone 18
  Pro / Pro Max varyantları 14-18 dakika önce güncellenmiş görünüyordu). İki şerit artık
  sırayla istek atıyor; biri doluyken diğeri en fazla bir istek bekliyor.
- Amazon'daki 5 saniyelik sabit istek aralığı kaldırıldı. Ayarlardaki bekleme min/max değeri
  artık her Amazon isteğinden önce (ürün, varyant, ikinci el listesi, arama detayı)
  rastgele ve ondalıklı olarak uygulanıyor; önbellekten gelen sayfa beklemiyor. Başlangıçta
  ve engelden sonra bekleme 2 ya da 4 katına çıkıyor. Bağlantı testi de aynı beklemeyi kullanıyor.
- Kayan pencere istek sınırı 500'den başlıyor, 700'e kadar çıkabiliyor (sabit aralık kalkınca
  istek hızı arttığı için).

## 3.8.2

- Amazon'da kırmızı bir kartın kendi sayfasında fiyat ya da teklif yoksa (stokta değil), sayfa
  artık 5 dakika bekletilmeden her arama turunda yeniden kontrol ediliyor; stoğa dönüşü en geç
  bir tur sonra görülüyor. Sarı ve yeşil kartlarda ve varyantlarda 5 dakikalık sınır aynen duruyor.

## 3.8.1

- Amazon'da kırmızı kartların sabit 60 saniyelik süresi kalktı: kırmızı kartlar her arama
  turunda okunuyor. Tur, listedeki ilk üründen başlayıp son ürünü bitirip yeniden ilk ürüne
  dönene kadar geçen süre; normalde kırmızı kartları okuma süresi kadar, sarı ya da yeşil
  kartların sırası geldiği turlar daha uzun. Çok az kırmızı kart olan listelerde Amazon'u
  yormamak için en sık 20 saniyede bir okunuyor.
- Engel sonrası otomatik hız kademesi artık istekler arası bekleme süresini de uzatıyor
  (kırmızı kartların süreleri sabit olmadığı için yavaşlama buradan geliyor).

## 3.8.0

- Yeni site: Togg konfigüratörü (configurator.togg.com.tr). Kartın `name` alanındaki
  model (örneğin `T10X V2 RWD Uzun Menzil`) sayfanın model listesinde varsa stokta,
  yoksa `Stokta Olmayanlar` bölümünde görünür; stokta olmaması hata sayılmaz. Model
  listeye girdiğinde tek bir stok bildirimi gelir. Okuma sıklığı kartın öncelik
  kategorisine göre; tüm Togg kartları döngü başına tek istek paylaşır. Diğer sitelere
  dokunulmadı.

## 3.7.0

3.6'dan beri 41 saat ve 15.211 Amazon isteğinde hiç engel olmadı; istek hızı dakikada
4,0'dan 6,2'ye çıktığı halde. Engellerin sebebi hacim değil, Hermes'in karışık tarayıcı
kimliğiymiş (3.6.0'da düzeltildi). Bu sürüm hızı önceliğe çeviriyor.

- Öncelik her zaman kategoriden okunuyor, fiyatın hedefe yakınlığına bakılmıyor (3.6'daki
  "hedefe %15 yakın" kuralı kaldırıldı; hedeften uzak kırmızı kartlar 10 dakikada bir
  okunuyordu). Amazon'da kırmızı kartlar 60 saniyede, sarı kartlar saatte, yeşil kartlar
  3 saatte bir okunuyor. Diğer sitelerde sarı saatte, yeşil 3 saatte bir (eskiden 2 ve 6
  saat), kırmızı yine her çevrimde. Ayarlardaki öncelik yazıları güncellendi.
- Otomatik hız kademesi: Amazon engel verirse önce kısa bir mola (5 → 10 → 20 → 30 dakika),
  ardından tüm kategorilerin okuma aralığı 2 katına (ikinci dalgada 4 katına) çıkıyor; her
  10 dakika engelsiz geçince bir kademe gevşiyor ve kimse dokunmadan eski hıza dönüyor.
  Eski "engelden sonra bir saat yarım hız" kalktı; yavaşlatan yalnızca mola ve kademe.
- Kayan pencere istek sınırı 400'den başlıyor, 600'e kadar çıkabiliyor (300 / 500 idi);
  kırmızı kartların 60 saniyelik ritmi eski sınıra sığmıyordu. Eski erişim dosyası sıfırlanır.
- Değişmeyenler: varyant taraması kırmızı kartlarda 270 saniye, tarayıcı kimliği, yeni
  ziyaretçiyle dönüş, engel dalgası günlüğü.

## 3.6.1

- Engelden sonraki 15 dakikalık istek molasında gönderilmeyen bir istek artık yeni bir
  engel sayılmıyor; mola yalnız kalan süre kadar uzuyor, mola basamağı (15 → 30 → 60)
  yükselmiyor. 3.6.0'a geçişte eski kısa mola istek molasından önce bittiği için bu
  durum molayı bir kez 60 dakikaya çıkarmıştı.

## 3.6.0

4 Ekim günlüğündeki 3.130 Amazon isteği ve 60 engel incelendi. Engel sayfaya değil
ziyaretçiye konuyor: engelden hemen sonraki 60 isteğin 43'ü de engellendi. Bu sürüm
bunun için Amazon'a daha az ve daha tutarlı gidiyor.

- İlk engelde tüm Amazon mola veriyor (15 → 30 → 60 dakika). Önceden yalnız engellenen
  kart dinleniyor, diğer kartlar okunmaya devam ettiği için bir dalgada 5–8 engel
  toplanıyordu. Engelden sonra 15 dakika hiç istek gönderilmiyor; diğer şeritte süren
  okuma da bir sonraki isteğinde duruyor. Mola sürerken gelen ikinci bir engel molayı
  uzatmıyor, mola öncesi başlayıp mola sırasında yanıt alan bir okuma da molayı bitirmiyor.
- Hermes kendini tek ve tutarlı bir tarayıcı olarak tanıtıyor: güncel Chrome 146 profili
  (TLS ve başlık sırası), Linux, Türkçe. "Sayfayı zorla yenile" başlıkları ve çelişkili
  "nereden geldim" bilgisi kaldırıldı.
- Moladan sonra Amazon'a yeni bir anonim ziyaretçi olarak dönülüyor; işaretlenen
  ziyaretçinin çerezleri bırakılıyor (yeniden başlatmada da geri yüklenmiyor).
- Yalnız hedefe %15 yakın ya da Depo teklifi olan kartların ana sayfası ~100 saniyede bir
  okunuyor; diğerlerininki 10 dakikada bir. Varyant taraması değişmedi (~270 sn).
- Her engel dalgası için günlükte tek satır: günün kaçıncı dalgası, engel türü (captcha
  formu, HTTP durumu), son 1 saatteki istek sayısı ve önceki engelden beri geçen süre.
  Ölçüm satırı günün engel dalgası sayısını da gösteriyor.

## 3.5.2

- Depo şeridi artık varyant taramasından gerçekten bağımsız. Taraması 270 saniyeden
  eski olan (tarama şeridi pencere sınırında bekliyor olsa bile) bir kartın ana
  sayfasını da okuyor; eski varyantların fiyatlarını kendi hafızasından, gerçek okunma
  zamanıyla gösteriyor. Varyantsız ürünlerin tüm sayfası da Depo şeridinde okunuyor.
  Şerit, turun başında sırası gelmemiş kartlara da bakıyor; böylece uzun bir tur
  boyunca da her kartın ana sayfası ~100 saniyede bir okunuyor (3.5.1'de 39 dakikada
  yalnız 14 depo isteği vardı).
- Depo payı artık boşuna ayrılmıyor: tarama şeridi, Depo'ya son 35 dakikada kullandığı
  kadarını (en az 12 istek, en çok sınırın %28'i) bırakıyor. Eskiden Depo kullanmasa da
  sınırın %28'i boş tutuluyor ve tarama şeridi 151/151'de bekliyordu.
- Aynı turda yeniden okunan bir kart tablodaki eski satırlarının yerine geçiyor; eski,
  daha düşük bir fiyat yeni okunan yüksek fiyatın önüne geçmiyor.
- Erişim molasında yalnız Depo şeridinin okuduğu kartlar tablodan kaybolmuyor ve mola
  satırı dakikada bir yazılmaya devam ediyor.
- Ölçüm satırı tarama şeridinin sınırını ve Depo şeridinin son 35 dakikadaki istek
  sayısını gösteriyor.

## 3.5.1

- Yeniden başlatma Amazon'un istek sayımını sıfırlamıyor: açılışta son 35
  dakikanın istekleri (ve son 1 saatin istek/engel sayısı) veritabanından geri
  yükleniyor. Önceden açılıştan hemen sonra gelen bir engel, yalnız açılıştan
  beri sayılan istekleri (ör. 240 yerine 47) eşik olarak kaydediyordu.
- "Amazon ölçüm" satırı artık uzun bir varyant turu sürerken de 10 dakikada bir
  yazılıyor; önceden yalnız tur başında yazıldığı için 20 dakikayı aşan
  boşluklar oluyordu.
- Bekleme süreleri, engel kuralları, istek sınırının kuralları ve fiyat okuma
  değişmedi.

## 3.5.0

- Amazon'da Depo şeridi ayrıldı. Ürün sayfası ve ikinci el listesi okumaları artık
  varyant taramasından bağımsız, kendi iş parçacığında dönüyor: uzun bir varyant
  taraması sürerken bile her ürünün ana sayfası ~100 saniyede bir yeniden okunuyor.
  Tarama kendi şeridinde kendi hızında sürüyor. Aynı kart aynı anda yalnız bir
  şeritte okunur.
- İki şerit tek istek bütçesini paylaşır: istekler tek tek ve Depo önce gider, kayan
  pencere ortaktır (Depo hepsini kullanabilir, tarama Depo'nun henüz kullanmadığı
  %28'lik payı hariç tutar ve Depo yer beklerken kenara çekilir), bir engel iki
  şeridi de durdurur, karantina ve iki farklı sayfa kuralı aynen geçerlidir.
- Depo şeridi her okumada sayfayı yeniden indirir; aynı turda taramanın daha önce
  indirdiği sayfa ona asla önbellekten verilmez.
- Ölçüm satırına ana sayfa aralığı (medyan/p90) ve şerit başına istek sayısı eklendi.

## 3.4.0

İstatistik sayfası baştan tasarlandı.

- Merkezdeki ölçü artık "kontrol sıklığı": yüksek öncelikli bir ürün tipik
  olarak kaç dakikada bir okunuyor. Eski "çevrim süresi", site sıraları ve
  öncelikler yüzünden 1 saniye ile 19 dakika arasında oynadığı için
  kaldırıldı.
- Üstte dört kutu: kontrol sıklığı, son tur, başarı oranı, engel ve hata.
- Tek bir "Son 24 saat / Son 7 gün" düğmesi tüm sayfayı değiştiriyor.
- Grafik: saat ya da gün başına bir çubuk; çubuğun üstünde o dilimdeki engel
  ve hata sayısı.
- Her site için bir kart: başarılı / engel / hata renk çubuğu, kontrol
  sıklığı, okuma süresi, son okuma; Amazon'da ağ isteği dökümü.
- Engel ve hata türleri tablosu: captcha, 503, 429, zaman aşımı, bağlantı
  hatası, sayfa okunamadı, diğer; site başına sayı ve en son ne zaman
  görüldüğü. Bunun için her okumada hata türü ve hangi kartın okunduğu da
  kaydediliyor (önceki kayıtlarda bu bilgi boş).
- Günlük geçmiş en altta, kapalı duruyor. Tek tek tur listesi kaldırıldı.
- Telefonda kutular ikişerli, grafik yana kaydırılabiliyor.

## 3.3.1

- Tek bir sayfanın engeli artık tüm Amazon'u durdurmuyor. Tüm Amazon yalnızca iki
  FARKLI sayfa art arda engellenirse mola veriyor (3 → 6 → 12 → 20 dk). Bir sayfa
  tek başına engellenirse ilk engelde yalnız o turdaki okuması bitiyor, 6 saat içinde
  ikinci engelde 30 dk, üçüncüde 60 dk yalnız o kart dinleniyor; diğer kartlar
  okumaya devam ediyor. Engellenen kart tablodan kaybolmuyor, son fiyatı okunma
  zamanıyla kalıyor. Yakın zamanda engellenmiş kart turda en sona sıralanıyor; böylece
  moladan sonraki yoklama cevap veren bir sayfaya gidiyor.
- Pencere sınırı engel başına düşmüyor: yalnız ilk engelde bir kez %85'e iner (en az
  200), sonraki engeller yalnız eşiği kaydeder; engelsiz her saatte %5 yeniden
  yükselir (en çok 500). 3.3.0'ın gece düşürdüğü sınır (119) açılışta 300'e sıfırlandı.
- Depo şeridi (ürün sayfası okumaları) pencere sınırının %20 üstüne kadar okuyabilir;
  varyant taramaları yüzünden pencere dolsa da Depo okumaları yavaşlamaz.

## 3.3.0

- Amazon engeli azaltıldı. İlk CAPTCHA/503'te artık tüm Amazon kartları durur
  (kart başına değil); mola 3 → 6 → 12 → 20 dakika, her molanın sonunda tek bir
  yoklama isteği atılır. Yoklama engellenirse bir üst basamağa çıkılır, bir
  okuma başarılı olunca merdiven baştan başlar. Mola sürerken kartlar son
  fiyatlarını göstermeye devam eder.
- Kayan istek penceresi: son 35 dakikada en çok 300 Amazon isteği. Sınır, engelsiz
  her saatte (pencere sınıra yaklaşmışsa) %5 yükselir (en çok 500); engel
  gelince o anki pencere sayısı "eşik" olarak kaydedilir, sınır eşiğin %85'ine
  iner ve orada sabit kalır. Engelden sonra ilk saat, ayrıca her açılışta ilk
  10 dakika yarım hızla (istek aralığı iki katı) çalışılır. Sınır, eşik ve yarım
  hız süresi yeniden başlatmada kaybolmaz (`/data/amazon_access.json`).
- Amazon çerezleri `/data/amazon_cookies.json` dosyasında saklanır; yeniden
  başlatma Amazon'a yeni bir ziyaretçi gibi görünmez.
- Ürün sayfası ve ikinci el (Depo) listesi her ~100 saniyede, varyant taraması
  ~270 saniyede bir okunur. Taramalar arasında diğer varyantların son fiyatları
  gerçekte okundukları zamanla gösterilir; bu fiyatlar yeni fiyat noktası ya da
  yeni bildirim sayılmaz. Hızlı okumalar uzun taramalardan önce yapılır.
- Hariç tut filtresine takılan varyant sayfası bir kez okunup komşuları 15–45
  dakika hatırlanır; sayfa her turda yeniden istenmez (loglarda isteklerin
  %43'ü 1 TB / 2 TB sayfalarıydı).
- Log: 10 dakikada bir `Amazon ölçüm:` satırı (pencere, sınır, eşik, anlık
  istek/dk, son 60 dk istek ve engel, Depo kontrolü ve doğrulanan teklif sayısı).

## 3.2.3

- Sayfa betiklerinin adresine sürüm eklendi. Tarayıcı eski sürümün betiğini
  bir gün boyunca önbellekten kullanmaya devam ediyordu; bu yüzden İstatistik'te
  bir güne dokunmak çevrimleri yüklemeyebiliyordu.

## 3.2.2

- İstatistik sayfası artık yalnız gün özetlerini gönderiyor; bir günün tek tek
  çevrimleri o güne dokununca yükleniyor (JavaScript yoksa "Tüm çevrimler"
  bağlantısı ayrı sayfada açar). Grafik aynı görünüyor ama her yatay nokta
  için yalnız en uzun çevrimi çiziyor. Sayfa çok daha hızlı açılıyor.
- Hiçbir kart okunmayan turlar (sırası gelen kart yok ya da hepsi Amazon
  koruma beklemesinde) artık çevrim istatistiğine girmiyor; Özet'teki çevrim
  süresi son gerçek turu gösteriyor. Eski sürümlerden kalan bu tür kısa
  kayıtlar veritabanından bir kez temizlendi (`cycle_history.json`'daki
  asılları duruyor).

## 3.2.1

- Amazon kartları koruma beklemesindeyken geçen kısa turlar da loga artık
  başlık yazmıyor; başlık yalnız gerçekten bir kart okunduğunda çıkıyor.
  Bekleme satırı ("... atlandı (captcha) | kalan=...") dakikada bir aynen
  görünmeye devam ediyor.

## 3.2.0

- Fiyat geçmişi ve çevrim istatistikleri artık bir SQLite veritabanında
  (`hermes.db`) tutuluyor. İlk açılışta mevcut geçmiş otomatik aktarılıyor;
  eski JSON dosyaları silinmiyor ve `state.json` aynen yazılmaya devam ediyor,
  böylece eski sürüme dönmek mümkün. Fiyat her değiştiğinde bir kayıt
  ekleniyor (ileride ürün başına fiyat grafiği için).
- İstatistik sayfasında yeni "Site ölçümleri" bölümü: son 24 saat ve 7 gün için
  her sitede kaç okuma yapıldığı, kaçının başarılı olduğu, kaçında koruma
  (captcha/503/429) veya hata çıktığı ve tipik süre. Amazon için her isteğin
  ayrı dökümü (captcha, 503, 429, tarayıcı yedeği).
- Boşta geçen kısa turlar loga artık yazılmıyor; fiyat tablosu yalnız
  değiştiğinde ya da en fazla yarım saatte bir yazılıyor. Hata ve koruma
  satırları aynen kalıyor.

## 3.1.2

- İstatistik sayfası 5 dakikada bir güncelleniyor (yedi günlük özet olduğu
  için daha sık gerekmiyor); Özet sayfası 15 saniyede bir. Grafik dakikaya
  sabitlendi, böylece değişmeyen istatistik yeniden gönderilmiyor.

## 3.1.1

- Canlı güncelleme veri değişmediyse sayfayı yeniden göndermiyor; İstatistik
  sayfası birkaç MB olduğu için bu önemli. Büyük sayfalar sıkıştırılarak
  gönderiliyor, telefonda daha az veri harcanıyor.

## 3.1.0

- Özet ve İstatistik sayfaları artık her dakika baştan yüklenmiyor; veriler
  15 saniyede bir yerinde güncelleniyor. Açtığın gruplar açık kalıyor, sayfa
  kaydırdığın yerden oynamıyor. Sekme arka plandayken istek gitmiyor. Hem
  Home Assistant içindeki panelde hem public adreste aynı şekilde çalışıyor;
  JavaScript kapalıysa eskisi gibi dakikada bir yenileniyor.
- Hepsiburada ayrıştırıcısı (tek dosyada 1.431 satır) konu başlıklarına göre
  beş dosyaya bölündü: ortak parçalar, fiyatlar, varyantlar, arama ve ürün
  sayfası. Davranış birebir aynı; bakım ve hata ayıklama kolaylaştı.

## 3.0.1

- Home Assistant sensörleri yalnızca içerikleri değiştiğinde güncelleniyor;
  `sensor.hermes_son_tur` en fazla dakikada bir yazılıyor. Böylece boşta geçen
  kısa çevrimler Home Assistant veritabanına her birkaç saniyede kayıt yazmıyor.

## 3.0.0

Hermes baştan yeniden düzenlendi. Takip kartların, fiyat geçmişi, bildirim
hafızası, Telegram oturumu, ayar anahtarları ve adresler aynı kalır; veri
dosyalarının biçimi değişmediği için 2.5.48'e geri dönmek mümkündür.

**Yeni**

- Her site kendi sırasında kontrol ediliyor. Amazon yavaşladığında veya
  korumaya girdiğinde Hepsiburada, Zara ve diğerleri artık beklemiyor. Her
  sitenin (Amazon dahil) tek bir sırası ve kendi istek aralığı var.
- Home Assistant'ta Hermes sensörleri: `sensor.hermes_firsat_sayisi`
  (fırsatların listesiyle), `sensor.hermes_son_tur`, `sensor.hermes_hata_sayisi`.
  Her fırsat bildiriminde `hermes_firsat` olayı tetikleniyor; HA
  otomasyonlarında ve panolarında kullanılabilir. Pushover aynen çalışıyor.

**Düzeltmeler**

- Panel ve izleyici artık tek uygulama. "Bildirim Sıfırla" ikinci bir tarama
  başlatıp durum dosyasına aynı anda yazmıyor; sıfırlama taramalar arasında
  uygulanır ve hemen yeni bir kontrol başlar.
- Ayarlarda bir hata olduğunda Hermes kapanmıyor: panel açık kalır, hata ana
  ekranda görünür ve Ayarlar'dan düzeltilebilir.
- Beklenmeyen bir hata tüm izlemeyi durdurmuyor; o çevrim kaydedilip sonraki
  çevrimde devam edilir. Home Assistant watchdog'u Hermes donarsa onu yeniden
  başlatır.
- Pushover anlık olarak cevap vermezse okunan fiyat artık hata sayılıp
  tablodan silinmiyor; bildirim bir sonraki okumada yeniden denenir.
- Ben Gurme'de "stok geri geldi" bildirimi gönderilen turda ürünün fiyatları
  da tabloya yazılıyor (önceden o tur boş kalıyordu).
- Telegram bağlantısı koparsa dinleme kendiliğinden yeniden bağlanıyor.
- Ayarlar'da "Kayıtlı Mesajlar'dan hızlı takip ekleme" kutusunun işareti
  kaldırıldığında özellik gerçekten kapanıyor.
- Dosyalar kesintiye dayanıklı yazılıyor, public panel anahtarı güvenli
  karşılaştırılıyor, kapanışta Chromium temiz kapatılıyor.

**Yapı**

- Her mağaza kendi okuyucusunda hem indirme hem ayrıştırma yapıyor; ana akış
  mağazadan bağımsız.
- Ingress ve public panel tek ortak yönlendiriciden çalışıyor; bütün sayfalarda
  aynı menü var.
- Amazon ölçüm/deney kodları (okuyucu karşılaştırmaları, tarayıcı erken okuma
  ve kapsam denetimi, aşama süresi ölçümleri) kaldırıldı. Amazon'un koruma ve
  bekleme kuralları aynen korunuyor; tarayıcı yedeği sayfanın tam yüklenmesini
  bekliyor.
