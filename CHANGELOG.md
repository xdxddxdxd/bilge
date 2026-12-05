# Değişiklik geçmişi

## İlk kural motoru

- Ana talimat, aşama kapıları, veri şeması ve GitHub arşiv tasarımı belgelendi.
- C++20 ile yasal hamle üretimi, FEN, hamle geri alma, Perft ve maç durumları eklendi.
- SAN ve PGN okuma, doğrulama ve normalleştirme ile Kaggle derleme not defteri eklendi.
- GCC ve Clang ile testler geçti. Ölü konumda bütçesi tükenen örnekler ve gerçek Kaggle doğrulaması için [test raporuna](TESTING.md) bakın.

## P0: hızlı self-play ve ölçülebilir değerlendirme

- Materyal tabanlı ölü konum modu, paralel ve devam edilebilir toplu self-play, paralel 200 çiftlik değerlendirme ve tek Kaggle not defteri eklendi.
