# Teknik mimari

- `Position` 64 kareyi, şah konumlarını, hamle sırasını, rok ve geçerken alma haklarını, yarım hamle ve tam hamle sayaçlarını taşır. FEN bu durumun kayıpsız gösterimidir. Yasal hamle üretimi, Perft ve hızlı geri alma bu katmanda yer alır.
- `Game` başlangıç konumunu ve konum tekrarlarının geçmişini taşır. Maç sonu, beraberlik talebi ve ölü konum burada değerlendirilir. Bir FEN ile başlatılan oyunun geçmişi o konumdan başlar. FEN'den önce gerçekleşmiş tekrarlar varsayılmaz. Canlı oyun `play` ile yalnızca devam ettiği doğrulanan konuma hamle uygular. `replay` kayıtları geçici olarak ilerletir. Kayıt doğrulaması, son konumdan veya mat dizisinden hareketle önceki konumların oynanabilirliğini kontrol eder.
- `notation` koordinat hamleleri, SAN, PGN ve varyantları işler. Varyantlar alternatif başladıkları konumdan ve o konuma kadarki gerçek geçmişten doğrulanır.
- Komut satırı modülleri kütüphane üzerinden birleştirir. Başarı, geçersiz girdi ve çözümlenemeyen kural durumu ayrı çıkış kodları taşır.
- `search`, kural katmanından yasal hamle ve maç durumunu alır. `WdlModel`, ham konumun taşlarını ve durum alanlarını 838 girdiyle temsil eder. 16 `tanh` nöronlu gizli katmanın ardından `softmax`, hamle sırasındaki tarafın kazanma, beraberlik ve kaybetme olasılıklarını üretir. Arama, model kullanıldığında `round(1000 × (kazanma − kaybetme))` ile yaprak puanını hesaplar. Kesin mat ve beraberlik sonuçlarının puanı kural katmanından gelir.
- Model arayüzü tek örnek üzerinde çapraz entropi kaybıyla SGD güncellemesini ve checkpoint yüklemeyi destekler. İleride self-play hamle seçimini ve kayıt yazımını düzenler. Eğitim, salt okunur manifestlerden veri türetir ve modeli aday olarak kaydeder.

Tahta temsili performans ölçümleri gerektirdiğinde değişebilir. Arşiv, kare dizisine ya da arama algoritmasına bağlı değildir.
