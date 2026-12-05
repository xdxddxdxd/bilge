# Kaggle çalışma akışı

Aşama 1'de özel bir Kaggle not defterinde CPU ve internet erişimi kullanarak kural motorunu derleyin ve test edin. İlk kullanımda kaynakları ve özel GitHub erişimini doğrulayın.

Kaggle'ın yayımladığı başlangıç değerleri CPU ortamı için 4 çekirdek ve 30 GB RAM, CPU/GPU oturumları için 12 saat ve `/kaggle/working` için 20 GB çıktı alanıdır. Belgelerde P100 ve çift T4 seçenekleri listelenir. Kullanılabilir hızlandırıcı, GPU kotası ve oturum kısıtlarını hesabın oturum ayarlarından kontrol edin. Not defteri görünen CPU, GPU, bellek, disk ve GitHub erişimini raporlar. [Kaggle Notebooks](https://www.kaggle.com/docs/notebooks)

Not defterini Kaggle'da açın. **Add-ons > Secrets** altında bu depoyu okuyabilen mevcut `GITHUB_TOKEN` anahtarını not defterine bağlayın. Kaynak okumak için **Contents: Read-only** izni yeterlidir ve `GITHUB_READ_TOKEN` adı da desteklenir. Not defteri GitHub'dan kaynak alır, ortam bilgilerini yazar, CMake ve CTest'i çalıştırır. Kaynak sürümü bir Git başvurusu veya commit ile sabitlenebilir. Çıktılar `/kaggle/working` altında kalır. [Kaggle not defteri](kaggle/rules.ipynb)

Not defterinin ilk kod hücresinde `SOURCE_REF` olarak doğrulanacak GitHub dalını veya tam commit'i seçin. `RUN_ACCEPTANCE_TESTS = True` ile `Run All`, Aşama 0–3'ü tek bir commit ve derlemede doğrular. Ayrı paket çalıştırmak için toplu ayarı kapatıp Aşama 1 için `RUN_EXTENDED_TESTS`, Aşama 2 için `RUN_SEARCH_TESTS` veya Aşama 3 için `RUN_MODEL_TESTS` ayarını açın. PC'de beş hızlı kural testi ve kısa model kontrolü çalıştırılır. [Test kapsamı](TESTING.md)

## Otomatik GitHub test raporları

`phase4/archive` dalından `kaggle/rules.ipynb` dosyasını içe aktarın. `xdxddxdxd/bilge` için bağlı `GITHUB_TOKEN` anahtarı **Contents: Read and write** iznine sahipse raporlar da aynı anahtarla gönderilir. Kaynak anahtarı yalnızca okuma izinliyse, bu depoya yazma izinli ayrı bir anahtarı Kaggle Secrets'a `BILGE_REPORT_TOKEN` adıyla ekleyin. Varsa rapor anahtarı önce kullanılır. [GitHub Contents API izinleri](https://docs.github.com/en/rest/repos/contents#create-or-update-file-contents)

`Run All` seçilen testleri çalıştırır. `PUBLISH_GITHUB_REPORTS = True`, kaynak commit'i, süre, çıkış kodu ve test sayaçlarını `test-results` dalındaki `reports/kaggle/` dizinine gönderir. Geçen ve başarısız koşular ayrı JSON dosyaları olarak kaydedilir. Tam günlükler ve model dosyaları Kaggle çıktılarında kalır. Yazma anahtarı eksikken özet Kaggle'da oluşur. Başarılı aktarımda hücre GitHub rapor bağlantısını yazar.

## Aşama 4 özel arşiv provası

`phase4/archive` dalındaki `kaggle/rules.ipynb` not defterini içe aktarıp `Run All` ile sentetik testleri, canlı arşiv provasını ve GitHub raporlamasını birlikte çalıştırın. Not defteri arşiv hedefini kaynak depo adına `-archive` ekleyerek seçer. `ARCHIVE_REPO` başka bir özel depo için değiştirilebilir. Mevcut `GITHUB_TOKEN` o depoda **Contents: Read and write** yetkisine sahipse aynı anahtar kullanılır. Varsa arşive yazma izinli ayrı `BILGE_ARCHIVE_TOKEN` önceliklidir. Prova özel depoya sentetik Release ekleri yükler, SHA-256 özetini indirerek doğrular ve manifest üzerinden kayıtları geri yükler. [GitHub Release ekleri](https://docs.github.com/en/rest/releases/assets)

**Run All** önce testleri ve canlı arşiv provasını çalıştırır. Ardından `43`, `44` ve `45` tohumlu maçların son checkpoint'lerini yükler ve her maç sonuçlanana veya ilerleyemeyene kadar parçaları otomatik oynatır. Parça başına en çok 16 yeni yarım hamle ve başlangıçta 45 saniyelik oyun bütçesi vardır. Bir parça süre sınırında sıfır yeni hamleyle durursa otomatik koşu iki kez daha dener ve her denemede bütçeyi ikiye katlar. Kural belirsizliği veya tekrar süresi dolduğunda ilerleyemeyen maçın son kaydı raporlanır ve sıradaki maça geçilir. Kısa deneme için `PILOT_UNTIL_COMPLETE = False` seçip `PILOT_SEGMENTS_PER_GAME` değerini kullanın.

`SOURCE_REF` çalıştırma kodunu, `PILOT_ENGINE_COMMIT` ise arşivdeki maçların motor sürümünü seçer. Not defteri varsayılan olarak ilk üç maçın `d05c676` motor sürümünü kullanır ve motor kaynaklarının bu sürümle eşleştiğini kontrol eder. `PILOT_ENGINE_COMMIT` boş bırakılırsa mevcut kaynak commit'iyle çalışır. Aynı motor sürümü, tohumu, maç sayısı ve yarım hamle sınırı aynı seriyi açar. Süre ayarı mevcut seri içinde değiştirilebilir. Kaggle oturumu kapanırsa yeni oturum aynı seriyle son doğrulanmış checkpoint'ten devam eder.

`PILOT_REPAIR_GAME = 2`, arşivdeki ikinci maçı güncel kural motoruyla sürdürür. Not defterinin bu onarım koşusunda parça bütçesi 90 saniyeden başlar. Serinin kimliği ilk motor sürümüne bağlıdır. Her yeni parça, hamleleri oynayan motor commit'ini kendi üstverisine ekler. Başka bir seri başlatırken `PILOT_REPAIR_GAME` ve `PILOT_ENGINE_COMMIT` ayarlarını boş bırakın.

Yüklenmiş bir parça manifest yazılmadan kalırsa sonraki koşu eki doğrulayıp manifesti tamamlar. En yeni checkpoint eksik veya bozuksa oturum önceki geçerli kayda döner ve sonraki ilerlemeyi yeni bir numarada saklar. Sonuçlanmış maçlar bir kez yayımlanır. Süre, hamle sınırı ve kural belirsizliği sonucunda duran maçlar `null` skorla arşivlenir. Bir maçtaki belirsizlik, serideki diğer maçların ilerlemesine engel olmaz.

Raporun `self_play_games` alanı her maçın tohumunu, durma nedenini, sonucunu, yarım hamlelerini, geri alınan yükleme sayısını ve birikimli oyun süresini gösterir. `self_play_batch` alanı motor commit'ini, tamamlanma oranını, durma nedeni sayaçlarını ve toplam oyun süresini verir. Kural belirsizliği oluşursa konumun FEN'i Kaggle günlüğüne yazılır. `RUN_SELF_PLAY_PILOT = False` ile yalnız arşiv provası seçilebilir.

Eğitim, Aşama 1 doğrulaması ve arşiv kurtarma denemesi tamamlandığında başlar. Erişim anahtarları Kaggle Secrets üzerinden okunur.

## Aşama 5 pilot eğitim ve değerlendirme

`phase5/training` dalından `kaggle/rules.ipynb` dosyasını içe aktarın. `SOURCE_REF` ve `RUN_PHASE5_PILOT` hazır gelir. CPU ve internet erişimiyle **Run All** çalıştırın. Özel arşiv okuması için `BILGE_ARCHIVE_READ_TOKEN`, mevcut `BILGE_ARCHIVE_TOKEN` veya `GITHUB_TOKEN` kullanılabilir. Varsayılan arşiv commit'i üç tamamlanmış maçın kaydını içerir.

Pilot, sabit arşiv commit'indeki tamamlanmış `self_play` kayıtlarını ve ilk modelin doğrulanmış ağırlıklarını indirir. C++ her oyunu yeniden oynatır ve hamle öncesi konumları hamle sırasındaki tarafın kazanma, beraberlik ve kaybetme sonucuyla etiketler. Öğrenme oranı, karıştırma tohumu ve epoch sayısı rapora girer.

Eğitim, mevcut eşit konum ağırlıklı SGD'yi maç başına eşit toplam ağırlık veren renk simetrili SGD ile karşılaştırır. Simetrili yöntemde her tahtanın sıraları ters çevrilir, taş renkleri ve hamle sırası değişir. Sonuç etiketi hamle sırasındaki tarafın bakış açısından korunur. En fazla üç maç grubu ayrı tutulur. Eğitim grubunda bulunan konumlar ve renk simetrileri, doğrulama skorundan çıkarılır. En az iki grup skor verirse maç başına ortalama çapraz entropisi daha düşük olan yöntem, arşivin tamamında aday checkpoint'i üretir. Eşitlikte veya yetersiz doğrulamada mevcut yöntem kullanılır. `training.json` seçimi, her grubun kayıplarını ve dondurulmuş başlangıç modelinin karşılaştırma kaybını yazar. Bu ölçüm oyun gücü kararının yerine geçmez.

Aday ve dondurulmuş başlangıç modeli, bağımsız tohumlarla üretilen aynı açılıştan iki renkte oynar. Eğitimde görülen konum anahtarları açılış seçiminden çıkarılır. İki model de aynı üç yarım hamlelik aramayı ve aynı kural bütçelerini kullanır. Rapor, iki renk de tamamlanırsa eşleşme skorunu hesaplar. Planlanan eşleşmelerin tamamı tamamlandığında tek taraflı %95 Hoeffding alt sınırı hesaplanır. Alt sınır %50'yi geçerse `learning_detected`, diğer durumlarda `inconclusive` yazılır.

Varsayılan ayarlar bir epoch ve süre sınırı olmadan iki değerlendirme çifti çalıştırır. `PHASE5_EVAL_SECONDS = 0` maç zamanlayıcısını kapatır. Pozitif bir değer maç başına saniye sınırı koyar. Her maç, açılıştan sonra en çok 512 yeni yarım hamle oynar. Kural sonucu kesinleştirilemezse veya hamle sınırına ulaşılırsa skor boş kalır. İlerleme sekiz yeni yarım hamlede bir günlüğe yazılır. Kaggle'ın oturum sınırları geçerlidir. Çıktı dizini `baseline.bwdl`, `candidate.bwdl`, `training-games.tsv` ve veri, eğitim, değerlendirme ve model JSON raporlarını içerir. Değerlendirme maçlarının bölümü `evaluation_internal` olur.

`PUBLISH_GITHUB_REPORTS = True`, dört JSON raporunu özel `bilge-archive` deposunun `test-results` dalında `reports/kaggle/phase5/<run_id>/` dizinine gönderir. Bunun için arşivde **Contents: Read and write** izinli `BILGE_ARCHIVE_TOKEN` veya `GITHUB_TOKEN` kullanılır. Koşu günlüğü GitHub bağlantısını yazar. Aktarım hata verirse raporlara Kaggle çıktı dizininden erişilebilir. Ağırlıklar ve eğitim TSV dosyası Kaggle'da kalır.

`evaluation.json`, oynanan her hamle ile varsa yarıda kesilen son turun arama, model ve kural denetimi sürelerini içerir. Süre sınırında duran maçların skoru boş kalır.

## P0: tek koşuda toplu self-play, eğitim ve değerlendirme

`phase5/p0` dalındaki `kaggle/p0.ipynb` dosyasını içe aktarın (Private, CPU, Internet açık) ve `GITHUB_TOKEN` anahtarını bağlayın; arşivde **Contents: Read and write** yetkisi gerekir. **Run All** derleme ve testlerden sonra 1.000 maç üretir, 50 maçlık parçaları arşive yazar, aday modeli eğitir ve 200 renk eşleşmesiyle değerlendirir. Aynı commit ve ayarlarla yeniden çalıştırma arşivlenmiş parçaları atlar. Sürdürürken maç ve parça sayısını koruyun. Koşu durumu arşivin `test-results` dalında `reports/kaggle/p0/`, eğitim ve değerlendirme raporları `reports/kaggle/phase5/` altına yazılır.
