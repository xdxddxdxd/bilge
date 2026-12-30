# Model geçmişi

Her aday kaydı üst model, veri manifestleri, kaynak kodu, ağırlık özeti, değerlendirme ve model kararı alanlarını içerir.

## İlk başlangıç modeli

Kaggle doğrulaması `943c5324f00ce57c248a6705bf1c08a11e9fd6f7` kaynak sürümünden `phase3-943c5324f00c-seed-1.bwdl` checkpoint'ini üretti. Checkpoint `BILGEWDL` sürüm 1 biçiminde, tohum `1` ve sıfır SGD adımıyla kaydedildi.

Dosyanın Kaggle raporundaki SHA-256 özeti `3ff5b0a50a8f1168ee6974dfe7ec3dec9e6b24f481b283178cbf824a3af3b369` değeridir. Başlangıç konumunda beyazın hamle sırası için model sırasıyla `0.3122102433310508`, `0.19607375252872528` ve `0.49171600414022398` kazanma, beraberlik ve kaybetme olasılıklarını verdi. [Kaggle test sonucu](TESTING.md#aşama-3-kaggle-sonucu)

## P0 aday modeli

[Özel Kaggle koşusu, sürüm 1](https://www.kaggle.com/code/thisdoukan/bilge/versions/1) kaynak sürümü `ddd55f4fda9a085bb1775e2243aace455df89ca8` ile tamamlandı. [P0 raporu](https://github.com/xdxddxdxd/bilge-archive/blob/test-results/reports/kaggle/p0/75210a02-8417-4da6-a47d-45951682d0a7.json) 950 eski ve 50 yeni maç kaydetti. Arşiv sürümü `152848df6fc8a7e3c964d1c47bfa8ab0fb1f64ac`.

[Deney dosyaları](https://github.com/xdxddxdxd/bilge-archive/tree/test-results/reports/kaggle/phase5/e809d347-7bba-4c52-95c9-3f186c3e1e88) 336.934 örnek, bir epoch, maç başına dengeli ağırlıklandırma ve renk dönüşümüyle 673.868 SGD güncellemesi bildiriyor. Üç katlı doğrulamada başlangıç modelinin kaybı 1,32377, eşit örnek ağırlıklı eğitimin kaybı 0,96818 ve seçilen yöntemin kaybı 0,82526 oldu.

Aday, başlangıç modeline karşı rengi değiştirilmiş 200 maç çiftinde 379 galibiyet, 1 beraberlik ve 20 yenilgi aldı. Puan %94,875 ve tek taraflı %95 Hoeffding alt sınırı %86,22 oldu. Karar `learning_detected`. Sonuç bu eşleşme ve hızlı kural modu için geçerlidir. Adayın ağırlıkları Kaggle çıktısında `phase5-75210a02-841/candidate.bwdl` yolundadır. SHA-256 özeti `fa022b9cc6b86dba9a64f6ab6ce0a0d2bb125bd91690350580f0ade3944e2455`.

## P8 iki eğitim grubunun karşılaştırılması

P0 adayından iki ayrı eğitim başlatıldı. [D4](https://www.kaggle.com/code/thisdoukan/bilge-p8-d4/versions/1) 4 yarım hamlede 5.000 benzersiz maçtan 776.441 konum, [D5](https://www.kaggle.com/code/thisdoukan/bilge-p8-d5/versions/1) 5 yarım hamlede 1.000 benzersiz maçtan 95.723 konum kullandı. Sırasıyla 25 ve 7 yinelenen kayıt ham çıktılarda saklandı ve eğitimden çıkarıldı. İki eğitim de %10 keşif, maç başına eşit ağırlık, renk dönüşümü, bir epoch, 0,01 öğrenme oranı ve 800001 karıştırma tohumu kullandı. [Sonuç dosyası](docs/p8-results.json) ağırlık ve veri özetlerini içerir.

| Model | Yeni SGD güncellemesi | Toplam SGD adımı | Üretim ve eğitim | Ağırlık SHA-256 |
| --- | ---: | ---: | ---: | --- |
| D4 | 1.552.882 | 2.226.750 | 38 dk 56 sn | `ae8ca5ab42f33f8bd9fda0dee7a542df7216be8a36aad1850188a180f06165f2` |
| D5 | 191.446 | 865.314 | 31 dk 42 sn | `41b19ddc76de06d6d6932627e321731633d538c94f88b57c4a6d35f6d035fc02` |

[Turnuvada](https://www.kaggle.com/code/thisdoukan/bilge-p8-match/versions/1) her model 5 yarım hamle aradı. D4 307 galibiyet, 10 beraberlik ve 83 yenilgiyle %78 puan aldı. D4 bu deneyin kazananıdır. P0 adayına karşı doğrudan güç testi yapılmadı. Şampiyon değiştirilmedi. İki grup veri miktarı, üretim derinliği ve işlem süresi bakımından farklı olduğundan sonuç bu iki eğitim düzeniyle sınırlıdır.

## P9 iç lig sonucu

Aynı 200 açılışın iki renkli eşleşmelerinde [D4–P0](https://www.kaggle.com/code/thisdoukan/bilge-p9-d4/versions/1) 394 galibiyet, 0 beraberlik ve 6 yenilgiyle %98,5 puan verdi. [D5–P0](https://www.kaggle.com/code/thisdoukan/bilge-p9-d5/versions/1) 383 galibiyet, 6 beraberlik ve 11 yenilgiyle %96,5 verdi. P8'de D4, D5'e karşı %78 puan almıştı. Üç eşleşmede de iki taraf 5 yarım hamle derinliğinde oynadı.

İç lig birincisi ve sonraki nesil için önerilen başlangıç modeli [D4, sürüm 1](https://www.kaggle.com/code/thisdoukan/bilge-p8-d4/versions/1) çıktısındaki `p8-d4/candidate.bwdl` dosyasıdır. SHA-256 özeti `ae8ca5ab42f33f8bd9fda0dee7a542df7216be8a36aad1850188a180f06165f2`. P0 ve D5 korunur. Bu kayıt komut satırındaki model seçimini veya P0 eğitim akışının başlangıç modelini değiştirmez.
