# Kaggle çalışma akışı

Aşama 1'de özel bir Kaggle not defterinde CPU ve internet erişimi kullanarak kural motorunu derleyin ve test edin. İlk kullanımda kaynakları ve özel GitHub erişimini doğrulayın.

Kaggle'ın yayımladığı başlangıç değerleri CPU ortamı için 4 çekirdek ve 30 GB RAM, CPU/GPU oturumları için 12 saat ve `/kaggle/working` için 20 GB çıktı alanıdır. Belgelerde P100 ve çift T4 seçenekleri listelenir. Kullanılabilir hızlandırıcı, GPU kotası ve oturum kısıtlarını hesabın oturum ayarlarından kontrol edin. Not defteri görünen CPU, GPU, bellek, disk ve GitHub erişimini raporlar. [Kaggle Notebooks](https://www.kaggle.com/docs/notebooks)

Not defterini Kaggle'da açın. **Add-ons > Secrets** altında bu depoyu okuyabilen mevcut `GITHUB_TOKEN` anahtarını not defterine bağlayın. `GITHUB_READ_TOKEN` adı da desteklenir. GitHub anahtarını bu depoda **Contents: Read-only** izniyle kullanın. [Kaggle not defteri](kaggle/rules.ipynb) kaynak kodu özel GitHub deposundan alır, ortam bilgilerini yazar, CMake ve CTest'i çalıştırır. Kaynak sürümü bir Git başvurusu veya commit ile sabitlenebilir. Çıktılar `/kaggle/working` altında kalır.

Kaggle çalıştırmalarını aşama doğrulamasında yapın. Derin paket için güncel not defterinin ilk kod hücresinde `RUN_EXTENDED_TESTS = True` seçin. `Run All` beş hızlı testi, dört derin Perft testini ve 242 örneklik at konumu taramasını birlikte çalıştırır. Toplu taramanın sonucu `Knight endgames:` satırında görünür. [Test kapsamı](TESTING.md)

Eğitim, Aşama 1 doğrulaması ve arşiv kurtarma denemesi tamamlandığında başlar. Daha sonra arşiv yazımı için ayrı bir Kaggle Secret tanımlanır. Erişim anahtarları kaynak dosyalarında, veri kayıtlarında veya çıktı günlüklerinde tutulmaz.
