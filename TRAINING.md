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

Canlı arşiv provası geçince tamamlanmış vezirli oyunsonu arşivden doğrulanır. Ardından `bilge-self-play-session-v1` standart başlangıçtan bir maçı sürdürür. İlk koşu varsa doğrulanmış `bilge-self-play-pilot-v8` kaydından devam eder. Bir **Run All**, her biri en çok 16 yeni yarım hamle veya 300 saniye süren parçaları maç sonuçlanana kadar peş peşe çalıştırır. Her iki taraf arşivlenen aynı sıfır adımlı modeli ve üç yarım hamle aramasını kullanır. Motor hamle geçmişini tekrar oynatır ve keşif dizisini aynı tohumdan geri kurar.

Her parçadan sonra model ve maç özel arşivden doğrulanır. Süre veya hamle sınırında oyun `null` sonuçla saklanır ve parçayı izleyen arama otomatik başlar. Kaggle oturumu kapanırsa bir sonraki **Run All** son doğrulanmış parçadan devam eder. Bir parça boyunca hamle oynanamazsa koşu durur. Kural belirsizliği aynı kaynak sürümüyle tekrar oynatılmaz. Sonuçlanan maç bir kez `self-play/bilge-self-play-session-v1/game.json` manifestiyle kaydedilir. Rapor dalına toplam hamle sayısı, koşuda eklenen hamle ve parça sayıları, süreler ve varsa maç sonucu yazılır. `RUN_SELF_PLAY_PILOT = False` ile yalnızca arşiv provası seçilebilir.

Eğitim, Aşama 1 doğrulaması ve arşiv kurtarma denemesi tamamlandığında başlar. Erişim anahtarları Kaggle Secrets üzerinden okunur.
