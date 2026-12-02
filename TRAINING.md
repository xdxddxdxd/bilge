# Kaggle çalışma akışı

Aşama 1'de özel bir Kaggle not defterinde CPU ve internet erişimi kullanarak kural motorunu derleyin ve test edin. İlk kullanımda kaynakları ve özel GitHub erişimini doğrulayın. [Kaggle Notebooks](https://www.kaggle.com/docs/notebooks)

Not defterini Kaggle'da açın. Kaggle Secrets'a yalnızca bu depoyu okuyabilen `GITHUB_READ_TOKEN` ekleyin ve not defterine erişim verin. [Kaggle not defteri](kaggle/rules.ipynb) kaynak kodu özel GitHub deposundan alır, ortam bilgilerini yazar, CMake ve CTest'i çalıştırır. Kaynak sürümü bir Git başvurusu veya commit ile sabitlenebilir. Çıktılar `/kaggle/working` altında kalır.

Eğitim, Aşama 1 doğrulaması ve arşiv kurtarma denemesi tamamlandığında başlar. Daha sonra arşiv yazımı için ayrı bir Kaggle Secret tanımlanır. Erişim anahtarları kaynak dosyalarında, veri kayıtlarında veya çıktı günlüklerinde tutulmaz.
