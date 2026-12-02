# Testler ve kabul ölçütleri

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build -L quick --output-on-failure
```

- Başlangıç ve diğer beş referans Perft konumu hamle ağacının boyutunu doğrular. Perft, maç düzeyi beraberlikleri uygulamadan yasal hamle ağacını sayar. [Referans Perft sonuçları](https://chessprogramming.org/Perft_Results)
- Kural testleri şah tehdidi, rok hakkı ve rok yolunun saldırı altında olması, geçerken alma sırasında açılan şah hattı, terfi, mat, pat, ölü konum ve beraberlik taleplerini kapsar.
- FEN testleri tüm altı alanı, bozuk girdileri ve uzun hamle dizilerinin geri alınmasını kapsar. PGN testleri SAN ayrıştırma, alternatif dallar ve yorumların gidiş-dönüşünü kapsar. [PGN biçim şartnamesi](https://www.saremba.de/chessgml/standards/pgn/pgn-complete.htm)
- İlk self-play öncesi arşiv denemesi doğrulanmış yüklemeyi, bağlantı kesintisini, kısmi dosyayı, bozuk SHA-256 özetini, eski şema okumayı ve yinelenen aktarımı kapsar.
- İlk model karşılaştırmasında değerlendirme manifesti eğitimden ayrılır. Renkler ters çevrilerek eşleşmeler yapılır ve eşit arama bütçesi kullanılır. Kayıp eğrisi, saha gücü ölçümünü tamamlar.

## Yerel ve Kaggle test akışı

Küçük kod değişikliklerinde beş `quick` testi yerelde çalıştırılır. Kaggle, aşama tamamlanırken Linux derlemesini ve derin doğrulamayı çalıştırmak için kullanılır. `CHESS_EXTENDED_TESTS` CMake seçeneği varsayılan olarak kapalıdır.

Derin paket dört referans sayımı ekler. Başlangıç konumunda 6 ply için 119.060.324, Kiwipete'de 5 ply için 193.690.690, kale ve piyon oyun sonunda 6 ply için 11.030.083, terfi içeren referans konumunda 5 ply için 15.833.292 düğüm beklenir. [Başlangıç konumu sayımları](https://chessprogramming.org/Initial_Position_Summary), [Diğer referans sayımları](https://chessprogramming.org/Perft_Results)

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCHESS_EXTENDED_TESTS=ON
cmake --build build --parallel
ctest --test-dir build -L extended --verbose
```

Kaggle not defterinde `RUN_EXTENDED_TESTS = True` ayarıyla hızlı ve derin paket birlikte çalışır. Derin paket dört Perft testine ek olarak toplu at konumu taramasını içerir.

### Toplu at konumu taraması

Her renk için 0 ile 10 at arasındaki 121 taş sayısı eşleşmesi, her iki hamle sırasıyla toplam 242 örnek üretir. Ölü konum örnekleri çıplak şahlar ile tek atlı konumlardır. Diğer örneklerde 12 veya 13 yarım hamlelik yasal bir devamın gerçekten mat olduğu yeniden oynatılarak doğrulanır. Daha önce belirsiz kalan altı atlı konum da ayrı bir gözlem satırında gösterilir.

`Knight endgames:` satırı çözülen ve belirsiz kalan örnek sayılarını verir. Sonucu belirlenemeyen örneklerin FEN'leri `undetermined` satırlarında çıkar. Böyle bir durumda CTest taramayı `Skipped` olarak işaretler. Beklenen sonuçla çelişen sınıflandırma ise test hatasıdır.

Yerelde 242 örneğin üretimi ve mat dizilerinin yeniden oynatılması doğrulandı. Hızlı sınıflandırma denemesinde 18 örneğin tamamı çözüldü. 242 konumun tam sınıflandırması Kaggle çalıştırmasına ayrıldı. Kaggle'da `0de1711` sürümünün `quick` etiketli beş testi 2,26 saniyede geçti ve Perft 4 için beklenen 197.281 düğüm görüldü. Derin profilin sonucu bekleniyor.

Bu ayrımın doğrulamasında GCC ve Clang ile beş hızlı test geçti. Derin profilin dört testi kaydedildi ve kale ve piyon oyun sonu 6 ply'da 11.030.083 düğümle yerelde doğrulandı. Tam derin paketin Kaggle çalıştırması aşama doğrulamasında yapılacak.

## İlk doğrulama sonuçları

2 Aralık 2026 tarihinde Windows üzerinde geçici derleyicilerle CMake Release derlemeleri ve CTest çalıştırıldı. GCC 15.2 ve Clang 20.1.2 ile beş testin tamamı geçti. Altı Perft konumunda toplam 26 derinlik sayımı eşleşti. Başlangıç konumu 5 ply'da 4.865.609 düğüm verdi. Kural testleri arasında bir kilitli piyon duvarının ölü olarak doğrulanması, 75 hamle eşiğinde matın önceliği, yasal beraberlik talepleri ve uzun hamle dizilerinin geri alınması bulunur. PGN testleri iki oyunlu dosyaları, FEN başlangıcını ve iç içe varyantları kapsar.

Örnek JSON kaydı ayrıştırıldı ve gzip gidiş-dönüşü ile SHA-256 özeti kontrol edildi. Kaggle not defterinin üç kod hücresi sözdizimi kontrolünden geçti.

## Kaggle doğrulaması

Paylaşılan Kaggle taslak oturumu çıktısı, özel GitHub deposundan kaynak sürümü `03926ee`'nin çekildiğini ve Linux üzerinde GCC 13.3.0 ile CMake Release derlemesinin tamamlandığını gösterdi. CTest beş testin tamamını geçti. Toplam CTest süresi 1,45 saniyeydi. `chess_cli perft 4` başlangıç konumu için beklenen 197.281 düğümü verdi ve çıkış kodu 0 oldu.

Sonraki Kaggle `Run All` çalıştırması `26591ed` sürümünü doğruladı. 27 yarım hamlelik mat dizisini içeren kural testi dahil beş testin tamamı 1,39 saniyede geçti. `chess_cli perft 4` yine beklenen 197.281 düğümü verdi ve çıkış kodu 0 oldu.

Hesaba özgü Kaggle kaynak kotaları paylaşılan çıktıda yer almıyor.

## Karşılıklı at doğrulaması

Daha önce 4.000.000 bütçeye kadar belirsiz kalan `6nk/8/8/8/8/8/8/KN6 w - - 0 1` konumu artık varsayılan 250.000 bütçede her iki hamle sırası için `ongoing` döndürüyor. Önceki 27 yarım hamlelik mat dizisi ayrı regresyon olarak korunuyor. Aynı konumda yarım hamle sayacı 149 olduğunda, otomatik beraberlikten önce mat yolu olmadığı doğrulandı. GCC 15.2 ve Clang 20.1.2 ile beş CTest testinin tamamı geçti. Kaggle, `4a94b61` sürümünde beş testin tamamını 1,51 saniyede geçti ve Perft 4 için 197.281 düğüm verdi.

## İki hafif taşlı konumlar

Önceden belirsiz kalan `5b1k/8/8/8/8/8/8/KN6 w - - 0 1` at–fil örneği, her iki hamle sırasında da varsayılan bütçede `ongoing` döndürüyor. Testler ayrıca karşı tarafın at oynadığı fil örneğini, çıplak şaha karşı iki atı ve fil ile atı kapsıyor. Tek renk karelerdeki fillerin ölü konum testi ve otomatik beraberlik sınırı geçmeye devam ediyor. GCC 15.2 ve Clang 20.1.2 ile beş testin tamamı geçti. Kaggle taslak oturumunda `9ebbc6b` sürümü doğrulandı. Beş testin tamamı 2,05 saniyede geçti ve `chess_cli perft 4` beklenen 197.281 düğümü sıfır çıkış koduyla verdi.

## Üç hafif taşlı konumlar

Önceki sürümün belirsiz bıraktığı fil ve ata karşı fil, fil ve ata karşı at, ayrıca çıplak şaha karşı farklı renk karelere erişebilen üç fil örnekleri varsayılan 250.000 bütçede `ongoing` döndürüyor. Test paketi fil ve ata karşı fil örneğinde iki hamle sırasını, çıplak şaha karşı üç atı, aynı renk karelerde kalan üç filin ölü konumunu ve 149 yarım hamlede sona eren örneği de kapsıyor. GCC 15.2 ve Clang 20.1.2 ile beş testin tamamı geçti. Kaggle taslak oturumunda `faf7e5b` sürümü GCC 13.3.0 ile derlendi. Beş testin tamamı 1,82 saniyede geçti ve `chess_cli perft 4` beklenen 197.281 düğümü sıfır çıkış koduyla verdi.

## Dört hafif taşlı konumlar

Önceki sürümün belirsiz bıraktığı `5nnk/8/8/8/8/8/8/KNN5 w - - 0 1` örneği iki hamle sırasında da varsayılan bütçede `ongoing` döndürüyor. Testler aynı konumun 149 yarım hamleye gelmiş hâlinde `dead_position` sonucunu, ayrıca çıplak şaha karşı dört atı ve iki tarafın da fil ile ata sahip olduğu bir örneği doğruluyor. GCC 15.2 ve Clang 20.1.2 ile beş testin tamamı geçti. Dört hafif taş örneklerini içeren `10af86a` sürümü Kaggle taslak oturumunda derlendi. `quick` etiketli beş test 2,08 saniyede geçti ve `chess_cli perft 4` beklenen 197.281 düğümü sıfır çıkış koduyla verdi.

## Beş hafif taşlı konumlar

`4nnnk/8/8/8/8/8/8/KNN5 w - - 0 1` beş at örneği ve `5bnk/8/8/8/8/8/8/KBNN4 w - - 0 1` karışık at–fil örneği artık varsayılan bütçede her iki hamle sırası için `ongoing` döndürüyor. Beş atlı konumun sekiz tahta simetrisi, iki hamle sırası ile toplam 16 ayrı komut satırı kontrolünde aynı sonucu verdi. Aynı konumun 149 yarım hamlelik sınır örneği `dead_position` olarak doğrulandı. GCC 15.2 ve Clang 20.1.2 ile beş hızlı testin tamamı geçti. Linux ve derin Perft paketi toplu aşama doğrulamasına ayrıldı.

## Açık kabul maddeleri

- Genel ölü konum doğrulaması açık. Altı atın bulunduğu `3nnnnk/8/8/8/8/8/8/KNN5 w - - 0 1` örneği varsayılan bütçede `undetermined` ve çıkış kodu 2 verdi. Arama ve öğrenmeye geçiş kural kabulüne bağlıdır.
- Özel GitHub arşivine örnek yükleme, kesinti ve geri yükleme denemesi ilk self-play'in giriş koşuludur.
