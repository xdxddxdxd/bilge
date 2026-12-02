# Teknik kararlar

## İlk tahta temsili

64 kare dizisi hamle üretiminde denetlenebilirliği ve geri alma testlerini kolaylaştırır. Bitboard dönüşümü, ölçülen bir darboğaz ve eşdeğer Perft sonuçları gerektirir.

## Ham ve türetilmiş veri

Sıkıştırılmış JSONL insan tarafından incelenebilir ve parça bazında doğrulanabilir. PGN gösterim, eğitim setleri ise manifestten türetilen çıktılardır. Her biri kendi biçim ve üretici sürümüne sahip olabilir.

## GitHub arşivi

Özel depoda Git geçmişi küçük manifestleri, Release ekleri ise arşiv ve model dosyalarını tutar. Yerel ya da uzak dosya kimliği içerik özetiyle doğrulanır. Kaggle'daki kaynak kodu okuma ve arşiv yazma yetkileri ayrı amaçlardır.

## Ölü konum

Kesin materyal durumları doğrudan tanınır. Kapalı konumları çözmek için tekrar ve yarım hamle sınırları çıkarılmış daha geniş bir konum grafiği taranır. Bu grafikte bile mat yoksa gerçek oyunda da mat yoktur. Canlılık için yasal mat dizisi bulunması gerekir. Kısa arama ve sabit tohumla seçilen yasal yollar ek tanıklar bulabilir. Bu yollar kural denetiminin iç konumlarıdır ve arşivlenecek self-play maçları oluşturmaz. Kesin arama matın önceliğini, otomatik bitişleri ve mevcut tekrar geçmişini hesaba katar. Beraberlik talebinin kullanılması isteğe bağlı olduğundan ulaşılabilirlik hesabı talebin kullanılmadığı devam yollarını da inceler.

Tahtada iki şah ile iki ila dört hafif taş kaldığında ek bir arama, yasal hamle kurallarıyla doğrulanan yakın köşe matı düzenlerine doğru devam yollarını önceliklendirir. Aday düzenler mevcut taşları ve fillerin kare rengini korur. Öncelik yalnızca kanıt arama sırasını belirler. Canlılık için gerçek bir mat konumuna ulaşılması gerekir ve arama, 75 hamle veya beş tekrar nedeniyle sona eren dalları genişletmez.

Arama bütçesi dolduğunda durum `undetermined` olur. PGN'de oynanmış yasal bir mat dizisi kendi geçmişi için doğrudan canlılık kanıtıdır. Çözümlenemeyen oyun sonları ve varyantlar kabul raporunda açık kalır. [FIDE Satranç Kuralları](https://handbook.fide.com/chapter/E012023)
