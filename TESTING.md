# Testler ve kabul ölçütleri

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build --output-on-failure
```

- Başlangıç ve diğer beş referans Perft konumu hamle ağacının boyutunu doğrular. Perft, maç düzeyi beraberlikleri uygulamadan yasal hamle ağacını sayar. [Referans Perft sonuçları](https://chessprogramming.org/Perft_Results)
- Kural testleri şah tehdidi, rok hakkı ve rok yolunun saldırı altında olması, geçerken alma sırasında açılan şah hattı, terfi, mat, pat, ölü konum ve beraberlik taleplerini kapsar.
- FEN testleri tüm altı alanı, bozuk girdileri ve uzun hamle dizilerinin geri alınmasını kapsar. PGN testleri SAN ayrıştırma, alternatif dallar ve yorumların gidiş-dönüşünü kapsar. [PGN biçim şartnamesi](https://www.saremba.de/chessgml/standards/pgn/pgn-complete.htm)
- İlk self-play öncesi arşiv denemesi doğrulanmış yüklemeyi, bağlantı kesintisini, kısmi dosyayı, bozuk SHA-256 özetini, eski şema okumayı ve yinelenen aktarımı kapsar.
- İlk model karşılaştırmasında değerlendirme manifesti eğitimden ayrılır. Renkler ters çevrilerek eşleşmeler yapılır ve eşit arama bütçesi kullanılır. Kayıp eğrisi, saha gücü ölçümünü tamamlar.

## İlk doğrulama sonuçları

2 Aralık 2026 tarihinde Windows üzerinde geçici derleyicilerle CMake Release derlemeleri ve CTest çalıştırıldı. GCC 15.2 ve Clang 20.1.2 ile beş testin tamamı geçti. Altı Perft konumunda toplam 26 derinlik sayımı eşleşti. Başlangıç konumu 5 ply'da 4.865.609 düğüm verdi. Kural testleri arasında bir kilitli piyon duvarının ölü olarak doğrulanması, 75 hamle eşiğinde matın önceliği, yasal beraberlik talepleri ve uzun hamle dizilerinin geri alınması bulunur. PGN testleri iki oyunlu dosyaları, FEN başlangıcını ve iç içe varyantları kapsar.

Örnek JSON kaydı ayrıştırıldı ve gzip gidiş-dönüşü ile SHA-256 özeti kontrol edildi. Kaggle not defterinin üç kod hücresi sözdizimi kontrolünden geçti.

## Kaggle doğrulaması

Paylaşılan Kaggle taslak oturumu çıktısı, özel GitHub deposundan kaynak sürümü `03926ee`'nin çekildiğini ve Linux üzerinde GCC 13.3.0 ile CMake Release derlemesinin tamamlandığını gösterdi. CTest beş testin tamamını geçti. Toplam CTest süresi 1,45 saniyeydi. `chess_cli perft 4` başlangıç konumu için beklenen 197.281 düğümü verdi ve çıkış kodu 0 oldu.

Sonraki Kaggle `Run All` çalıştırması `26591ed` sürümünü doğruladı. 27 yarım hamlelik mat dizisini içeren kural testi dahil beş testin tamamı 1,39 saniyede geçti. `chess_cli perft 4` yine beklenen 197.281 düğümü verdi ve çıkış kodu 0 oldu.

Hesaba özgü Kaggle kaynak kotaları paylaşılan çıktıda yer almıyor.

## Açık kabul maddeleri

- Ölü konum denetimi bütçeye bağlıdır. Örneğin `chess_cli status --fen "6nk/8/8/8/8/8/8/KN6 w - - 0 1"` varsayılan 250.000 bütçede ve 4.000.000 bütçeye kadar denenen aramalarda `undetermined` ve çıkış kodu 2 verdi. Aynı konumdan ulaşılan 27 yarım hamlelik yasal mat dizisi komut satırında doğrulandı ve kural testine eklendi. Açık kabul maddesi, denetimin bu tanığı başlangıç konumundan otomatik olarak bulabilmesidir. Genel konum doğrulaması açık. Arama ve öğrenmeye geçiş kural kabulüne bağlıdır.
- Özel GitHub arşivine örnek yükleme, kesinti ve geri yükleme denemesi ilk self-play'in giriş koşuludur.
