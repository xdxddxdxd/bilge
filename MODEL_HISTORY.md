# Model geçmişi

Her aday kaydı üst model, veri manifestleri, kaynak kodu, ağırlık özeti, değerlendirme ve model kararı alanlarını içerir.

## İlk başlangıç modeli

Kaggle doğrulaması `943c5324f00ce57c248a6705bf1c08a11e9fd6f7` kaynak sürümünden `phase3-943c5324f00c-seed-1.bwdl` checkpoint'ini üretti. Checkpoint `BILGEWDL` sürüm 1 biçiminde, tohum `1` ve sıfır SGD adımıyla kaydedildi.

Dosyanın Kaggle raporundaki SHA-256 özeti `3ff5b0a50a8f1168ee6974dfe7ec3dec9e6b24f481b283178cbf824a3af3b369` değeridir. Başlangıç konumunda beyazın hamle sırası için model sırasıyla `0.3122102433310508`, `0.19607375252872528` ve `0.49171600414022398` kazanma, beraberlik ve kaybetme olasılıklarını verdi. [Kaggle test sonucu](TESTING.md#aşama-3-kaggle-sonucu)

## P0 aday modeli

[Özel Kaggle koşusu, sürüm 1](https://www.kaggle.com/code/thisdoukan/bilge/versions/1) kaynak sürümü `ddd55f4fda9a085bb1775e2243aace455df89ca8` ile tamamlandı. [P0 raporu](https://github.com/xdxddxdxd/bilge-archive/blob/test-results/reports/kaggle/p0/75210a02-8417-4da6-a47d-45951682d0a7.json) 950 eski ve 50 yeni maç kaydetti. Arşiv sürümü `152848df6fc8a7e3c964d1c47bfa8ab0fb1f64ac`.

[Deney dosyaları](https://github.com/xdxddxdxd/bilge-archive/tree/test-results/reports/kaggle/phase5/e809d347-7bba-4c52-95c9-3f186c3e1e88) 336.934 örnek, bir epoch, maç başına dengeli ağırlıklandırma ve renk dönüşümüyle 673.868 SGD güncellemesi bildiriyor. Üç katlı doğrulamada başlangıç modelinin kaybı 1,32377, eşit örnek ağırlıklı eğitimin kaybı 0,96818 ve seçilen yöntemin kaybı 0,82526 oldu.

Aday, başlangıç modeline karşı rengi değiştirilmiş 200 maç çiftinde 379 galibiyet, 1 beraberlik ve 20 yenilgi aldı. Puan %94,875 ve tek taraflı %95 Hoeffding alt sınırı %86,22 oldu. Karar `learning_detected`. Sonuç bu eşleşme ve hızlı kural modu için geçerlidir. Adayın ağırlıkları Kaggle çıktısında `phase5-75210a02-841/candidate.bwdl` yolundadır. SHA-256 özeti `fa022b9cc6b86dba9a64f6ab6ce0a0d2bb125bd91690350580f0ade3944e2455`.
