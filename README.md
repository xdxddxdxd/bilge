# Sıfırdan öğrenen satranç motoru

Türkiye çıkışlı özgün bir C++20 satranç motoru. İlk teslim standart satranç kuralları, maç geçmişi, FEN, SAN, PGN ve doğrulama araçlarına odaklanır. Öğrenme aşamasında eğitim kaynağı motorun kendi maçları olacaktır.

[Proje planı](PLAN.md) · [Ana talimat](docs/PROJECT_BRIEF.md) · [Mimari](ARCHITECTURE.md) · [Veri şeması](DATA_SCHEMA.md) · [Testler](TESTING.md) · [Kaggle rehberi](TRAINING.md) · [Kararlar](DECISIONS.md)

## Derleme

Windows ve Linux'ta C++20 derleyicisi ve CMake ile CPU üzerinde çalışır. Tam yerel doğrulama komutları [TESTING.md](TESTING.md#yerel-cpu-ile-tam-doğrulama) dosyasındadır.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build -L quick --output-on-failure
```

```sh
./build/chess_cli perft 4
./build/chess_cli legal
./build/chess_cli fen
./build/chess_cli status --moves g1f3 g8f6 f3g1 f6g8
./build/chess_cli search --moves e2e4 e7e5
./build/chess_cli pgn validate maclar.pgn
./build/chess_cli pgn normalize maclar.pgn
```

`perft`, `legal`, `fen`, `status` ve `search` komutları `--fen "FEN"` kabul eder. `status` ve `search`, oynanmış hamleleri `--moves` ardından standart koordinat gösterimiyle alır. `status`, `search` ve PGN komutlarında `--dead-budget N` ölü konum arama bütçesini değiştirir. Geçerli komutlarda çıkış kodu 0, geçersiz girdide 1, kesinleştirilemeyen bir kural durumunda 2 olur. `status --intended MOVE`, hamleyi oynamadan doğabilecek beraberlik talebini gösterir. C++ kütüphanesinin herkese açık başlıkları `include/chess` altındadır.

`search`, 3 yarım hamlelik Alpha-Beta aramasının düğüm sayısını, hamle sırası kendisinde olan tarafın puanını ve seçilen eylemi yazar. `bestmove` oynanacak hamleyi gösterir. `action=claim_draw`, varsa beraberlik talebinde bildirilecek hamleyi `intended` alanında verir. `action=none` bitmiş oyunu, `search=undetermined` ise kesinleştirilemeyen kural durumunu gösterir.

## Aşama 3 modeli

```sh
./build/chess_cli model init 1 baseline.bwdl
./build/chess_cli model predict baseline.bwdl
./build/chess_cli search --model baseline.bwdl --moves e2e4 e7e5
```

`model init` verilen tohumla eğitimsiz bir model oluşturur ve yeni bir checkpoint dosyası yazar. `model predict` başlangıç konumunu veya `--fen` ile verilen konumu değerlendirir. `win`, `draw` ve `loss` hamle sırasındaki tarafın olasılıklarıdır. `search --model` bu tahminlerden yaprak puanı hesaplar. `search` seçeneksiz çağrıldığında sıfır yaprak puanıyla çalışır.

## Deneysel sürümler

[P17 arama ve test sonuçları](docs/P17.md) · [P18 ağ seçenekleri ve mimari pilotu](docs/P18.md)
