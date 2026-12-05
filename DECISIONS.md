# Teknik kararlar

## İlk tahta temsili

64 kare dizisi hamle üretiminde denetlenebilirliği ve geri alma testlerini kolaylaştırır. Bitboard dönüşümü, ölçülen bir darboğaz ve eşdeğer Perft sonuçları gerektirir.

## Ham ve türetilmiş veri

Sıkıştırılmış JSONL insan tarafından incelenebilir ve parça bazında doğrulanabilir. PGN gösterim, eğitim setleri ise manifestten türetilen çıktılardır. Her biri kendi biçim ve üretici sürümüne sahip olabilir.

## GitHub arşivi

Özel depoda Git geçmişi küçük manifestleri, Release ekleri ise arşiv ve model dosyalarını tutar. Yerel ya da uzak dosya kimliği içerik özetiyle doğrulanır. Kaggle'daki kaynak kodu okuma ve arşiv yazma yetkileri ayrı amaçlardır.

## Ölü konum

Kesin materyal durumları doğrudan tanınır. Kapalı konumları çözmek için tekrar ve yarım hamle sınırları çıkarılmış daha geniş bir konum grafiği taranır. Bu grafikte bile mat yoksa gerçek oyunda da mat yoktur. Canlılık için yasal mat dizisi bulunması gerekir. Kısa arama ve sabit tohumla seçilen yasal yollar ek tanıklar bulabilir. Bu yollar kural denetiminin iç konumlarıdır ve arşivlenecek self-play maçları oluşturmaz. Kesin arama matın önceliğini, otomatik bitişleri ve mevcut tekrar geçmişini hesaba katar. Beraberlik talebinin kullanılması isteğe bağlı olduğundan ulaşılabilirlik hesabı talebin kullanılmadığı devam yollarını da inceler.

Tahtada iki şah ile iki ila beş hafif taş kaldığında ek bir arama, yasal hamle kurallarıyla doğrulanan yakın köşe matı düzenlerine doğru devam yollarını önceliklendirir. Aday düzenler mevcut taşları ve fillerin kare rengini korur. Öncelik yalnızca kanıt arama sırasını belirler. Canlılık için gerçek bir mat konumuna ulaşılması gerekir ve arama, 75 hamle veya beş tekrar nedeniyle sona eren dalları genişletmez.

Tahtada yalnızca şahlar ve en az altı at olduğunda köşe matı hedefi iki şah ile gereken iki atın karelerini belirler. Aynı renkteki atlar, iki farklı at kullanılacak şekilde hedeflere atanır. Arama, bu kareleri kapatan atları ve matı engelleyebilecek savunmaları arama önceliğini belirlerken hesaba katar. Canlılık denetimi tahtadaki tüm taşlarla oynanan yasal bir mat dizisine dayanır.

Bütün piyonların önünde rakip piyon bulunduğunda az hafif taşlı arama, piyonları yerinde tutarak şah ve hafif taş hamlelerini inceler. Aday köşe düzeni aramayı sıralar. Yasal hamleler ve gerçek mat, piyonların tahtadaki etkisiyle değerlendirilir.

Çok sayıda at ve fil içeren piyonsuz konumlarda aday düzenler bir hafif taş çiftiyle oluşturulur. Filler kare rengine göre gruplanır. Arama bütçesi birkaç köşe matı adayı arasında paylaşılır. Her adayın denendiği tahtada bütün taşlar yer alır.

Bütün piyonların önü rakip piyonla kapalıysa gevşetilmiş konum grafiği aynı toplam bütçeden daha büyük pay kullanır. Bu seçim, hareket edebilen taş bulunan kapalı grafikleri tüketmek için yapılır. Şahlar ve piyonlarla sınırlı tahta için kısa mat aramasına piyon hamlesiyle başlayan beş yarım hamlelik ek bir deneme ayrılır. Taş alma ve terfi hamleleri bu denemede yasal oyun geçmişiyle izlenir.

Piyonlar karşılıklı bloke olduğunda, taşların erişebileceği kareler hareketli taşlar birbirini engellemiyormuş gibi hesaplanır. Piyonların alınması, piyonların taş alması ve herhangi bir şah tehdidi bu genişletilmiş hareket alanında bile mümkün değilse konum ölüdür. Rok hakkı veya geçerken alma hedefi mevcutsa bu ispat atlanır. Sonuç kesinleşmezse konum grafiği aramasına devam edilir.

İki şahın yanında en fazla dört taş bulunduğunda, piyon sürüşleri ve terfiden sonra kale veya vezirle kurulan köşe matı düzenleri yasal mat yolunu aramak için kullanılabilir. Arama, derinliği yarım hamle sayacından ayrı izler. Terfi ve piyon sürüşü yasal olarak sayacı sıfırlar. Yalnızca kurallara uygun bir devam gerçekten matla biterse konum canlı olarak doğrulanır.

Arama bütçesi dolduğunda durum `undetermined` olur. PGN'de oynanmış yasal bir mat dizisi kendi geçmişi için doğrudan canlılık kanıtıdır. Çözümlenemeyen oyun sonları ve varyantlar kabul raporunda açık kalır. [FIDE Satranç Kuralları](https://handbook.fide.com/chapter/E012023)

İlerleyebilen piyonların bulunduğu konumlarda bütçe yeterliyse tekrarlanabilir yasal yürüyüş erken denenir. Yalnızca ulaşılan yasal mat canlılık kanıtıdır. Yürüyüş başarısız olursa önceki kanıt aramaları korunur ve erken yürüyüşte harcanan düğümler aynı toplam bütçeden düşülür. Alpha-Beta bildirilen hamleyle beraberlik talebini, geçmiş üçüncü tekrara veya sayaç elli hamleye izin verdiğinde tarar.

## Hızlı kural modu (P0)

Tam mat ulaşılabilirliği ispatı self-play süresinin neredeyse tamamını alıyordu. Toplu self-play ve değerlendirme `--dead-check material` kullanır: ölü konum yalnızca yetersiz materyalle biter; mat, pat, beş tekrar, 75 hamle ve beraberlik talepleri aynen uygulanır. Gerçekte ölü olan diğer konumlar tekrar veya hamle sayacıyla yine beraberlikle sonuçlanır; yalnızca maç uzar ve bitiş nedeni farklı olur. CLI varsayılanı tam moddur. Eski kayıtlar ve PGN doğrulaması değişmez.

## Değerlendirme boyutu (P0)

Tek taraflı %95 Hoeffding sınırı 6 çiftten azıyla %50'yi geçemez. Varsayılan 200 çifttir.
