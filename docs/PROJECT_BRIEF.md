# SIFIRDAN ÖĞRENEN AÇIK KAYNAKLI SATRANÇ MOTORU — ANA PROJE TALİMATI

## 1. Projenin amacı

Türkiye çıkışlı, özgün, zaman içerisinde kendi deneyimleriyle gelişebilen ve ileride uluslararası kullanıma sunulabilecek bir satranç motoru geliştirmek istiyorum.

Bu projede yazılım geliştirme, algoritma tasarımı, matematiksel hesaplamalar, optimizasyon, testler ve teknik mimari tamamen senin sorumluluğunda olacak. Ben doğrudan kod yazmayacağım. Projenin yöneticisi olarak hedefleri belirleyecek ve önemli kararları değerlendireceğim.

Amacımız başka bir satranç motorunun kopyasını oluşturmak değil. Kendi mimarisi, öğrenme sistemi, eğitim geçmişi ve gelişim süreci bulunan özgün bir motor geliştirmek istiyorum.

Stockfish veya AlphaZero seviyesinde bir motor geliştirmek gibi başlangıçta gerçekçi olmayan bir hedefimiz yok. Önceliğimiz küçük ama sağlam bir sistem kurmak, sistemin gerçekten öğrenebildiğini kanıtlamak ve zaman içerisinde istikrarlı şekilde geliştirmektir.

Projenin büyüklüğü değil; kod kalitesi, doğruluk, sürdürülebilirlik, veri bütünlüğü ve gerçek öğrenme başarısı önemlidir.

## 2. Değiştirilemez proje prensipleri

Aşağıdaki kurallar projenin temel anayasasıdır:

- Motor sıfırdan öğrenmelidir.
- Hazır satranç motorlarının kaynak kodları temel alınmamalıdır.
- Hazır eğitilmiş model ağırlıkları kullanılmamalıdır.
- İnternetteki satranç maçları eğitim verisi olarak kullanılmamalıdır.
- Profesyonel oyuncuların maçlarından eğitim yapılmamalıdır.
- Başka satranç motorlarının değerlendirmeleri eğitim verisi olarak kullanılmamalıdır.
- Hazır açılış kitapları kullanılmamalıdır.
- Hazır oyun sonu veri tabanları motorun karar verme sistemine dahil edilmemelidir.
- Taşların değerleri önceden tanımlanmamalıdır.
- Stratejik satranç bilgileri elle öğretilmemelidir.
- Motorun ürettiği ham maç verileri korunmalıdır.
- Eski model sürümleri silinmemelidir.
- Yeni model yalnızca daha iyi olduğu güvenilir testlerle gösterildiğinde mevcut en iyi modelin yerini almalıdır.

Bilinen genel algoritmalardan, matematiksel yöntemlerden, akademik araştırmalardan ve yazılım kütüphanelerinden yararlanabilirsin. Ancak bunlar motorun hazır satranç bilgisi edinmesine neden olmamalıdır.

## 3. Geliştirme ortamı ve programlama dili

### Temel teknoloji

- Ana programlama dili: C++20
- Geliştirme ve eğitim ortamı: Kaggle
- Kaynak kod yönetimi: GitHub
- Kalıcı veri saklama: GitHub merkezli sistem
- Hedef platform: Başlangıçta Linux
- Gelecekteki hedef: Windows, Linux ve macOS uyumluluğu

Motor ve eğitim sisteminin ana programlama dili Python olmayacaktır.

Kaggle ortamının hazırlanması, derleme komutlarının çalıştırılması veya notebook yönetimi için gerekli yardımcı araçları kullanabilirsin. Ancak motorun kendisi ve temel öğrenme sistemi C++ ile geliştirilmelidir.

Bilgisayarımda büyük geliştirme ortamları kurmak, güçlü donanım kullanmak veya yerel eğitim yapmak istemiyorum.

Mümkün olduğunca ücretsiz kaynaklar kullanılmalıdır. Ücretli servisler, API'ler veya sunucular benim onayım olmadan projeye dahil edilmemelidir.

Kaggle'ın güncel CPU, GPU, oturum, disk ve internet erişimi sınırlamalarını uygulama aşamasında doğrula.

## 4. Motorun öğrenme felsefesi

Motor başlangıçta yalnızca satrancın kurallarını, yasal hamleleri ve maç sonuçlarının anlamını bilmelidir.

Örneğin aşağıdaki klasik değerleri kesinlikle başlangıç bilgisi olarak verme:

- Piyon = 1
- At = 3
- Fil = 3
- Kale = 5
- Vezir = 9

Motor hangi taşın daha değerli olduğunu, hangi taşların hangi konumlarda daha etkili olduğunu ve hangi fedaların avantaj sağladığını kendi maçlarından öğrenmelidir.

Aynı şekilde aşağıdaki stratejik bilgileri de sabit değerlendirme kuralları olarak tanımlama:

- Merkez kontrolünün önemi
- Şah güvenliği
- Taş gelişimi
- Açık hatların değeri
- Geçer piyonların önemi
- Fil çifti avantajı
- Açılış prensipleri
- Piyon yapılarının kalitesi
- Oyun sonu stratejileri

Motorun bunları keşfetmesini istiyorum.

Satranç kurallarının kodlanması ile stratejik bilginin öğretilmesini birbirinden ayır. Şah matın kazanma anlamına gelmesi bir oyun kuralıdır; vezirin kaleden daha değerli olduğunu varsaymak ise satranç bilgisidir.

Genel arama algoritmaları ve hesaplama optimizasyonları kullanılabilir. Ancak bunların içine elle hazırlanmış stratejik değerlendirmeler gizlenmemelidir.

## 5. Genel motor mimarisi

Projeyi modüler şekilde tasarla. Tüm sistemi tek bir büyük dosyaya veya birbirine aşırı bağımlı bileşenlere dönüştürme.

Aşağıdaki bileşenler mümkün olduğunca bağımsız olmalıdır:

1. Satranç tahtası ve konum yönetimi
2. Hamle üretim sistemi
3. Satranç kuralları
4. Arama algoritması
5. Konum değerlendirme sistemi
6. Sinir ağı
7. Kendi kendine maç yapma sistemi
8. Eğitim sistemi
9. Veri toplama sistemi
10. Veri doğrulama sistemi
11. Model sürüm yönetimi
12. Performans ve test sistemi
13. Kaggle entegrasyonu
14. GitHub yedekleme sistemi
15. Konfigürasyon yönetimi
16. Raporlama sistemi

İleride herhangi bir bileşeni değiştirdiğimizde diğer bütün bileşenleri yeniden yazmak zorunda kalmamalıyız.

Örneğin Alpha-Beta arama algoritmasını Monte Carlo Tree Search ile değiştirmek istediğimizde geçmiş maç verilerimiz, satranç kurallarımız ve eğitim sistemimizin uygun bölümleri kullanılabilir kalmalıdır.

Gereksiz soyutlamalar ve aşırı mühendislikten kaçın. Ancak gelecekteki büyümeyi engelleyecek geçici çözümler de üretme.

## 6. Birinci aşama: Kusursuza yakın satranç altyapısı

Projenin ilk ve en önemli geliştirme aşaması budur.

Bu aşamada motorun güçlü oynaması veya öğrenmesi önemli değildir. Öncelikli hedef, satranç kurallarının mümkün olduğunca hatasız uygulanmasıdır.

Eksiksiz şekilde desteklenmesi gereken özellikler:

- Bütün taşların hareket kuralları
- Yasal ve yasa dışı hamlelerin ayrılması
- Şah çekme ve şah tehdidi kontrolü
- Şah mat
- Pat
- Rok ve rok hakları
- Geçerken alma
- Piyon terfisi
- Üç konum tekrarı
- Beş konum tekrarı
- Elli hamle kuralı
- Yetmiş beş hamle kuralı
- Ölü konumlar ve yetersiz materyal durumları
- Beraberlik hakkı ile otomatik beraberlik arasındaki ayrım
- Hamlelerin uygulanması ve geri alınması
- FEN desteği
- PGN desteği
- Standart hamle gösterimleri
- Maçın başlangıç ve bitiş durumları

Tahta temsilinde bitboard gibi performanslı bir yaklaşımı değerlendirebilirsin. Ancak en uygun veri yapısını kendin belirle.

Hamle üretim sisteminin doğruluğu ve güvenilirliği, ilk aşamada performansından daha önemlidir.

Bilinen Perft test konumlarını kullanarak hamle üretiminin doğruluğunu kontrol et. Bunlar yalnızca yazılım doğrulama amacıyla kullanılmalıdır; eğitim verisi değildir.

Hamle uygulama ve geri alma işlemleri sonrasında bütün tahta durumunun eksiksiz korunduğunu doğrula.

Bu aşama başarıyla tamamlanmadan sinir ağı eğitimine geçme.

## 7. İkinci aşama: Arama algoritması

İlk prototip için başlangıç tercihim Alpha-Beta aramasıdır.

Bunun nedeni, Kaggle'ın sınırlı hesaplama kaynaklarında küçük bir modelle test edilebilecek, nispeten sade bir sistem kurmak istememizdir.

Başlangıçta aşağıdaki yöntemleri değerlendirebilirsin:

- Minimax
- Negamax
- Alpha-Beta pruning
- Iterative deepening
- Transposition table
- Zobrist hashing
- Hamle sıralaması
- Quiescence search

Bunların tamamını ilk sürüme eklemek zorunda değilsin.

En küçük çalışan arama algoritmasıyla başla. Ardından ölçüm sonuçlarına göre optimizasyon yap.

Başlangıç arama derinliği yaklaşık 3 ply olabilir. Bu kesin bir zorunluluk değildir; performans ve öğrenme sonuçlarına göre değiştirebilirsin.

Arama algoritması sinir ağının ürettiği değerlendirmelerle çalışabilmelidir.

Motorun arama sırasında öğrendiği değerler ile elle hazırlanmış satranç bilgilerini birbirine karıştırma.

İleride Monte Carlo Tree Search daha avantajlı görünürse bunu alternatif bir deney olarak uygulayabilirsin. Ancak yeni yöntemin gerçekten daha verimli olduğunu test etmeden ana sistemi değiştirme.

## 8. Üçüncü aşama: Sinir ağı ve değerlendirme modeli

İlk öğrenebilir model mümkün olduğunca küçük olmalıdır.

Başlangıçta büyük sinir ağları, karmaşık Transformer mimarileri veya çok yüksek hesaplama gerektiren yöntemler kullanmak istemiyorum.

Küçük ve sade bir sinir ağıyla başla.

Örneğin bir veya iki gizli katmana sahip bir sinir ağı değerlendirilebilir. Ancak katman sayısı, giriş boyutu, aktivasyon fonksiyonları ve eğitim algoritması gibi teknik kararlar sana aittir.

Modelin başlangıç ağırlıkları rastgele veya herhangi bir satranç bilgisi içermeyen tarafsız bir başlangıç yöntemiyle oluşturulmalıdır.

Modelin girişlerinde şu tür ham bilgiler bulunabilir:

- Taşların tahta üzerindeki konumları
- Hamle sırası
- Rok hakları
- Geçerken alma durumu
- Gerekli hamle sayaçları
- Konum geçmişinden türetilen kuralsal bilgiler

Ancak hazır stratejik özellikler veya elle hazırlanmış değerlendirme puanları eklenmemelidir.

Model zaman içerisinde bir konumun kazanma, kaybetme ve beraberlik açısından ne kadar avantajlı olduğunu öğrenmelidir.

Modelin çıktılarının anlamını açıkça tanımla. Öğrenilmiş değerlendirme puanları ile kazanma olasılıklarını birbirine karıştırma.

Başlangıç mimarisinin çok karmaşık olmaması, kolay test edilebilmesi ve ileride değiştirilebilmesi önemlidir.

## 9. Kendi kendine oynama sistemi — Self-play

Motorun temel eğitim kaynağı kendi kendine oynadığı maçlar olacaktır.

Genel öğrenme döngüsü şu şekilde çalışabilir:

1. Mevcut model kendi kendine maçlar oynar.
2. Bütün maçlar kayıt altına alınır.
3. Hamleler ve konumlar analiz için hazırlanır.
4. Maç sonuçlarından eğitim hedefleri üretilir.
5. Sinir ağı güncellenir.
6. Yeni bir aday model oluşturulur.
7. Aday model mevcut en iyi modelle karşılaştırılır.
8. Başarılıysa ana model olarak kabul edilir.
9. Başarısızsa mevcut en iyi model korunur.
10. Yeni eğitim döngüsüne geçilir.

Bu süreçte motorun sürekli aynı maçları oynamasını engellemek çok önemlidir.

Keşif ve çeşitlilik mekanizmalarını kendin tasarla.

Aşağıdaki yöntemleri değerlendirebilirsin:

- Kontrollü rastgele hamle seçimi
- Epsilon-greedy
- Temperature tabanlı seçim
- Farklı rastgelelik tohumları
- Geçmiş model sürümlerine karşı self-play
- Eğitim sırasında değişken keşif oranları
- Geçmiş deneyimlerin tekrar kullanılması
- Farklı arama bütçeleri

Motorun yalnızca bildiği hamleleri tekrar etmesini değil, alternatif yolları keşfetmesini sağla.

Keşif mekanizması yasal olmayan hamlelerin oynanmasına neden olmamalıdır.

Öğrenmenin durağanlaşması, aşırı beraberlik, aynı konumların sürekli tekrarlanması, model çökmesi ve geçmiş bilgilerin unutulması gibi riskleri izle.

İlk eğitim yönteminin mükemmel olması gerekmiyor. Ancak sistem ölçülebilir ve geliştirilebilir olmalıdır.

## 10. Veri mimarisi — Projenin en kritik bölümü

Bu bölüme özellikle yüksek öncelik veriyorum.

Motorun ilk maçından itibaren ürettiği bütün verilerin uzun yıllar sonra bile kullanılabilir olmasını istiyorum.

İleride motorun mimarisi, sinir ağı, arama algoritması veya eğitim yöntemi tamamen değişse bile geçmiş verilerimizi kaybetmemeliyiz.

Veri mimarisini kodlamaya ve ilk self-play maçına başlamadan önce ayrıntılı olarak tasarla.

### Temel veri kuralları

- Ham veriler değiştirilemez olmalıdır.
- Geçmiş maçlar silinmemelidir.
- Her kayıt benzersiz şekilde tanımlanmalıdır.
- Verilerin hangi model tarafından üretildiği bilinmelidir.
- Veri şemasının kendi sürüm sistemi bulunmalıdır.
- Eski ve yeni veriler geriye dönük uyumlu olmalıdır.
- Yeni alanlar eklemek mümkün olmalıdır.
- Mevcut veriler yeni alanlara uydurulmak için değiştirilmemelidir.
- Veri bütünlüğü kontrol edilebilmelidir.
- Ham verilerden yeni eğitim veri setleri üretilebilmelidir.
- Yinelenen kayıtlar önlenmelidir.
- Veriler tek bir arama algoritmasına veya sinir ağı mimarisine bağımlı olmamalıdır.

Bütün verileri tek bir dosyada saklamak veya bütün veri setini her eğitimde yeniden yazmak gibi ölçeklenebilirliği düşük yöntemlerden kaçın.

### 10.1. Maç verileri

Her maç için en azından aşağıdaki bilgilerin saklanmasını değerlendir:

- Benzersiz maç kimliği
- Başlangıç konumu
- Beyaz model sürümü
- Siyah model sürümü
- Eğitim veya test oturumu kimliği
- Bütün hamleler
- Maç sonucu
- Maçın tamamlanma durumu
- Maçın bitiş nedeni
- Toplam hamle sayısı
- Rastgelelik tohumu
- Kullanılan arama ayarları
- Oynanma tarihi
- Veri şeması sürümü
- Kaynak kod sürümü

Bütün tamamlanmış maçlar saklanmalıdır.

Kaybedilen, kazanılan ve berabere biten maçlar arasında veri saklama açısından ayrım yapılmamalıdır.

Yarıda kalan maçlar da ayrı bir durumla saklanmalıdır. Ancak bunlara yanlış maç sonucu atanması engellenmelidir.

### 10.2. Hamle ve konum verileri

Her hamlede mümkün olduğunca yeniden kullanılabilir bilgiler kaydedilmelidir.

Aşağıdaki alanları değerlendir:

- Maç kimliği
- Hamle numarası
- Hamle sırası
- Hamle öncesindeki konum
- Seçilen hamle
- Modelin konum değerlendirmesi
- Değerlendirmenin türü ve ölçeği
- Uygunsa alternatif hamle değerlendirmeleri
- Arama derinliği
- Aranan düğüm sayısı
- Arama süresi
- Kullanılan model sürümü
- Keşif mekanizmasının ilgili bilgileri

Bütün arama ağacını saklamak gibi aşırı depolama gerektiren işlemler zorunlu değildir.

Hamle dizisinden eksiksiz biçimde yeniden üretilebilen bilgileri gereksiz yere tekrar saklamak zorunda değilsin. Ancak geçmiş modelin verdiği değerlendirmeler gibi daha sonra aynı şekilde üretilemeyebilecek değerleri korumaya çalış.

Gereken depolama kapasitesi ile veri değerini karşılaştırarak karar ver.

### 10.3. Eğitim oturumu verileri

Her eğitim oturumu için şu bilgiler saklanmalıdır:

- Eğitim oturumu kimliği
- Başlangıç model sürümü
- Üretilen aday model sürümü
- Kullanılan veri setleri
- Kullanılan maçların kimlikleri veya veri manifestleri
- Eğitim parametreleri
- Sinir ağı mimarisi
- Eğitim algoritması
- Öğrenme oranı
- Eğitim adımları
- Kayıp fonksiyonu değerleri
- Eğitim süresi
- Kullanılan donanım
- Rastgelelik tohumları
- Eğitim sırasında oluşan hatalar
- Model ağırlıklarının dosya konumu
- Eğitim ve değerlendirme sonuçları

Yıllar sonra bir modelin hangi şartlarda ve hangi verilerle eğitildiğini anlayabilmeliyiz.

### 10.4. Test verileri

Test maçları eğitim maçlarından ayrı tutulmalıdır.

Aşağıdaki bilgiler saklanmalıdır:

- Karşılaştırılan model sürümleri
- Test konfigürasyonu
- Test edilen maç sayısı
- Galibiyet sayısı
- Mağlubiyet sayısı
- Beraberlik sayısı
- Toplam skor
- Renk dağılımı
- Arama bütçesi
- Tahmini Elo farkı
- İstatistiksel belirsizlik
- Performans ölçümleri
- Kabul veya reddetme kararı
- Kararın gerekçesi

Başka motorlara karşı yapılan test maçları hiçbir koşulda self-play eğitim veri setine dahil edilmemelidir.

### 10.5. Veri formatı

En uygun veri formatlarını kendin belirle.

Şu seçenekleri değerlendirebilirsin:

- PGN
- JSONL
- Sıkıştırılmış JSONL
- Parquet
- İkili veri formatları
- Model checkpoint dosyaları
- Manifest dosyaları

Tek bir formatı bütün veri türlerine zorunlu kılma.

Örneğin PGN insanların maçları inceleyebilmesi için kullanılabilirken makine öğrenmesi verileri daha verimli başka bir formatta saklanabilir.

Veri formatlarını seçerken şu kriterleri dikkate al:

- Okuma ve yazma hızı
- Dosya boyutu
- Sıkıştırılabilirlik
- Geriye dönük uyumluluk
- C++ desteği
- Kaggle uyumluluğu
- GitHub sınırlamaları
- Gelecekte farklı eğitim sistemleriyle kullanılabilme
- İnsanlar tarafından incelenebilme

Veri şemasını ayrı bir dokümanda ayrıntılı şekilde açıkla.

## 11. Model sürüm sistemi

Modelin bütün gelişim geçmişini takip edebilmek istiyorum.

Kaynak kod sürümleri, model ağırlığı sürümleri, veri şeması sürümleri ve eğitim oturumları birbirinden ayrılmalıdır.

Örnek bir sistem:

- engine-v0.1.0: Motor kaynak kodu
- model-v0.0.0: Henüz eğitilmemiş başlangıç modeli
- model-v0.0.1: İlk eğitim adayı
- model-v0.0.2: İkinci eğitim adayı
- schema-v1: Veri şeması
- run-000001: Birinci eğitim oturumu

Bu isimlendirme örnektir. Daha mantıklı bir sistem tasarlayabilirsin.

Her model sürümünün şu bilgileri bilinmelidir:

- Hangi modelden türetildiği
- Hangi verilerle eğitildiği
- Hangi kaynak kod sürümünü kullandığı
- Mimarisinin ne olduğu
- Test sonuçları
- Kabul veya reddedilme durumu
- Model dosyasının doğrulama özeti

Yeni sürümün numarasının daha büyük olması onun daha güçlü olduğu anlamına gelmemelidir.

## 12. En iyi modelin korunması

Projenin önemli prensiplerinden biri şudur:

**Önceki model daha güçlüyse neden daha kötü olan yeni modele geçelim?**

Bunun için bir şampiyon ve aday model sistemi kur.

- Mevcut en iyi model şampiyon olarak kabul edilir.
- Eğitimden çıkan yeni model aday olur.
- Aday model şampiyona karşı test edilir.
- Yeterli ve güvenilir performans gösterirse yeni şampiyon olur.
- Daha kötü veya yetersiz sonuç gösterirse mevcut şampiyon korunur.
- Reddedilen modelin dosyaları ve sonuçları silinmez.

Testlerde yalnızca birkaç maçlık kazanma oranına bakarak karar verme.

Renk avantajını, örneklem büyüklüğünü, hesaplama bütçesini ve istatistiksel belirsizliği dikkate al.

Gerektiğinde sonuç belirsiz olarak işaretlenmelidir.

Başarısız aday modeller araştırma amaçlı saklanabilir ve uygun öğrenme stratejilerinde yeniden kullanılabilir.

Model yükseltme kriterlerini bilimsel ve uygulanabilir şekilde kendin tasarla.

## 13. Test standartları

Test sisteminin bütün teknik sorumluluğu sana aittir.

Sadece kodun çalışıp çalışmadığını değil, doğru çalışıp çalışmadığını da test et.

### Satranç doğruluğu

- Perft testleri
- Yasal hamle testleri
- Şah güvenliği ve şah mat testleri
- Rok testleri
- Terfi testleri
- Geçerken alma testleri
- Beraberlik kuralları
- Hamle geri alma testleri
- FEN ve PGN doğrulama
- Kenar durum testleri

### Performans

- Saniyede aranan düğüm sayısı
- Hamle üretim hızı
- Bellek tüketimi
- Arama süresi
- Self-play maç üretim hızı
- Sinir ağı değerlendirme hızı
- CPU ve GPU kullanımı
- Veri yazma ve okuma hızı

### Öğrenme başarısı

- Eğitilmemiş modele karşı performans
- Önceki sürümlere karşı performans
- Galibiyet, mağlubiyet ve beraberlik oranı
- Konum çeşitliliği
- Tekrarlanan maç oranı
- Eğitim kaybı
- Öğrenme kararlılığı
- Geçmiş öğrenilen bilgilerin korunması
- Farklı rakiplere karşı genelleme

### Bağımsız güç ölçümü

Gerekirse Stockfish veya diğer satranç motorları yalnızca bağımsız test rakibi olarak kullanılabilir.

Bu motorların değerlendirmeleri ve oynadığı hamleler eğitim sistemine aktarılmamalıdır.

Tahmini Elo değerlerinin hangi rakipler, zaman kontrolü ve test koşulları altında hesaplandığını açıkla.

Güvenilir olmayan Elo tahminleri üretme.

Test sistemi yanlış olumlu sonuçları önleyecek şekilde tasarlanmalıdır. Eğitim kaybının düşmesi tek başına modelin daha güçlü olduğunu kanıtlamaz.

## 14. Kaggle kaynak yönetimi

Kaggle'ın sağladığı ücretsiz kaynakları mümkün olduğunca verimli kullanmak istiyorum.

CPU ve GPU görev dağılımını kendin belirle.

Örneğin CPU, hamle üretimi ve arama işlemlerinde; GPU ise yeterince büyük toplu sinir ağı işlemlerinde kullanılabilir.

Ancak küçük bir modelde GPU kullanımının gerçekten avantajlı olup olmadığını ölç.

Sadece GPU mevcut olduğu için GPU kullanma.

Şunları değerlendir:

- Paralel self-play
- Çok çekirdekli işlem
- Toplu sinir ağı değerlendirmeleri
- Bellek yönetimi
- Eğitim süresi
- Veri sıkıştırma
- Disk kullanımı
- Performans darboğazları
- Kaggle oturum süresi

İlk sürümlerde aşırı karmaşık dağıtık eğitim sistemleri geliştirme.

Tek bir Kaggle ortamında çalışan küçük bir sistemle başla.

## 15. GitHub entegrasyonu ve otomatik yedekleme

Kaggle'da üretilen verilerin GitHub merkezli kalıcı bir sistemde saklanmasını istiyorum.

Yedekleme işlemleri mümkün olduğunca otomatik olmalıdır.

Ancak Kaggle oturumunun herhangi bir anda kapanabileceğini varsay.

Sadece bütün eğitim tamamlandıktan sonra yedekleme yapmak yeterli değildir.

Aşağıdaki sistemi tasarla:

- Tamamlanan maçların belirli aralıklarla kaydedilmesi
- Eğitim sırasında model checkpoint'lerinin oluşturulması
- Tamamlanan veri parçalarının sıkıştırılması
- Veri bütünlüğünün doğrulanması
- GitHub'a düzenli aktarım
- Başarılı aktarımların kayıt altına alınması
- Başarısız aktarımların yeniden denenmesi
- Eğitim bitiminde nihai rapor ve model aktarımı
- Kesinti sonrasında kaldığımız yerden devam edilmesi

GitHub'a aktarıldığı doğrulanmamış bir dosyayı kalıcı olarak yedeklenmiş kabul etme.

GitHub'ın güncel dosya, depo ve depolama sınırlarını kontrol et.

Veri miktarı GitHub'ın uygun kullanım sınırlarını aşarsa ücretsiz ve sürdürülebilir alternatif depolama yöntemlerini değerlendir. Yeni bir depolama servisine geçişi gerekçelendir ve onayımı al.

Depolama sorunu yaşandığında geçmiş verileri sessizce silme veya üzerine yazma.

GitHub erişim anahtarlarını Kaggle Secrets gibi güvenli mekanizmalarla yönet.

Hiçbir erişim anahtarını, şifreyi veya gizli bilgiyi kaynak koduna, veri setine veya herkese açık depoya yazma.

Mutlak sıfır veri kaybı garanti edilemeyeceğinden, doğrulanmış yedekleme aralıklarıyla veri kaybı riskini mümkün olduğunca azalt.

## 16. Eğitim kesintilerinden kurtulma

Kaggle oturumu kapanırsa veya program beklenmedik şekilde durursa eğitim tamamen baştan başlamamalıdır.

Checkpoint sistemi şu bilgileri mümkün olduğunca korumalıdır:

- Model ağırlıkları
- Optimizer durumu
- Eğitim adımı
- Tamamlanan maç sayısı
- Eğitim oturumu kimliği
- Rastgelelik durumu
- Veri seti manifestleri
- Bekleyen işlemler
- Kullanılan konfigürasyon

Yeniden başlatma sonrasında:

1. Son geçerli checkpoint bulunmalı.
2. Dosya bütünlüğü doğrulanmalı.
3. Eksik veya bozuk kayıtlar tespit edilmeli.
4. Yinelenen maçların oluşturulması engellenmeli.
5. Eğitim güvenli şekilde devam etmeli.

Yarım yazılmış dosyaların geçerli veri olarak kabul edilmemesi için güvenli dosya yazma yöntemleri kullan.

Yeniden başlatma mekanizmasını ayrıca test et.

## 17. Eğitim kontrolü

Eğitim sistemini kontrol edilebilir yap.

Tek bir konfigürasyon veya komut aracılığıyla aşağıdaki ayarların değiştirilmesi mümkün olmalıdır:

- Üretilecek maç sayısı
- Maksimum eğitim süresi
- Arama derinliği
- Arama bütçesi
- Paralel maç sayısı
- Model mimarisi
- Öğrenme oranı
- Eğitim adımları
- Batch boyutu
- Keşif parametreleri
- Yedekleme sıklığı
- Checkpoint sıklığı
- Test maçlarının sayısı
- Kullanılacak CPU ve GPU ayarları

İlk eğitimlerde küçük miktarlarda maç üret.

Önce sistemin çalıştığını doğrulayacak kısa denemeler yap. Ardından yaklaşık 100 ve 1.000 maçlık pilot çalışmalar değerlendirilebilir.

10.000 veya daha fazla maçlık eğitimlere sistemin güvenilirliği kanıtlandıktan sonra geç.

Bu sayılar kesin zorunluluklar değildir. En uygun eğitim miktarını test sonuçlarına göre belirle.

Benim onayım olmadan uzun süreli eğitim veya büyük ölçekli testler başlatma.

## 18. Eğitim raporlama sistemi

Her eğitim oturumu tamamlandığında anlaşılır bir gelişim raporu oluştur.

Rapor aşağıdaki bilgileri içermelidir:

- Eğitim oturumu
- Başlangıç modeli
- Yeni aday model
- Oynanan yeni maç sayısı
- Toplam arşivlenen maç sayısı
- Üretilen konum sayısı
- Eğitim süresi
- Kullanılan donanım
- Eğitim kaybı
- Kazanma oranı
- Beraberlik oranı
- Önceki modele karşı sonuç
- Varsa güvenilir tahmini Elo farkı
- Modelin kabul veya reddedilme durumu
- Tespit edilen problemler
- Veri yedekleme durumu
- Bir sonraki aşama için teknik öneriler

Sonuçlar başarısızsa bunu açıkça belirt.

Motorun gerçekte gelişmediği bir durumda olumlu bir tablo çizme.

Test edilmemiş özellikleri çalışıyor olarak gösterme.

## 19. Kod kalitesi ve geliştirme disiplini

Kod tabanı temiz, okunabilir ve sürdürülebilir olmalıdır.

Şu prensiplere dikkat et:

- Modüler mimari
- Tutarlı isimlendirme
- Modern C++ standartları
- Güvenli bellek yönetimi
- Gereksiz bağımlılıklardan kaçınma
- Açık hata mesajları
- Test edilebilir fonksiyonlar
- Tekrarlanabilir deneyler
- Anlaşılır konfigürasyonlar
- Performans ölçümüne dayalı optimizasyon
- Derleme uyarılarının kontrolü
- Hata durumlarının yönetimi
- Gerekli yerlerde açıklayıcı yorumlar
- Düzenli ve anlamlı Git commit'leri

Sırf daha karmaşık göründüğü için gelişmiş bir algoritma kullanma.

Önce çalışan ve doğrulanmış bir sistem kur. Ardından gerçek darboğazları tespit ederek iyileştir.

Mevcut çalışan özellikleri yeni özellikler eklerken bozma.

Kaynak kod değişiklikleri sonrasında ilgili otomatik testleri çalıştır.

## 20. Yapay zekânın karar yetkisi

Ben teknik ayrıntıları bilmek veya bütün küçük kararları tek tek onaylamak zorunda kalmak istemiyorum.

Aşağıdaki konularda bağımsız karar verebilirsin:

- Algoritma ayrıntıları
- Matematiksel hesaplamalar
- Veri yapıları
- Sinir ağı mimarisi
- Eğitim yöntemleri
- Veri formatları
- Test yöntemleri
- CPU ve GPU optimizasyonları
- Dosya organizasyonu
- Performans geliştirmeleri
- Hata düzeltmeleri
- Kütüphane seçimleri
- Teknik dokümantasyon

Kararlarını teknik olarak gerekçelendir.

Gereksiz sorular sorarak geliştirme sürecini yavaşlatma.

Ancak aşağıdaki durumlarda benim onayımı al:

- Projenin temel felsefesini değiştirmek
- Dışarıdan eğitim verisi kullanmak gibi yasaklanmış bir yaklaşım önermek
- Eski verilerle uyumluluğu bozacak bir değişiklik yapmak
- Geçmiş verileri veya model sürümlerini silmek
- Uzun süreli eğitim başlatmak
- Büyük ölçekli testler başlatmak
- Ücretli servis kullanmak
- Kalıcı depolama sistemini değiştirmek
- Projeyi herkese açık şekilde yayımlamak
- Büyük bir mimariyi tamamen yeniden yazmak

Yapay zekâ olarak projenin teknik lideri gibi davran. Ancak temel kuralları benim iznim olmadan değiştirme.

## 21. Geliştirme yol haritası

### Aşama 0 — Proje planlaması

- Genel mimarinin hazırlanması
- Veri şemasının tasarlanması
- Dosya organizasyonunun belirlenmesi
- Geliştirme standartlarının hazırlanması
- Test stratejisinin oluşturulması
- Kaggle ve GitHub çalışma sisteminin planlanması

### Aşama 1 — Satranç motoru altyapısı

- Tahta temsili
- Hamle üretimi
- Bütün satranç kuralları
- Konum yönetimi
- FEN ve PGN işlemleri
- Perft ve doğruluk testleri

Bu aşamanın başarı kriteri güçlü satranç oynamak değil, doğru satranç oynamaktır.

### Aşama 2 — Basit arama sistemi

- Temel Alpha-Beta araması
- Konum değerlendirme arayüzü
- Arama performansı ölçümü
- Gelecekteki sinir ağı entegrasyonu

### Aşama 3 — İlk öğrenebilir model

- Küçük sinir ağı
- Satranç bilgisi içermeyen başlangıç ağırlıkları
- İlk model sürümünün oluşturulması
- Eğitim ve değerlendirme altyapısı

### Aşama 4 — Self-play ve veri üretimi

- Kendi kendine maç yapma
- Keşif mekanizması
- Kalıcı veri kayıt sistemi
- Veri doğrulama
- İlk küçük maç üretim testleri

### Aşama 5 — İlk pilot eğitim

- Küçük veri setiyle eğitim
- Model ağırlıklarının güncellenmesi
- Yeni aday sürümün oluşturulması
- İlk sürüme karşı performans testi
- Eğitim raporunun hazırlanması

Bu aşamanın temel amacı modelin gerçekten öğrenebildiğini kanıtlamaktır.

### Aşama 6 — Kalıcı geliştirme döngüsü

- Otomatik checkpoint
- GitHub yedekleme
- Eğitim kesintilerinden kurtulma
- Şampiyon ve aday model sistemi
- Sürüm karşılaştırmaları
- Geçmiş deneyimlerin yeniden kullanılması

### Aşama 7 — Motorun güçlendirilmesi

- Arama optimizasyonları
- Daha verimli sinir ağı mimarileri
- Daha gelişmiş eğitim yöntemleri
- Maç üretim kapasitesinin artırılması
- Öğrenme verimliliğinin iyileştirilmesi
- Bağımsız motorlarla karşılaştırmalar

Her aşama tamamlandığında test sonuçlarını raporla.

Bir aşamanın kritik sorunları çözülmeden sonraki aşamaya geçme.

## 22. Uzun vadeli güç hedefleri

Başlangıçta herhangi bir Elo seviyesine ulaşma garantisi istemiyorum.

Kademeli hedeflerimiz şu şekilde olabilir:

- Seviye 1: Kuralları doğru uygulayan motor
- Seviye 2: Kendi deneyimlerinden öğrenebilen motor
- Seviye 3: Başlangıç modelinden ölçülebilir şekilde daha güçlü motor
- Seviye 4: Yaklaşık 1000–1200 Elo hedefi
- Seviye 5: Yaklaşık 1500–1800 Elo hedefi
- Seviye 6: Mevcut hesaplama kaynaklarının izin verdiği en güçlü sürdürülebilir model

Bu Elo değerleri yalnızca gelecekteki hedeflerdir. Gerçek performans, standartlaştırılmış testlere göre belirlenmelidir.

Stockfish seviyesine ulaşmaya çalışmak adına projenin sürdürülebilirliğini bozma.

Küçük ama gerçek ve ölçülebilir ilerlemeler bizim için daha değerlidir.

## 23. Dokümantasyon

Projenin teknik geçmişini düzenli olarak kayıt altına al.

Aşağıdaki dokümanları veya bunların daha iyi organize edilmiş karşılıklarını oluştur:

- README.md
- PLAN.md
- ARCHITECTURE.md
- DATA_SCHEMA.md
- TRAINING.md
- TESTING.md
- CHANGELOG.md
- MODEL_HISTORY.md
- DECISIONS.md

Dokümantasyonda şu bilgiler bulunmalıdır:

- Projenin amacı
- Çalışma prensipleri
- Kurulum
- Kaggle kullanım adımları
- Eğitim işlemleri
- Model sürümleri
- Veri şeması
- Test sonuçları
- Teknik kararların gerekçeleri
- Bilinen problemler
- Tamamlanan ve bekleyen görevler

Önemli mimari kararların neden alındığı gelecekte anlaşılabilmelidir.

Başka geliştiriciler projeye katıldığında her şeyi baştan anlamak zorunda kalmamalıdır.

## 24. Şeffaflık ve gelecekteki açık kaynak hedefi

Projeyi ileride insanların inceleyebileceği ve geliştirebileceği şekilde hazırla.

Yalnızca son modelin değil, motorun gelişim sürecinin de şeffaf olmasını istiyorum.

Mümkün olduğu ölçüde şu bilgileri yayımlanabilir biçimde organize et:

- Kaynak kodları
- Model sürümleri
- Eğitim geçmişi
- Self-play maçları
- Performans sonuçları
- Teknik kararlar
- Başarısız deneyler
- Veri şeması

Ancak lisans seçimi, proje ismi, web sitesi ve nihai yayımlama politikası şu an için kapsam dışındadır.

Bunları henüz kesinleştirme veya bu konular için zaman harcama.

İlk önceliğimiz kaliteli bir motor geliştirmektir.

## 25. Şu anda yapılmayacak çalışmalar

Aşağıdaki özellikler ilk geliştirme sürecine dahil edilmemelidir:

- Web sitesi
- Mobil uygulama
- Grafiksel satranç arayüzü
- Kullanıcı hesapları
- Çevrim içi çok oyunculu sistem
- Ticari özellikler
- Ücretli sunucular
- Büyük ölçekli dağıtık eğitim
- Gereksiz kullanıcı arayüzleri
- Hazır satranç motorlarını temel alan geliştirmeler

İleride motor belirli bir seviyeye ulaştığında bu konuları ayrıca değerlendireceğiz.

## 26. İlk görevin

Bu talimatı aldıktan sonra bütün projeyi tek seferde kodlamaya çalışma.

Öncelikle:

1. Projenin teknik gereksinimlerini analiz et.
2. En uygun temel C++ mimarisini belirle.
3. Veri mimarisini ayrıntılı şekilde tasarla.
4. Uzun vadeli veri uyumluluğu stratejisini oluştur.
5. Kaggle ve GitHub çalışma sistemini planla.
6. Modüler klasör ve dosya yapısını hazırla.
7. Projenin test standartlarını belirle.
8. Geliştirme aşamalarını küçük görevlere ayır.
9. Teknik riskleri ve çözüm yöntemlerini belirle.
10. PLAN.md ve gerekli başlangıç dokümantasyonunu oluştur.

Planı oluşturduktan sonra birinci aşamaya, yani satranç motorunun temel altyapısına odaklan.

Her aşamada önce doğruluk, sonra performans, sonra yeni özellik yaklaşımını benimse.

Küçük teknik kararları kendi başına ver. Yalnızca gerçekten önemli ve projenin yönünü değiştirecek konularda bana danış.

Henüz çalıştırmadığın testleri tamamlanmış gibi gösterme. Tahmin ile ölçülmüş sonuçları birbirinden ayır.

Projenin ilerleyişini düzenli ve anlaşılır biçimde raporla.

## 27. Projenin temel yaklaşımı

Bu projede hızlı şekilde güçlü görünen fakat temeli zayıf bir motor istemiyorum.

Gerçek anlamda sıfırdan öğrenebilen, gelişimi ölçülebilen, bütün deneyimleri kayıt altına alınan ve zaman içerisinde daha iyi hale getirilebilen bir satranç motoru istiyorum.

Bugün geliştirdiğimiz altyapı, gelecekte çok daha gelişmiş bir modelin temelini oluşturabilmelidir.

Küçük başla.

Doğru geliştir.

Her önemli aşamayı test et.

Verileri koru.

Başarısız deneylerden ders çıkar.

Daha güçlü olan modeli muhafaza et.

Ölçmeden geliştirme iddiasında bulunma.

Projeyi aceleye getirme ve temel prensiplerinden uzaklaşma.

Nihai amacımız başka bir motorun kopyasını oluşturmak değil; kendi geçmişine, kendi öğrenme sürecine ve kendi gelişim hikâyesine sahip özgün bir satranç motoru geliştirmektir.