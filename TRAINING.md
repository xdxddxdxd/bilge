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

Canlı arşiv provası ve vezirli oyunsonu doğrulamasından sonra **Run All**, standart başlangıçtan üç maçlık pilotun birer parçasını oynar. Tohumlar varsayılan olarak `43`, `44` ve `45` olur. Her parça en çok 16 yeni yarım hamle veya 45 saniyelik oyun bütçesi kullanır. `PILOT_SEGMENTS_PER_GAME` aynı koşuda maç başına kaydedilecek yeni parça sayısını belirler. Derleme, testler, tekrar oynatma ve GitHub aktarımı oyun süresine eklenir.

Aynı kaynak commit'i ve ayarlarla yeniden çalıştırmak, aynı seriyi arşivden sürdürür. Bir seride bütün maçlar aynı arşivlenmiş başlangıç modelini kullanır. `PILOT_GAMES`, `PILOT_BASE_SEED` veya `PILOT_PLIES_PER_SEGMENT` değişirse ayrı bir seri açılır. Aynı seride daha çok ilerlemek için `PILOT_SEGMENTS_PER_GAME` artırılabilir. Raporda `no_progress` ve `time_limit` görülürse `PILOT_SECONDS_PER_SEGMENT` aynı seri içinde artırılabilir. Aynı seriyi sonraki dal değişikliklerinden sonra sürdürmek için `SOURCE_REF` alanına ilk koşunun tam commit'ini yazın.

Yüklenmiş bir parça manifest yazılmadan kalırsa sonraki koşu eki doğrulayıp manifesti tamamlar. En yeni checkpoint eksik veya bozuksa oturum önceki geçerli kayda döner ve sonraki ilerlemeyi yeni bir numarada saklar. Sonuçlanmış maçlar bir kez yayımlanır. Süre, hamle sınırı ve kural belirsizliği sonucunda duran maçlar `null` skorla arşivlenir. Bir maçtaki belirsizlik, serideki diğer maçların ilerlemesine engel olmaz.

Raporun `self_play_games` alanı her maçın tohumunu, durma nedenini, sonucunu, yarım hamlelerini, geri alınan yükleme sayısını ve birikimli oyun süresini gösterir. `self_play_batch` alanı tamamlanma oranını, durma nedeni sayaçlarını ve toplam oyun süresini verir. Kısa ilk koşunun tamamlanma oranı düşük olabilir. `RUN_SELF_PLAY_PILOT = False` ile yalnız arşiv provası seçilebilir.

Eğitim, Aşama 1 doğrulaması ve arşiv kurtarma denemesi tamamlandığında başlar. Erişim anahtarları Kaggle Secrets üzerinden okunur.
