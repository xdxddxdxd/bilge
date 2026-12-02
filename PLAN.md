# Geliştirme planı

Proje yöneticisinin [ana talimatı](docs/PROJECT_BRIEF.md) bağlayıcıdır. Bu plan iş sırasını ve aşama geçiş koşullarını tanımlar. C++20 ve Linux ilk hedeftir. Geliştirme ve eğitim Kaggle'da yürütülebilir. Kaynak kodu ve ilk kalıcı arşiv özel GitHub deposunda tutulur.

## Aşama 0 — Planlama

- Veri sözleşmesini, dosya biçimlerini, sürümlemeyi ve kurtarma protokolünü kodlamadan önce belgeleyin.
- Kural, gösterim ve ileride eklenecek arama, öğrenme, arşiv bileşenlerinin sınırlarını tanımlayın. Yerel araç zinciri gerektirmeyen Kaggle derleme akışını hazırlayın.
- Kabul ölçütü, [veri şeması](DATA_SCHEMA.md), [mimari](ARCHITECTURE.md), [test stratejisi](TESTING.md) ve [teknik kararların](DECISIONS.md) bir arada belgelenmesi.

## Aşama 1 — Doğru satranç

- Tahta ve FEN, hamle üretimi ve uygulama/geri alma, maç geçmişi ve beraberlikler, SAN/PGN, komut satırı ve testler sırasıyla teslim edilir.
- Kabul ölçütü, referans Perft sayıları, özel kurallar, ölü konumlar, geçmişin restorasyonu ve gösterimlerin gidiş-dönüş testleridir. Ölü konum kesinleştirilemiyorsa durum belirlenemedi olarak bildirilir ve genel kural doğrulaması açık kalır.
- Hızlı testler PC'de, Aşama 1'in derin testleri ve Aşama 2'nin Minimax karşılaştırması Kaggle'da çalıştırılır. Kaggle sonuçları kaynak commit'iyle birlikte GitHub'daki test kaydına eklenir. [Test akışı](TESTING.md)
- Aramaya geçiş, Aşama 1 kabul koşullarının karşılanmasına bağlıdır.

## Aşama 2 — Arama

- Yaklaşık 3 ply ile başlayan, sıfır yaprak puanlı Negamax/Alpha-Beta ve katman olarak değiştirilebilen bir değerlendirme arayüzü kurulur. Yasal beraberlik talebi bir eylem olarak ele alınır.
- Kabul ölçütü, küçük kontrollü aramalarda sade Minimax ile eşdeğer skorlar ve tekrar edilebilir düğüm sayımlarıdır.

## Aşama 3 — Öğrenebilir model

- Ham tahta ve durum bilgisiyle çalışan küçük, rastgele başlangıçlı C++ ağı kurulur. Çıktı, hamle sırasındaki taraf açısından kazanma, beraberlik ve kaybetme olasılıklarıdır.
- Kabul ölçütü, aynı tohumla aynı başlangıç, sayısal doğrulama, checkpoint gidiş-dönüşü ve sentetik birim testleridir.

## Aşama 4 — Self-play

- İlk oyun öncesinde şema doğrulama, sahte arşiv verisiyle özel GitHub aktarımı, kesinti, tekrar deneme ve geri yükleme doğrulanır.
- Kontrollü keşifle self-play üretilir. Kabul ölçütü, tüm hamlelerin yeniden oynatılabilmesi, yarım kalmış maçların sonuçsuz kalması ve tamamlanmış kayıtların kurtarmada yinelenmemesidir.

## Aşama 5 — Pilot eğitim

- Yalnızca sonuçlanmış self-play kullanılır. Dondurulmuş başlangıç modeliyle renkleri ters çevrilmiş eşleşmeler ve eşit arama bütçesi kullanılır. Test örnekleri ve başlangıç tohumları eğitimden ayrı tutulur.
- Kabul ölçütü, yeniden üretilebilir eğitim ve değerlendirme raporudur. Öğrenme iddiası için eşleştirilmiş skorun tek taraflı %95 güven alt sınırı %50'yi aşmalıdır. Güç farkı doğrulanamazsa sonuç belirsiz olarak kaydedilir.

## Aşama 6 — Kalıcı döngü

- Şampiyon–aday yönetimi, düzenli GitHub aktarımı, checkpoint ve kesinti sonrası kurtarma otomatikleştirilir. Aday dosyaları ve geçmiş deneyler karar ne olursa olsun korunur.
- Kabul ölçütü, güç kanıtı yetersizken şampiyonun değişmemesi ve yeniden başlatmanın kayıtları ya da eğitim ilerlemesini çoğaltmamasıdır.

## Aşama 7 — Ölçerek iyileştirme

- Önce darboğazlar ölçülür. Ardından CPU/GPU, arama ve model değişiklikleri ayrı deneylerde karşılaştırılır. Harici motorlar yalnızca ayrı güç ölçümlerinde kullanılabilir.
- Kabul ölçütü, arşiv ve kuralların geriye dönük testlerinin geçmesi ve iyileşmenin karşılaştırılabilir ölçümlerle gösterilmesidir.

Uzun eğitim, büyük test, ücretli hizmet, depolama değişikliği ve herkese açık yayın kullanıcı onayı gerektirir. Kısa denemeler için sabit bir maç ya da süre kotası yoktur. Geliştirme aşamaları tamamlandıkça ölçümler ve açık sorunlar kayda alınır.
