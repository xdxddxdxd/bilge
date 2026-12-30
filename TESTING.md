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

Küçük kod değişikliklerinde beş `quick` testi yerelde çalıştırılır. Derin testler ve Minimax karşılaştırması Kaggle'da çalıştırılır. `CHESS_EXTENDED_TESTS` CMake seçeneği varsayılan olarak kapalıdır.

Derin paket dört referans sayımı ekler. Başlangıç konumunda 6 ply için 119.060.324, Kiwipete'de 5 ply için 193.690.690, kale ve piyon oyun sonunda 6 ply için 11.030.083, terfi içeren referans konumunda 5 ply için 15.833.292 düğüm beklenir. [Başlangıç konumu sayımları](https://chessprogramming.org/Initial_Position_Summary), [Diğer referans sayımları](https://chessprogramming.org/Perft_Results)

### Kaggle'da Aşama 1 doğrulaması

Not defterinde `RUN_EXTENDED_TESTS = True` ayarı beş hızlı ve altı derin testi çalıştırır. [Kaggle çalışma akışı](TRAINING.md)

Çıktıda 11 hedefin tamamı `Passed` olmalı. 242 at konumu ve diğer 104 örneğin taramaları sıfır belirsiz sonuç vermeli.

Kaggle not defterinde `RUN_EXTENDED_TESTS = True` ayarıyla hızlı ve derin paket birlikte çalışır. Derin paket dört Perft testine ek olarak toplu at konumu taramasını ve karışık oyun sonu ile piyon duvarı testini içerir.

### Bağımsız yasal hamle karşılaştırması

Altı Perft konumunda seçilen derinliğe kadar her konumdaki yasal UCI hamle kümesi `python-chess` ile karşılaştırılır. Varsayılan derinlik 4'tür. Başlangıç konumuyla birlikte üçüncü yarım hamleden sonra ulaşılan her konum da denetlenir. İki renk için rok, şah tehdidi altındaki rok, geçerken alma, şahı açan geçerken alma, dört terfi seçeneği, çift şah, mat ve pat konumları ayrıca kontrol edilir. Kaynak konumlar ve sabit tohumlu 64 sentetik oyun, hamle sonrasında altı FEN alanının tamamını ve hamleyi geri alma işlemini sınar. Örnekler yalnızca test amaçlı üretilir.

Kaggle'da hazırlık ve kaynak erişim hücreleri çalıştıktan sonra aşağıdaki hücre güncel test dalını çeker. Test derlemesi commit özetiyle adlandırılır. Rapor `/kaggle/working/legal-moves-<commit>.json` dosyasına yazılır.

```python
import subprocess
import sys

SOURCE_REF = "test/yasal-hamleler"
fetch_private_ref()
subprocess.run(["git", "checkout", "--detach", "FETCH_HEAD"], cwd=SOURCE, check=True)
subprocess.run([sys.executable, "-m", "pip", "install", "chess==1.11.2"], check=True)
subprocess.run([sys.executable, str(SOURCE / "tests" / "compare_legal_moves.py")], check=True)
```

Rapor, kontrol edilen konum, hamle ve hamle sonrası durum sayılarını verir. İlk uyuşmazlıkta başlangıç örneği, FEN, hamle yolu ve eksik, fazla veya yinelenen hamleler yazılır. Hamle sonrası sorunlarda beklenen ve elde edilen FEN gösterilir. Derinlik, sentetik oyun sayısı ve tohum `--depth`, `--games`, `--plies` ve `--seed` ile değiştirilebilir. Başarılı sonuç taranan konumlarda hamle kümelerinin eşleştiğini gösterir.

Yerel CPU ön doğrulamasında derinlik 3 ve 12 sentetik oyunla 7.576 konumdaki 307.975 hamle karşılaştırıldı. 30.204 hamle sonrası FEN ve geri alma kontrolü geçti. Yasal bir hamleyi aynı sayıda hamle bırakan yasa dışı bir hamleyle değiştiren denemede eksik ve fazla hamle ayrı ayrı bildirildi. [python-chess belge sayfası](https://python-chess.readthedocs.io/en/stable/core.html)

Kaggle'da `5982bee` sürümü, GCC 13.3.0 ve `python-chess 1.11.2` ile karşılaştırıldı. Derinlik 4 taramasında altı referans konumundan 277.955 konum ziyareti yapıldı. 18 özel kural örneği ve 64 sentetik oyundan 9.398 konum ziyaretiyle toplam 287.371 konum kontrol edildi. 11.284.723 hamlede eksik, fazla veya yinelenen hamle bulunmadı. 260.416 hamle sonrası FEN ve geri alma kontrolü eşleşti. Zorunlu özel kural kapsamı iki renk için sağlandı. Karşılaştırma 72,60 saniyede `passed` ve çıkış kodu 0 ile tamamlandı.

### Toplu at konumu taraması

Her renk için 0 ile 10 at arasındaki 121 taş sayısı eşleşmesi, her iki hamle sırasıyla toplam 242 örnek üretir. Ölü konum örnekleri çıplak şahlar ile tek atlı konumlardır. Diğer örneklerde 12 veya 13 yarım hamlelik yasal bir devamın gerçekten mat olduğu yeniden oynatılarak doğrulanır. Daha önce belirsiz kalan altı atlı konum da ayrı bir gözlem satırında gösterilir.

`Knight endgames:` satırı çözülen ve belirsiz kalan örnek sayılarını verir. Sonucu belirlenemeyen örneklerin FEN'leri `undetermined` satırlarında çıkar. Böyle bir durumda CTest taramayı `Skipped` olarak işaretler. Beklenen sonuçla çelişen sınıflandırma ise test hatasıdır.

Yerelde 242 örneğin üretimi ve mat dizilerinin yeniden oynatılması doğrulandı. Hızlı sınıflandırma denemesinde 18 örneğin tamamı çözüldü. 242 konumun tam sınıflandırması Kaggle çalıştırmasına ayrıldı. Kaggle'da `0de1711` sürümünün `quick` etiketli beş testi 2,26 saniyede geçti ve Perft 4 için beklenen 197.281 düğüm görüldü. Kaggle derin profili GCC 13.3.0 ile 44,23 saniyede tamamlandı. Dört derin Perft testi geçti. At taraması 22,17 saniyede 242 konumun 208'ini beklenen biçimde sınıflandırdı ve 34'ünde `undetermined` döndürdü. Testte beklenen sonuçla çelişen sınıflandırma görülmedi. CTest bu 34 açık örnek nedeniyle at taramasını `Skipped` olarak işaretledi. Ayrı izlenen altı atlı konum da belirsiz kaldı.

Belirsiz konumların toplam at sayısı dağılımı 6 at (2 örnek), 7 at (6 örnek), 8 at (7 örnek), 9 at (6 örnek), 10 at (7 örnek), 11 at (1 örnek), 12 at (2 örnek), 14 at (1 örnek), 18 at (1 örnek), 19 at (1 örnek).

<details>
<summary>Kaggle taramasında belirsiz kalan 34 FEN</summary>

```text
2k5/8/K7/8/n7/8/n4n2/nn2n1n1 b - - 0 1
k7/8/2n2K2/8/Nn6/1nn5/2n5/1n6 b - - 0 1
k7/8/2n5/5K2/Nn6/1nn5/2n5/1n6 w - - 0 1
1k2K3/8/8/8/8/n1N5/n5nn/nn1n4 w - - 0 1
k7/8/2K5/5n2/4N3/1n6/6nn/nn1n2n1 b - - 0 1
k7/4K3/8/8/N7/1n2n1nn/n7/nnn1nn2 b - - 0 1
3K4/nk6/8/2N5/8/n5n1/2N1n3/3nn3 b - - 0 1
3K4/nk6/8/8/8/n2N2n1/2N1n3/3nn3 w - - 0 1
k2K4/8/8/1n1n4/8/n4N2/nN6/N7 b - - 0 1
k2K4/8/8/1n1n4/2N5/n4N2/n7/N7 w - - 0 1
1k6/8/K1n5/8/3N4/1N1n2n1/2n5/1Nn5 w - - 0 1
k7/n7/3K4/8/6n1/N7/2N1N3/2nnnnn1 b - - 0 1
k1nK4/8/8/8/8/2N5/8/NNN1n3 b - - 0 1
k1nK4/8/8/8/8/2N5/4N3/NN2n3 w - - 0 1
k7/8/8/2K5/N5n1/N1n1n3/2n5/N1N5 b - - 0 1
k7/8/8/1n1K4/2N5/2N2n2/1n2N1n1/N2n4 b - - 0 1
8/1k6/2nK4/8/N2N3n/3n4/8/NN3nnn b - - 0 1
k7/3K2N1/8/8/N1n5/N2N4/3n3n/N5n1 w - - 0 1
k7/8/4Kn2/8/N7/n7/4nN2/NNN1nn2 b - - 0 1
k7/8/4Kn2/8/N7/n2N4/4nN2/NN2nn2 w - - 0 1
8/1k1K4/n7/8/NN6/8/1N1N4/NN6 w - - 0 1
8/8/kNK5/1n5n/8/3NNN2/4n3/N1N5 w - - 0 1
8/nk2K3/8/8/N7/3NN3/8/NN2NN2 w - - 0 1
k1K5/3N4/8/8/8/5NNn/2n5/NNNN3n b - - 0 1
k2K4/N7/3n4/8/1n6/1N3N2/nn6/1NNN1N1n w - - 0 1
k7/n3K3/8/8/N7/nNnnN1n1/2n1n3/1NN1NN2 w - - 0 1
k7/2K5/8/5N2/N7/8/N2N4/2NNNN2 w - - 0 1
8/k1K5/8/8/8/2N4N/n1NN2N1/1NNN4 b - - 0 1
k7/3K4/8/8/8/3N4/n1N1Nn2/1NNNNN2 b - - 0 1
8/k7/2K5/6N1/NN6/8/1N6/NNN1NN2 b - - 0 1
k2n4/2K5/8/8/6n1/2N5/1n1N2N1/N1NNNN1N b - - 0 1
k7/n7/4K3/3N4/1n1N4/nNnn1nN1/4nnnn/1NNN2NN w - - 0 1
k7/2K5/8/8/N7/5N2/1N1N4/N1N1NNNN w - - 0 1
k7/4K3/1n5n/8/N3n3/4NN1N/Nnnn2nn/NNN2N1N b - - 0 1
```

</details>

Bu ayrımın doğrulamasında GCC ve Clang ile beş hızlı test geçti. Derin profilin dört testi kaydedildi ve kale ve piyon oyun sonu 6 ply'da 11.030.083 düğümle yerelde doğrulandı. İlk derin Kaggle çalıştırmasının sonuçları yukarıda yer alıyor.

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

## Altı ve daha fazla at içeren konumlar

Güncellenen kural motoru, önceki Kaggle taramasında belirsiz kalan 34 FEN'in tamamında varsayılan 250.000 bütçeyle yasal bir mat yolu buldu. Ayrı izlenen altı atlı örnek de `ongoing` döndürdü. Hızlı kural testi üç yeni mat örneğini ve 149 yarım hamle sayacının getirdiği otomatik beraberlik sınırını kapsıyor. GCC 15.2 ve Clang 20.1.2 ile beş hızlı testin tamamı geçti.

Kaggle'da paylaşılan takip çalıştırması GCC 13.3.0 ile derlendi. At taraması 15,31 saniyede 242 örneğin 242'sini beklenen biçimde sınıflandırdı ve hiçbir belirsiz sonuç vermedi. Ayrı altı at örneği de `ongoing` döndürdü. Dört derin Perft testi dahil `extended` etiketli beş testin tamamı 39,83 saniyede geçti. CTest çıkış kodu 0 oldu. Paylaşılan çıktı kaynak commit kimliğini içermiyor.

## Karışık oyun sonları ve piyon duvarları

- 32 at–fil oyun sonunda sabit tohumlu 12 veya 13 yarım hamlelik mat dizileri doğrulanır. İki renk de mat eden taraf olarak kullanılır.
- 24 kapalı piyon duvarı örneğinde şahların erişebileceği bütün konumlar taranır. Piyon hamlesi, taş alma veya mat içeren bir devam varsa örnek reddedilir. Duvarın yüksekliği, yansıması, şahların başlangıç kareleri ve hamle sırası değiştirilir.
- Bloke piyon içeren 16 ek örnek yasal mat dizileriyle doğrulanır.

Örnekler test verisidir. Motorun kesin sınıflandırması beklenen sonuçla çelişirse test hata verir. Bütçe yetersiz kalırsa FEN ve beklenen sonuç yazılır. CTest bu durumda `Skipped` gösterir. Kaggle'da kaynak çekme hücresini çalıştırdıktan sonra aşağıdaki hücreyi bütünüyle çalıştırın. Hücre derin testleri etkinleştirir, bu testin hedefini derler ve derlediği klasörden çalıştırır. Test seçilemezse CTest hata verir.

```python
from pathlib import Path
import subprocess

work = Path("/kaggle/working")
source = work / "engine-source"
build = work / "engine-build-deep"

subprocess.run([
    "cmake", "-S", str(source), "-B", str(build),
    "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=ON",
    "-DCHESS_EXTENDED_TESTS=ON",
], check=True)
subprocess.run([
    "cmake", "--build", str(build),
    "--target", "chess_dead_position_batch", "--parallel",
], check=True)
subprocess.run([
    "ctest", "--test-dir", str(build),
    "-R", "^chess_dead_position_batch$", "--no-tests=error", "--verbose",
], check=True)
```

Yerelde 72 örneğin beklenen sonuçları, 242 mevcut at örneğinin mat dizileri ve kısa sınıflandırma doğrulandı. Uzun mat dizisi içeren bloke piyonlu iki örneğin yerel denemesi belirsiz döndü. Kaggle'da `38f7dde` kaynak sürümünün hedefi derlendi ve 72 örneğin tamamı değerlendirildi. 32 at–fil örneğinin 31'i, 24 piyon duvarının tamamı ve bloke piyonlu 16 canlı örneğin 5'i beklenen şekilde sınıflandırıldı. Kesin sınıflandırmalar arasında beklenen sonuçla çelişen örnek görülmedi. 12 belirsiz sonuç nedeniyle CTest testi 5,44 saniye sonunda `Skipped` olarak işaretledi.

<details>
<summary>Karışık oyun sonu taramasında belirsiz kalan 12 FEN</summary>

```text
2b3BN/1n6/6n1/6B1/5n2/1N1k4/K7/3b4 w - - 0 1
8/3K2N1/1k6/B7/8/7p/7P/8 b - - 0 1
8/3K2N1/1k6/8/8/2B4p/7P/8 w - - 0 1
8/7p/7P/7b/8/2K5/6n1/2k5 w - - 0 1
8/7p/7P/7b/8/2K5/8/2k1n3 b - - 0 1
k7/8/2K5/8/N4p1p/5P1P/4B3/8 b - - 0 1
k7/8/2K5/1B6/N4p1p/5P1P/8/8 w - - 0 1
8/8/3b1p1p/5P1P/8/8/2k5/Kn6 w - - 0 1
8/4b3/5p1p/5P1P/8/8/2k5/Kn6 b - - 0 1
2K1N3/8/k7/6p1/6P1/6p1/6P1/6B1 b - - 0 1
8/3K4/8/1Nk5/5p1p/3n1P1P/8/1N3B2 w - - 0 1
5n2/8/3N1p1p/5P1P/8/b7/K7/2k1n3 b - - 0 1
```

</details>

Kural motorunun takip sürümü, bu 12 FEN'in tamamında varsayılan 250.000 bütçeyle `ongoing` döndürdü. Hızlı regresyonlar dokuz hafif taşlı örneği, iki farklı mat eden renkle bloke piyonları ve 149 yarım hamle sınırını kapsıyor. 72 örneklik takip koşusunun tamamlandığı bildirildi. Ayrıntılı çıktı ve sınıflandırma sayıları paylaşılmadı.

## Piyon kilidini açan hamleler ve filli duvarlar

Aynı Kaggle hedefi 16 yeni örnekle toplam 88 konumu kapsıyor. Bunların 12'sinde normal piyon alışı, geçerken alma veya piyon sürüşüyle başlayan yasal mat dizileri yeniden oynatılır. Vezir ve kale terfisi, iki renk ve yatay yansıma kapsanır. Dört yeni kapalı duvar örneğinde fil hareket edebilse de şahların ve filin erişebildiği grafik hiçbir mat veya kilidi açan hamle üretmez.

İlk kısa denemede normal piyon alışlı örnek ile filli duvar örneği belirsiz kaldı. Arama, şah ve piyonlardan oluşan konumlarda piyonla başlayan mat yollarını ek bir adım derinlikte inceliyor. Piyonların önü rakip piyonlarla kapalıysa gevşetilmiş grafiğe aynı toplam bütçeden daha fazla pay ayırıyor. Yeni 16 örneğin tamamı varsayılan 250.000 bütçede yerelde beklenen sonuçla eşleşti. GCC ve Clang ile beş hızlı testin tamamı geçti.

Kaggle, `1998d6c` sürümünü GCC 13.3.0 ile derledi. Beş hızlı test 3,22 saniyede geçti. Hedefli derin test 2,57 saniyede 88 konumun tamamını beklenen biçimde sınıflandırdı. Dağılım 32 karışık at–fil, 24 kapalı piyon duvarı, 16 bloke piyonlu mat, 12 piyon hamlesi ve terfi içeren mat ve 4 filli piyon duvarı örneğiydi. Varsayılan 250.000 bütçede belirsiz sonuç kalmadı. CTest hedefi `Passed` olarak işaretledi ve çıkış kodu 0 oldu.

## İki tarafında da fil bulunan piyon duvarları

Duvarın iki yanında da fil hareket edebildiği 12 örnekte, iki şahın ve iki filin ulaşabileceği yasal konumlar taranır. Beklenen sonuç ölü konumdur. Dört canlı karşı örnekte bloke piyonlar taş alarak kilidi açar ve yasal mat dizisi yeniden oynatılır. Paket bu 16 ek örnekle 104 konuma ulaştı. Yerel sınıflandırmada 12 duvar ölü konum olarak doğrulandı ve dört canlı örnekte yasal bir mat yolu bulundu.

Bir önceki toplu Kaggle çıktısı 11 hedefin geçtiğini ve 44,60 saniyede tamamlandığını gösterdi. Bu koşuda 242 at örneği ile önceki 88 konumluk paket çalıştı. 104 konumluk paketin iki filli duvar satırı, yeni kaynak sürümü ve yeni kapsam bu çıktıyla doğrulanmadı.

Kaggle'da kaynak çekme hücresi oturumda bir kez çalıştıktan sonra aşağıdaki tek hücre güncel `main` sürümünü çeker ve bütün Aşama 1 testlerini başlatır. Derleme klasörü Git commit'ine bağlıdır. Çıktı `/kaggle/working/phase1-<commit>.log` dosyasına da yazılır.

```python
import subprocess
import sys

SOURCE_REF = "main"
fetch_private_ref()
subprocess.run(["git", "checkout", "--detach", "FETCH_HEAD"], cwd=SOURCE, check=True)
subprocess.run([sys.executable, str(SOURCE / "kaggle" / "run_phase1.py")], check=True)
```

Başarı için 11 CTest hedefinin tamamı `Passed` olmalı. Program 242 at örneğini ve 104 ölü konum örneğinin alt gruplarını sayı ve belirsiz sonuç bakımından kontrol eder. `Skipped` ve eksik kapsam, hücrenin hata vermesine yol açar.

## Aşama 1 toplu Kaggle doğrulaması

Kaynak sürümü `b660198` ile GCC 13.3.0 üzerinde beş hızlı test ve altı derin test dahil 11 CTest hedefinin tamamı 46,94 saniyede geçti. Dört derin Perft doğrulaması geçti. At taramasında 242 konum, ölü konum taramasında 104 konum beklenen sonucu verdi. Yeni iki filli duvar grubunun 12 örneği de çözüldü. İki taramada belirsiz sonuç kalmadı. `run_phase1.py` doğrulaması sıfır çıkış koduyla tamamlandı.

## Piyon terfisi sonrası mat ve yerel CPU sonucu

Tek piyonlu `7k/8/8/8/8/8/P7/K7 b - - 0 1` konumu varsayılan 250.000 bütçede `ongoing` döndürüyor. Regresyon testi terfiyle mata giden 28 yarım hamleyi tekrar oynatıyor. Yarım hamle sayacı 148 iken piyon hamlesiyle canlı kalan konum ve 149 iken otomatik beraberlikten önce mat yolu bulunmayan konum doğrulanıyor. Hızlı testler renk ve yön değişikliklerini, iki piyonlu örnekleri, kaleli oyun sonlarını ve rok hakkını da kapsıyor.

Windows'ta GCC 15.2 ile CMake Release derlemesinden sonra yerel CPU'da dört paralel test çalıştırıldı. 11 CTest hedefinin tamamı 33,35 saniyede geçti. 242 at örneği ve 104 diğer konumun tamamı doğru sınıflandırıldı. İki taramada belirsiz sonuç kalmadı.

## Açık kabul maddeleri

- 11 hedeflik Kaggle koşusu ve güncel 11 hedeflik yerel CPU koşusu geçti. Genel ölü konum doğrulaması açık. Motor, bütçe içinde sonucu kesinleştiremediği konumlarda `undetermined` döndürebilir. Arama ve öğrenmeye geçiş kural kabulüne bağlıdır.
- Özel GitHub arşivine örnek yükleme, kesinti ve geri yükleme denemesi ilk self-play'in giriş koşuludur.

## Aşama 2 arama prototipi

Kaggle'da `RUN_SEARCH_TESTS = True` ayarı 3 yarım hamlelik Alpha-Beta skorlarını budamasız Minimax ile karşılaştırır. Aynı girdiyle eylemin, skorun ve düğüm sayısının tekrarlanabildiğini doğrular. Mat, otomatik beraberlik, mevcut ve bildirilen hamleyle yapılabilen beraberlik talepleri, maç geçmişinin korunması ve belirsiz kural durumu test edilir. GitHub kaydı için `phase2-<commit>.log` dosyasından kaynak commit'ini, CTest sonucunu, süreyi ve düğüm sayımlarını alın. [Kaggle çalışma akışı](TRAINING.md)

### Aşama 2 Kaggle doğrulaması

Paylaşılan `phase2-93f8b4a6ebf6.log` çıktısında kaynak commit'i `93f8b4a6ebf65fff7d52e65e955d94cd178c2d61`, derleyici GCC 13.3.0 ve derleme türü `Release` olarak kaydedildi. `chess_search` hedefi 5,63 saniyede geçti. `run_phase2.py` çıkış kodu 0 oldu.

- Tek hamlede mat örneğinde Minimax 24, Alpha-Beta 9 düğüm ziyaret etti.
- Üçüncü yarım hamlede zorunlu mat örneğinde Minimax 1.229, Alpha-Beta 660 düğüm ziyaret etti.
- Siyahın hamle sırasında olduğu konumda sıfır puanlı ve özel değerlendirmeli karşılaştırmaların her birinde Minimax 54, Alpha-Beta 45 düğüm ziyaret etti.

Dört karşılaştırmada Alpha-Beta ve Minimax skorları eşleşti. Alpha-Beta tekrarlanan aramalarda aynı eylemi, skoru ve düğüm sayısını verdi.

## Aşama 3 model doğrulaması

PC'de beş hızlı kural testine ek olarak `./build/chess_model_tests --smoke` aynı tohumla başlatmayı, normalize WDL çıktısını ve checkpoint gidiş-dönüşünü kontrol eder. Kaggle'da `RUN_MODEL_TESTS = True` tam paketi çalıştırır. Paket ham tahta ve durum girdilerini, büyük logit değerlerinde `softmax` hesabını, sayısal türev ile SGD gradyanını, bozuk checkpoint'leri, kayıtlı adımdan devamı ve Alpha-Beta entegrasyonunu doğrular. Başarılı koşu, tohum `1` ile başlangıç checkpoint'ini oluşturur ve tahminini rapora yazar.

### Aşama 3 Kaggle sonucu

Paylaşılan `phase3-943c5324f00c.log` çıktısında `943c5324f00ce57c248a6705bf1c08a11e9fd6f7` kaynak sürümü GCC 13.3.0 ile `Release` olarak derlendi. `chess_model` 0,56 saniyede geçti. Toplam CTest süresi 0,57 saniye oldu.

Kaggle koşusu tohum `1` ve sıfır SGD adımıyla `phase3-943c5324f00c-seed-1.bwdl` dosyasını üretti ve diskteki dosyayı yükleyerek başlangıç konumu için WDL tahminini hesapladı. [Başlangıç modeli kaydı](MODEL_HISTORY.md#ilk-başlangıç-modeli)

## Aşama 0–3 toplu doğrulaması

Kaggle not defterindeki `RUN_ACCEPTANCE_TESTS = True` ayarı dört plan belgesini kontrol eder ve tek bir kaynak commit'inden bütün test hedeflerini derler. 11 kural ve derin Perft testinin ardından bağımsız yasal hamle karşılaştırması, arama testi, model testi ve başlangıç checkpoint'i gidiş-dönüşü çalışır. Başarı satırı `Aşama 0–3 toplu doğrulaması geçti` olur. Rapor `acceptance-<commit>.log`, karşılaştırma ayrıntıları `legal-moves-<commit>.json` dosyasına yazılır.

Genel ölü konum doğrulaması açık bir kural maddesidir. Aşama 4'ün ilk self-play koşusundan önce özel arşive örnek aktarım ve kesinti sonrası geri yükleme ayrıca doğrulanır.

### Kaggle toplu koşu sonucu

`acceptance-7b5afe68971e.log` raporunda `7b5afe68971e59f2037d9570ad3f997b2ebedb78` sürümü GCC 13.3.0 ile tek derlemeden doğrulandı. Dört plan belgesi bulundu ve 13 CTest hedefinin tamamı geçti. Toplam koşu süresi 150,64 saniye oldu.

- Aşama 1'in 11 hedefi 47,05 saniyede geçti. 242 at ve 104 ölü konum örneğinin tamamı beklenen sonuca ulaştı.
- Bağımsız karşılaştırmada 287.371 konum ve 11.284.723 yasal hamle eşleşti. Hamle sonrası FEN ve geri alma denetimi 260.416 kez geçti. Karşılaştırma 77,62 saniye sürdü.
- Aşama 2 arama testi 6,31 saniyede, Aşama 3 model testi 0,58 saniyede geçti. Tohum `1` ile üretilen checkpoint, ilk Kaggle model dosyasıyla aynı SHA-256 özetini verdi. [Başlangıç modeli](MODEL_HISTORY.md#ilk-başlangıç-modeli)

## Aşama 4 sentetik arşiv provası

`python -B kaggle/run_archive_probe.py --cli build/chess_cli` mevcut derlemeyle kısa provayı çalıştırır. `--cli` verilmeden Kaggle'da çalıştırıldığında motoru derler ve `archive-probe-<commit>.log` raporunu üretir. Sentetik iki işin hareketleri motorla yeniden oynatılır. Prova, manifest öncesi kesintiyi, aynı parça için tekrar denemeyi, yarım kalan işin yeni denemesini, tamamlanmış kayıtların birleştirilmesini ve bozuk verinin reddedilmesini sınar.

Varsayılan Kaggle koşusu hem geçici dizin provasını hem de özel GitHub Release ekleri ve Git manifestleri üzerinden canlı aktarım, özet doğrulaması, tekrar deneme ve geri yüklemeyi çalıştırır. Yalnızca geçici dizin provası için `ARCHIVE_REPO` boş bırakılabilir. Otomatik raporun `archive_probe` alanı bu iki koşuyu `local_simulation` ve `private_github` değerleriyle ayırt eder. [Kaggle ve GitHub rapor ayarları](TRAINING.md#otomatik-github-test-raporları)

### Sentetik self-play kontrolleri

Kaggle arşiv provası `chess_self_play` hedefini de çalıştırır. Sentetik konumlarda aramanın matı ve gerekçeli beraberlik talebini kaydetmesi, aynı tohumla yasal keşif hamlesinin tekrarlanması ve kesinti, yarım hamle sınırı veya belirsiz kural durumunda maçın sonuçsuz kalması sınanır. İlk veri üreten self-play koşusu için özel arşiv doğrulaması gerekir.

### Canlı Kaggle arşiv sonucu

`ade7a06d6fbcc098b4330ad610d3ea226dda189f` kaynak sürümüyle `chess_self_play` 1,26 saniyede geçti. Özel GitHub arşivinden geri yüklenen üç sentetik kayıt tekrar oynatıldı. Aktarım, SHA-256 doğrulaması ve tamamlanmış kayıtları çoğaltmadan kurtarma geçti. `private_github` koşusu 14,07 saniye sürdü ve sonuç otomatik olarak rapor dalına gönderildi. [GitHub test raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-ade7a06d6fbc-514c3222442142cfa9ae75cb7050f8ca.json)

`48aa5900b2e9113fd2b5df165018ba7635f7c67e` sürümündeki varsayılan `Run All` akışı da aynı özel arşiv denetimlerini 8,70 saniyede ve çıkış kodu 0 ile tamamladı. [Tek tıkla canlı prova raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-48aa5900b2e9-ec2e72b0df7c43378a82f14fccf7fca6.json)

### İlk gerçek self-play pilotu

`038b4584b4757f569303f4ff1d9d379e25165dda` Kaggle koşusunda sentetik self-play ve özel arşiv doğrulaması geçti. İlk oyun iki yarım hamleden sonra 60 saniyelik sınırda durdu. Kayıt `interrupted` ve sonuç `null` olarak özel arşive alındı. Maç ile sıfır eğitim adımlı model arşivden geri indirilerek doğrulandı. Toplam koşu 91,38 saniye sürdü. [GitHub pilot raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-038b4584b475-b37ca13631134fb6a729a5d0c03b2615.json)

İkinci kısa pilot aynı başlangıcı, tohumu, modeli ve süre sınırını kullandı. Önce 11 kural testi, sentetik self-play ve özel arşiv doğrulaması geçti. Motor 30,50 saniyede üç yarım hamle oynadı ve bir oyun durumunu kesinleştiremediği için `rule_undetermined` sonucuyla durdu. Maç kaydı `bilge-self-play-pilot-v2` arşivine alındı. [GitHub pilot raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-40effc1ce848-de7f5b3db59649b19569c46eac8419ee.json)

Üçüncü pilot ek yasal mat dizisi aramasıyla dört yarım hamle sınırına 56,86 saniyede ulaştı. 12 test ve özel arşivden geri yükleme geçti. Belirsizlik oluşursa motor sonucu boş bırakır ve belirsiz konumu özel maç kaydına ekler. [GitHub pilot raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-d25d8582ac36-399f7fbc25a8485e9f68db8d20625f6d.json)

`phase4/archive` dalından çalışan mevcut not defterinde **Run All** iki yeni denemeyi başlatır. Kısa vezirli oyunsonunda tamamlanmış bir sonuç beklenir. Standart açılış pilotu sekiz yarım hamle ve 150 saniye ile sınırlıdır. Arşivden okunan kayıtlarda her hamleden önceki konum ile son durum yeniden doğrulanır. GitHub test özeti iki denemenin yarım hamle sayısını, oyun süresini ve durma nedenini ayrı ayrı yazar.

`b7e4d30505b0` Kaggle koşusunda 12 test geçti. Oyunsonu 0,74 saniyede dört yarım hamleyle mat oldu. Standart açılış yedi yarım hamle oynadı ve 150,03 saniyede süre sınırında durdu. İki kayıt da özel arşivden yeniden oynatıldı. [GitHub pilot raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-b7e4d30505b0-1bb7a6f1856b4d529ad6593fc1786dc3.json)

Beşinci açılış pilotu aynı model, tohum, üç yarım hamlelik arama ve sınırlarla çalışır. Raporun `pilot_timing` alanı her turun ve yarım kalan son turun sürelerini nanosaniye olarak içerir. `elapsed_ns` toplam tur süresidir. `rules_ns` oyun durumu ve beraberlik talebi kontrollerini, `model_ns` model değerlendirmesini ölçer. `search_ns`, aramanın toplamıdır ve arama içindeki kural ve model sürelerini de kapsar. `played: false` olan satırda hamle kaydedilmeden yapılan iş ölçülür. Arşiv özeti hamleleri, FEN'i veya model ağırlıklarını yayımlamaz.

`cb6c40aa63b2` Kaggle koşusunda 12 test geçti. Standart açılış pilotu yedi yarım hamle oynadı ve 150 saniye sınırında durdu. Bu sürenin 149,58 saniyesi kural kontrollerinde, 0,33 saniyesi model değerlendirmesinde geçti. [GitHub süre raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-cb6c40aa63b2-cded2fc65c104b9b9e954f8391870909.json)

Altıncı pilot aynı koşullarda yasal hamle üretimindeki ve mat dizisi aramasındaki değişikliği ölçer. Şah tehdit altında değilken şahın hatları dışındaki bir taşı oynatmak şahı bir kale, fil veya vezir saldırısına açamaz. Şah hamleleri, şah hattı üzerindeki taşların hamleleri, geçerken alma ve şah tehdidi altındaki konumlar hamle uygulanarak kontrol edilir. Mat dizisi araması son konumun tekrar sayısını aynı konum anahtarını ikinci kez hesaplamadan kullanır.

`44ba9c56d0a5` Kaggle koşusunda 12 test geçti ve açılış pilotu sekiz yarım hamle sınırına 122,32 saniyede ulaştı. İlk yedi yarım hamlenin süresi 126,84 saniyeden 92,81 saniyeye indi. [GitHub süre raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-44ba9c56d0a5-1239ae4b70c44e5aac4d15662391eec4.json)

Yedinci açılış pilotu 16 yarım hamle ve 300 saniye ile sınırlıdır. `pilot_timing` toplam kural süresine ek olarak hamle yasallığı denetimini (`legality_ns`), konum geçmişi işlemlerini (`repetition_ns`), ölü konum denetimini (`dead_position_ns`) ve yeniden kullanılan kural sonuçlarının sayısını (`rule_cache_hits`) yazar. Ölü konum süresi, kendi içinde yaptığı hamle ve tekrar kontrollerini de kapsar. Arama içinde tekrar kullanma aynı FEN'e ve yarım hamle saati sıfır olan konumlara uygulanır. Bu konumlardan önceki tahta düzeni bir daha oluşamaz. Belirsiz kural sonuçları yeniden kullanılmaz.

`babacc66806f` Kaggle koşusunda 12 test geçti. Açılış pilotu 16 yarım hamle sınırına 297,27 saniyede ulaştı. İlk sekiz yarım hamlenin süresi 122,31 saniyeden 116,65 saniyeye indi. Ölü konum denetimi 295,74 saniye sürdü ve arama 1.379 kural sonucunu tekrar kullandı. [GitHub süre raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-babacc66806f-74733132da5f4f62aa0efe957507e11b.json)

Sekizinci pilot aynı model, tohum, 16 yarım hamle ve 300 saniye sınırlarıyla çalışır. Ölü konum denetimi hareketli piyon bulunan konumlarda, bütün yasal hamleleri çıkarmadan bir yasal hamle seçerek kısa mat dizileri arar. Bu yoklamanın üst sınırı 4.096 konumdur. Geçerli bir mat dizisi bulunursa konumun oynanabilirliği kanıtlanır. Aksi halde önceki mat araması ve kesin arama kendi bütçeleriyle devam eder. Mat, beş tekrar ve 75 hamle sınırının önceliği korunur.

`16524e66885a` Kaggle koşusunda 12 test geçti. Pilot 16 yarım hamleye 156,36 saniyede ulaştı ve kaydı özel arşivden doğrulandı. Ölü konum denetimi 154,86 saniye sürdü. [GitHub süre raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-16524e66885a-1d1ed2be2741424eac19457e36393ef0.json)

Maç devam testi bir oyunun bölünerek ve kesintisiz oynandığında aynı hamleleri ürettiğini, değiştirilen keşif hamlesinin reddedildiğini ve üç tekrar talebinde tüm hamle geçmişinin kullanıldığını sınar. Kaggle raporundaki `pilot_resumed_from_ply` parça başında arşivden alınan yarım hamleleri, `pilot_added_plies` yeni hamleleri ve `pilot_checkpoint` doğrulanan devam kaydının numarasını gösterir.

Otomatik devam, tek notebook koşusunda her parçanın özel arşive yazıldığını doğruladıktan sonra sıradaki parçayı başlatır. `pilot_segments` koşuda yazılan parça sayısını, `pilot_session_stop` koşunun durma nedenini ve `pilot_result` varsa maç skorunu gösterir. Birden fazla parça çalıştığında `pilot_added_plies` ve `pilot_seconds` o koşunun toplamlarıdır. Kaggle oturumu beklenmeden kapanırsa arşivdeki son doğrulanmış kayıt geri yüklenir.

`6c8ebebe07b2` sürümüyle tek Kaggle koşusu 176'dan 243 yarım hamleye çıktı. Beş parçayı kaydetti ve bir piyon oyunsonundaki `rule_undetermined` nedeniyle durdu. Aynı sürümle sonraki koşu 15. devam kaydını doğruladı. [İlk koşunun raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-6c8ebebe07b2-e8d8f295674d4f6b95730c233b42cd88.json) · [Arşivden doğrulama raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-6c8ebebe07b2-697978888ed04825b8be7af7122d2aac.json)

Yönlendirmeli mat araması, şahların yanında en çok yedi piyon, kale veya vezir bulunan oyunsonlarını da kapsar. Bütçe elverdiğinde motor bu denetimi daha erken dener ve harcanan kısmı kalan bütçeden düşer. Arşivdeki belirsiz konumda piyon terfisi içeren 12 yarım hamlelik yasal mat dizisi doğrulandı. Yeni arama konumu oynanabilir olarak sınıflandırıyor.

`8a34f4f19f84` Kaggle koşusu 243'ten 351 yarım hamleye ilerledi. Yedi yeni parça doğrulandı ve 12 test geçti. Aramanın incelediği bir konumda tek yasal hamle kale almaktı. Ölü konum denetimi artık küçük oyunsonlarında böyle bir zorunlu taş alımını izler. Testler, alım sonrasında piyon terfisi mümkün olan konum ile iki çıplak şah kalan konumu ayrı ayrı doğrular. [Kaggle raporu](https://github.com/xdxddxdxd/bilge/blob/test-results/reports/kaggle/archive-8a34f4f19f84-574494336caf417f9bddccfca49e57a6.json)

## P1 ilk katman performansı

[Kaggle CPU ölçümü](https://www.kaggle.com/code/thisdoukan/bilge-p1-benchmark/versions/2) P0 ve P1 Release derlemelerini aynı oturumda karşılaştırdı. P0 başlangıç modeli ve aday ağırlıklarıyla dört tohumda ilk 48 yarım hamle oynandı. Zaman alanları çıkarıldığında hamleler ve arama düğümleri dahil tüm JSON sonuçları eşleşti. 8 CTest ve 18 Python testi geçti.

| Toplam süre | P0 | P1 |
| --- | ---: | ---: |
| Dört örnek | 15,598 sn | 5,502 sn |
| Model | 11,639 sn | 1,634 sn |
| Kurallar | 2,291 sn | 2,305 sn |

Bu 192 yarım hamlede hız oranı 2,84 oldu. Tam maç veya eğitim süresi ayrıca ölçülmelidir. Yeniden çalıştırmak için iki CLI yolunu ve Kaggle P0 çıktısındaki iki ağırlık dosyasını şu sırayla verin.

```sh
python kaggle/compare_p1.py p0/chess_cli p1/chess_cli baseline.bwdl candidate.bwdl
```

## P2 tam maç karşılaştırması

[Kaggle CPU koşusunda](https://www.kaggle.com/code/thisdoukan/bilge-p2-full-games/versions/2) P0 (`ddd55f4`), P1 (`4238492`) ve P2 Release derlemeleri aynı oturumda sırayla çalıştı. P2 arama sırasında devam ettiği doğrulanmış konumların durumunu yeniden hesaplamaz. Hamleyle üçlü tekrar talebini araştırmadan önce geri döndürülebilir geçmişte sıradaki taraf için iki eş konum bulunup bulunmadığına bakar. 50 hamle eşiği ayrı değerlendirilir. Genel oyun API'si kendi kontrollerini korur.

Her sürümde başlangıç ve aday modelleri ikişer maç kendi kendine, iki maç da aynı açılıştan renk değiştirerek birbirine karşı oynadı. Arama derinliği 3, ölü konum denetimi `material` idi. Profil sayaçları kapalıydı. Ölçüm CLI başlatma ve model yüklemeyi içerir. Sürüm sırası döndürüldü. [Maç bazında sonuçlar](docs/p2-full-games.json) altı farklı maç ve sürüm başına 837 yarım hamle kapsar. Her maçın CLI çıktısı üç sürümde eşleşti. Sürüm başına toplam 1.710.769 düğüm arandı.

| Sürüm | Toplam süre | P0'a göre hız |
| --- | ---: | ---: |
| P0 | 45,964 sn | 1,00× |
| P1 | 17,226 sn | 2,67× |
| P2 | 10,618 sn | 4,33× |

P2 bu örneklemde P1'in 1,62 katı hız sağladı. 8 CTest ve 18 Python testi geçti. Sonuç tek oturumdaki bu altı maçla sınırlıdır. Eğitim, arşiv aktarımı ve tam ölü konum denetimi ölçülmedi.

```sh
python kaggle/compare_full_games.py p0/chess_cli p1/chess_cli p2/chess_cli baseline.bwdl candidate.bwdl
```

## P3 tam maç karşılaştırması

[İlk Kaggle ölçümünde](https://www.kaggle.com/code/thisdoukan/bilge-p3-full-games/versions/1) tek değişiklik 2.048 girişli yaprak önbelleğiydi. Altı maçlık sürenin 10,379 saniyeden 10,985 saniyeye çıkması nedeniyle bu yapı seçilmedi.

[İkinci Kaggle ölçümünde](https://www.kaggle.com/code/thisdoukan/bilge-p3-full-games/versions/2) arama, düğümde üretilmiş yasal hamleleri yeniden liste oluşturmadan uyguladı. Dışarıdan gelen hamlelerin doğrulaması korundu. Her aramanın kendi 512 girişli tablosu yalnızca ham model puanını tutar. Tekrar anahtarı tablo gözünü seçer, isabet için tüm konum karşılaştırılır. Beraberlik hakları önbelleğe alınmaz. Materyal modunda yedi tersinir yarım hamleden önce, aynı konum daha önce değerlendirilmişse durum kontrolü de atlanabilir.

| Sürüm | Altı tam maçın ortalama toplam süresi |
| --- | ---: |
| P2 (61a19c3) | 10,638 sn |
| P3 önbellek kapalı | 6,062 sn |
| P3 önbellek açık | 5,892 sn |

[Ölçüm verileri](docs/p3-full-games.json) her oturum için ayrı kaydedildi. Her maç her sürümde iki defa oynandı. İkinci turda çalışma sırası ters çevrildi. İkinci oturumda 36 tam maçta her eşleşmenin JSON çıktısı aynı kaldı. Altı farklı maç 837 yarım hamle ve 1.710.769 düğüm içeriyor. 8 CTest ve 18 Python testi geçti. Bu örneklemde P3, P2'ye göre %44,6 daha az süre kullandı. Önbelleğin ek katkısı %2,8 süre tasarrufuydu. Bu küçük fark başka donanımlarda değişebilir. Ölçüm eğitim süresini veya farklı arama derinliklerini kapsamaz.

Aynı P0 ağırlıklarıyla iki sürümü karşılaştırmak için aşağıdaki ilk komut kullanılabilir. İkinci komuttaki ara derleme için yalnızca `include/chess/search.hpp` dosyasındaki `cache_leaves` varsayılanı `false` yapıldı.

```sh
python kaggle/compare_full_games.py p2/chess_cli p3/chess_cli baseline.bwdl candidate.bwdl
python kaggle/compare_full_games.py --isolate-cache p2/chess_cli direct/chess_cli p3/chess_cli baseline.bwdl candidate.bwdl
```

## P4 hamle sıralaması

Model kullanılan hızlı kural modunda arama, her iç derinlikte son iki başarılı yanıtı önce dener. Öneriler o konumun yasal hamleleri arasından seçilir ve her aramada sıfırlanır. Kök sırası, beraberlik taleplerinin önceliği ve tam kural modu değişmedi. Yeni testler Minimax ile skor eşitliğini, tekrarlanabilirliği ve eşit skorda ilk kök hamlesinin korunmasını kontrol eder.

| Kaggle CPU oturumu | Referans | P4 | Hız oranı |
| --- | ---: | ---: | ---: |
| [P3 karşılaştırması](https://www.kaggle.com/code/thisdoukan/bilge-p4-full-games/versions/1) | 6,879 sn | 2,567 sn | 2,68× |
| [P0 karşılaştırması](https://www.kaggle.com/code/thisdoukan/bilge-p4-full-games/versions/2) | 46,110 sn | 2,437 sn | 18,92× |

Her satır ayrı bir oturumda aynı altı tam maçın iki tekrarı üzerinden ölçülen ortalama toplam süreyi gösterir. Her maçta sürümler dönüşümlü çalıştırıldı. Her oturumda 24 maç oynandı. [Ham ölçümler](docs/p4-full-games.json) aynı açılış, model, keşif ve tohum ayarlarını kullanır. Düğüm sayısı dışında tüm maç çıktıları eşleşti. Her sürümde tekrarların hamle bazında düğüm sayıları da eşleşti. Altı maçta 837 yarım hamle için kaydedilen arama düğümü toplamı 1.710.769'dan 646.005'e indi (%62,24 azalma). 8 CTest ve 18 Python testi geçti. Bu ölçümler üç yarım hamlelik arama ve materyal moduyla sınırlıdır. Eğitim, ağ aktarımı ve oyun gücü ölçülmedi.

```sh
python kaggle/compare_full_games.py --ordering p3 p3/chess_cli p4/chess_cli baseline.bwdl candidate.bwdl
python kaggle/compare_full_games.py --ordering p0 p0/chess_cli p4/chess_cli baseline.bwdl candidate.bwdl
```

## P5 artımlı model değerlendirmesi

Arama ve self-play komutları modelin sabit bir kopyasını kullanır. Her etkin girişin 16 ağırlığı bellekte yan yana tutulur. Her değerlendirmede 64 kare taranır. Önceki konumla aynı kalan ilk taş gruplarının ara toplamları korunur. İlk farklı gruptan itibaren toplama sırası değiştirilmeden hesap yenilenir. Hamle sırası, rok hakları, geçerken alma ve yarım hamle sayacı ayrıca işlenir. Her iş parçacığı kendi değerlendirme nesnesini kullanmalıdır. Eğitim, checkpoint biçimi ve referans tahmin yolu korunur.

| Kaggle CPU oturumu | Maç başına tekrar | Referans | P5 | Hız oranı |
| --- | ---: | ---: | ---: | ---: |
| [P4 karşılaştırması](https://www.kaggle.com/code/thisdoukan/bilge-p5-full-games/versions/1) | 4 | 2,317 sn | 1,380 sn | 1,68× |
| [P0 karşılaştırması](https://www.kaggle.com/code/thisdoukan/bilge-p5-full-games/versions/2) | 2 | 45,175 sn | 1,386 sn | 32,60× |

[Maç bazında ölçümler](docs/p5-full-games.json) iki ayrı oturumdan gelir. Her satırdaki süre, altı tam maçın ortalama toplamıdır. Her iki sürüm de aynı oturumda dönüşümlü çalıştırıldı. P4 ve P5 aynı 837 yarım hamleyi ve 646.005 arama düğümünü üretti. P0 karşılaştırmasında P4 hamle sıralaması nedeniyle düğüm sayısı farklıdır. Diğer tüm maç alanları eşleşti. Her oturumda 8 CTest ve 18 Python testi geçti. Model testinde 1.782 karşılaştırmada referans WDL olasılıkları ve puanlar birebir eşleşti. Sonuçlar üç yarım hamle derinliği ve materyal moduyla sınırlıdır. Eğitim, veri aktarımı ve oyun gücü bu ölçüme dahil değildir.

```sh
python kaggle/compare_full_games.py --inference p4/chess_cli p5/chess_cli baseline.bwdl candidate.bwdl
python kaggle/compare_full_games.py --inference --ordering p0 p0/chess_cli p5/chess_cli baseline.bwdl candidate.bwdl
```

## P6 toplu üretim ve analiz tutarlılığı

[Kaggle CPU ölçümü](https://www.kaggle.com/code/thisdoukan/bilge-p6-bulk/versions/1) P5 (`3b0a297`) ve P6 sürümlerini aynı oturumda dört işçiyle sırayla çalıştırdı. P6 tek bir işçi havuzu kullanır. Bir parça arşivlenirken sıradaki parça işlenebilir. En fazla iki parça bekler. Arşiv yazımı tek iş parçacığında ve sırayla yapılır. Yasal hamle varlığı kontrolü ilk uygun taşı bulunca durur.

P0 başlangıç modeliyle 1.000.000–1.000.999 tohumları, %10 keşif, materyal modu ve 3 yarım hamle derinliği kullanıldı. Her sürüm 1.000 tam maç oynadı. 50 maçlık 20 parçanın sıkıştırması, bellek içi arşive yazılması, geri okunması ve doğrulanması süreye dahildir. Derleme, GitHub ağ trafiği, eğitim ve analiz karşılaştırması ölçüm dışındadır.

| Ölçüm | P5 | P6 |
| --- | ---: | ---: |
| Geçen süre | 211,74 sn | 181,59 sn |
| CPU süresi | 792,44 sn | 716,17 sn |
| Ortalama kullanılan çekirdek | 3,74 | 3,94 |
| Maç/sn | 4,72 | 5,51 |

[Ölçüm kaydında](docs/p6-bulk.json) toplam süre %14,24 azaldı ve saniyedeki maç sayısı %16,60 arttı. Bu tek koşuda iş zamanlaması ve erken hamle kontrolü birlikte ölçüldü. Her maçın CLI çıktısı aynıydı. Sürüm başına 336.934 yarım hamle ve 179.085.912 kayıtlı arama düğümü vardı.

Her maçtan bir hamle geçmişi seçildi. 1.000 farklı geçmişte eğitilmiş P0 adayıyla P0, P5 ve P6 aynı arama derinliğini, puanı ve eylemi verdi. P0 toplam 1.918.740, P5 ve P6 ayrı ayrı 817.034 düğüm ziyaret etti. Bu deney sabit derinlikte çıktı tutarlılığını ölçer. Elo veya zaman kontrollü oyun gücü ölçülmedi. 8 CTest ve 19 Python testi geçti.

Linux üzerinde ayrı P5 ve P6 kaynak dizinleriyle aşağıdaki komutlar yeni bir çıktı dizininde çalıştırılır. Son komutun ürettiği report.json ve analysis.json dosyaları ile her sürümün games.jsonl.gz dosyası Kaggle çıktısında da bulunur.

```sh
mkdir measurements
python kaggle/compare_bulk.py measurements/p5 4 baseline.bwdl p5/chess_cli --source p5-source
python kaggle/compare_bulk.py measurements/p6 4 baseline.bwdl p6/chess_cli --source .
python kaggle/compare_bulk.py measurements 4 candidate.bwdl p0/chess_cli p5/chess_cli p6/chess_cli
```

## P7 derinlik karşılaştırması

[Kaggle deneyi](https://www.kaggle.com/code/thisdoukan/bilge-p7-depths/versions/1) P0 adayının aynı ağırlıklarını ve hızlı materyal modunu kullandı. [Sonuç dosyası](docs/p7-depths.json) her eşleşmeyi daha derin arama açısından verir. Varsayılan 3 yarım hamledir. `--depth` iki tarafın derinliğini belirler, `--black-depth` yalnızca siyahı değiştirir.

| Yarım hamle | Ortalama arama | Medyan | Toplam düğüm |
| --- | ---: | ---: | ---: |
| 3 | 2,06 ms | 1,76 ms | 109.289 |
| 4 | 10,14 ms | 9,26 ms | 634.735 |
| 5 | 53,67 ms | 48,30 ms | 3.522.179 |

Tüm derinlikler aynı 50 açılış ve 50 maç ortası örneğini sırayla analiz etti. Süreler motorun arama çağrısını kapsar. P6 ve P7'nin 3 yarım hamlede puanı, eylemi ve düğüm sayısı 100 örnekte eşleşti. Üç derinlikte küçük konumlarda Minimax karşılaştırması ve mat mesafesi doğrulandı. 8 CTest ve 19 Python testi geçti.

| Eşleşme | Galibiyet | Beraberlik | Yenilgi | Puan | Beyaz puanı | Siyah puanı |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4–3 | 83 | 9 | 8 | %87,5 | %87 | %88 |
| 5–3 | 84 | 0 | 16 | %84 | %68 | %100 |
| 5–4 | 84 | 9 | 7 | %88,5 | %88 | %89 |

P0 değerlendirme listesindeki ilk 50 açılışın her biri renkler değiştirilerek iki kez oynandı. Keşif ve süre sınırı kapalıydı. Beraberlik yarım puandır. 300 maç dört işçiyle 260,1 saniyede tamamlandı. Açılış çiftini örnek birimi kabul eden iki taraflı Hoeffding aralıkları üç karşılaştırma için Bonferroni düzeltmesiyle hesaplandı. Bağımsız açılış varsayımında eşzamanlı %95 alt sınırlar sırasıyla %65,6, %62,1 ve %66,6 oldu. Özellikle 5–3 sonuçlarındaki renk farkı bu örneklemle sınırlı yorumlanmalıdır. Eşit saat altında oynama ve dış rakiplere karşı Elo ölçülmedi.

P0 çıktı klasörü candidate.bwdl, evaluation.json ve evaluation-games.jsonl.gz içermelidir. P6 karşılaştırması isteğe bağlıdır. Çıktı için yeni bir dizin kullanın.

```sh
python kaggle/compare_depths.py p7/chess_cli phase5-75210a02-841 depths --previous p6/chess_cli --jobs 4
p7/chess_cli search --model candidate.bwdl --depth 5 --dead-check material --profile-timing
p7/chess_cli self-play --model candidate.bwdl --depth 4 --black-depth 5 --dead-check material --seconds 0 --max-plies 20000 --exploration-percent 0
```

## P8 veri ve turnuva doğrulaması

[Bağımsız denetim](https://www.kaggle.com/code/thisdoukan/bilge-p8-audit/versions/1) her iki eğitim grubunun ham verisini TSV satırlarıyla, aday ağırlıklarını ve konum anahtarlarını kayıtlı SHA-256 değerleriyle karşılaştırdı. [Denetim sonuçları](docs/p8-audit.json) 5.000 ve 1.000 benzersiz maçı doğruluyor. Ham oyunlar ve ağırlıklar özel Kaggle çıktılarındadır.

Değerlendirmede iki adayın P8 eğitim konumları ve renk dönüşümleri dışlandı. Sekiz rastgele yarım hamlelik 200 farklı açılışın her biri renkler değiştirilerek iki kez oynandı. Arama derinliği 5, ölü konum modu material, keşif %0 ve süre sınırı kapalıydı. 400 maç 37.257 yarım hamlede tamamlandı. 390 mat, 7 elli hamle talebi ve 3 üçlü tekrar talebi kaydedildi. D4 beyazla 187 galibiyet, 2 beraberlik, 11 yenilgi ve siyahla 120 galibiyet, 8 beraberlik, 72 yenilgi aldı. D4 122 açılış çiftini kazandı, 72 çifti eşit bitirdi ve 6 çift kaybetti. Bağımsız açılış varsayımıyla iki taraflı %95 Hoeffding aralığı %68,4–87,6 oldu.

Linux üzerinde her çıktı dizini yeni olmalıdır. Üretim ve turnuva kaynak sürümleri sırasıyla b899f96 ve c9ad2f2 idi. P0 ağırlık dosyasının SHA-256 değeri başlangıçta denetlenir.

```sh
python tests/p8_tests.py build/chess_cli
python kaggle/p8_train.py build/chess_cli candidate.bwdl p8-d4 4 "$(git rev-parse HEAD)"
python kaggle/p8_train.py build/chess_cli candidate.bwdl p8-d5 5 "$(git rev-parse HEAD)"
python kaggle/p8_evaluate.py build/chess_cli p8-d4 p8-d5 p8-match "$(git rev-parse HEAD)"
```

## P9 iç lig ve Colab doğrulaması

[Ölçüm kayıtları](docs/p9-results.json) iki ayrı Kaggle koşusunu ve Colab kontrolünü içerir. P8'de kullanılan aynı 200 açılıştan başlayarak P0 adayını D4 ve D5 ile ayrı ayrı karşılaştırdık. Renkler her açılışta değiştirildi. Keşif kapalı, derinlik 5, kural modu material, oyun başına süre sınırsızdı. İki yeni karşılaştırma için Bonferroni düzeltmeli iki taraflı Hoeffding alt sınırları bağımsız açılış varsayımıyla D4 için %88,03 ve D5 için %86,03 oldu. Bu sonuçlar farklı açılış dağılımlarında veya dış rakipler karşısında Elo ölçümü değildir.

[Ham kayıt denetimi](https://www.kaggle.com/code/thisdoukan/bilge-p9-audit/versions/1) 800 oyunun açılışlarını, renkleri, derinliği, sonuçları ve model kimliklerini kontrol etti. Her iki Kaggle eğitim çıktısı ve P8 turnuva klasörü gereklidir. Her karşılaşma için ayrı çıktı dizini verilir.

```sh
python kaggle/p9_league.py build/chess_cli phase5-75210a02-841/candidate.bwdl p8-d4 p8-match p9-d4 "$(git rev-parse HEAD)"
python kaggle/p9_league.py build/chess_cli phase5-75210a02-841/candidate.bwdl p8-d5 p8-match p9-d5 "$(git rev-parse HEAD)"
```

[Colab CPU not defteri](colab/p9_cpu.ipynb) P7 motorunda 12 CTest kontrolünü, ardından 2 işçiyle 1.000 eğitimsiz başlangıç modeli maçını çalıştırır. P7 ile P9 arasında arama ve self-play değişmedi. 475 saniyede 336.934 yarım hamle ve 179.085.912 arama düğümü kaydedildi. Maçlar tohum sırasına göre sıralanıp ek tohum alanı çıkarıldığında standartlaştırılmış JSON satırlarının SHA-256 özeti Kaggle P6 çıktısıyla aynıydı. Colab bir gzip akışına yazdı, P6 parça arşivlemesi kullandı. Bunlar birebir donanım hız testi değildir.
