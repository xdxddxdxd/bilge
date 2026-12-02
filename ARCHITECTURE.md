# Teknik mimari

- `Position` 64 kareyi, şah konumlarını, hamle sırasını, rok ve geçerken alma haklarını, yarım hamle ve tam hamle sayaçlarını taşır. FEN bu durumun kayıpsız gösterimidir. Yasal hamle üretimi, Perft ve hızlı geri alma bu katmanda yer alır.
- `Game` başlangıç konumunu ve konum tekrarlarının geçmişini taşır. Maç sonu, beraberlik talebi ve ölü konum burada değerlendirilir. Bir FEN ile başlatılan oyunun geçmişi o konumdan başlar. FEN'den önce gerçekleşmiş tekrarlar varsayılmaz. Canlı oyun `play` ile yalnızca devam ettiği doğrulanan konuma hamle uygular. `replay` kayıtları geçici olarak ilerletir. Kayıt doğrulaması, son konumdan veya mat dizisinden hareketle önceki konumların oynanabilirliğini kontrol eder.
- `notation` koordinat hamleleri, SAN, PGN ve varyantları işler. Varyantlar alternatif başladıkları konumdan ve o konuma kadarki gerçek geçmişten doğrulanır.
- Komut satırı modülleri kütüphane üzerinden birleştirir. Başarı, geçersiz girdi ve çözümlenemeyen kural durumu ayrı çıkış kodları taşır.
- İleride arama kural katmanından yasal hamle ve maç durumunu alır. Değerlendirme arayüzü ham konumu alır ve türü belli bir değer döndürür. Self-play, hamle seçimi ve kayıt yazımı arasında düzenleyicidir. Eğitim, salt okunur manifestlerden veri türetir ve modeli aday olarak kaydeder.

Tahta temsili performans ölçümleri gerektirdiğinde değişebilir. Arşiv, kare dizisine ya da arama algoritmasına bağlı değildir.
