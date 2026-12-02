# Testler ve kabul ölçütleri

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build --output-on-failure
```

- Başlangıç ve referans Perft konumları hamle ağacının boyutunu doğrular. Perft, maç düzeyi beraberlikleri uygulamadan yasal hamle ağacını sayar.
- Kural testleri şah tehdidi, rok hakkı ve rok yolunun saldırı altında olması, geçerken alma sırasında açılan şah hattı, terfi, mat, pat, ölü konum ve beraberlik taleplerini kapsar.
- FEN testleri tüm altı alanı, bozuk girdileri ve uzun hamle dizilerinin geri alınmasını kapsar. PGN testleri SAN ayrıştırma, alternatif dallar ve yorumların gidiş-dönüşünü kapsar.
- İlk self-play öncesi arşiv denemesi doğrulanmış yüklemeyi, bağlantı kesintisini, kısmi dosyayı, bozuk SHA-256 özetini, eski şema okumayı ve yinelenen aktarımı kapsar.
- İlk model karşılaştırmasında değerlendirme manifesti eğitimden ayrılır. Renkler ters çevrilerek eşleşmeler yapılır ve eşit arama bütçesi kullanılır. Kayıp eğrisi, saha gücü ölçümünü tamamlar.

Kural kabulünden önce açık kalan durumlar ve çalıştırılan komutlar burada kaydedilir.
