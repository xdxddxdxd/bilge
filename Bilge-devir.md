# Bilge satranç motoru — P16 sonrası bağımsız inceleme

Bilge'yi devralıyorsun. Önce salt okunur bir teknik inceleme yap. Kod değiştirme, GitHub'a gönderim yapma, eğitim veya yeni maç başlatma. Aşağıdaki özetin doğruluğunu kod ve arşiv üzerinden kontrol et. Erişemediğin verileri ve çalıştıramadığın testleri açıkça belirt.

## GitHub üzerinden inceleme

- [P16 kaynak kodu](https://github.com/xdxddxdxd/bilge/tree/phase5/p16) için `phase5/p16` dalını aç. [P16 uygulama ve test sürümü](https://github.com/xdxddxdxd/bilge/tree/75b3ae8eb8c933b20b89e39bdcdb691628592314) devir belgesi eklenmeden önceki sabit kayıttır. [P15 ile farklarını](https://github.com/xdxddxdxd/bilge/compare/0e3144173e8db86d187d00f88bfcc3b604024519..75b3ae8eb8c933b20b89e39bdcdb691628592314) incele.
- [Proje talimatı](docs/PROJECT_BRIEF.md), [mimari](ARCHITECTURE.md), [P15 eğitim raporu](docs/P15.md) ve [P16 ölçüm raporu](docs/P16.md) ile başla. [Elo ölçümü](docs/p16-benchmark.json) ve [Stockfish serisi](docs/p16-duel.json) ayrı dosyalardadır.
- [Özel eğitim arşivi](https://github.com/xdxddxdxd/bilge-archive/tree/c0089acec1eeacc81da704ee048e7732293cb55e) için `p10` dalının P16 sonuçlarını içeren sabit kaydını kullan. [Üçüncü eğitim turu](https://github.com/xdxddxdxd/bilge-archive/tree/c0089acec1eeacc81da704ee048e7732293cb55e/rounds/000003), [modeller](https://github.com/xdxddxdxd/bilge-archive/tree/c0089acec1eeacc81da704ee048e7732293cb55e/models) ve [P16 maçları](https://github.com/xdxddxdxd/bilge-archive/tree/c0089acec1eeacc81da704ee048e7732293cb55e/external/p16) burada bulunur.
- Arşiv için GitHub okuma izni gerekir. Erişimin yoksa kodu ve yayımlanmış raporları incelemeye devam et. Ham verilerden doğrulayamadığın sonuçları raporunda belirt. Gizli anahtar isteme veya verileri başka bir servise yükleme.

## İnceleme sırası

1. docs/PROJECT_BRIEF.md, README.md, ARCHITECTURE.md, TRAINING.md, DATA_SCHEMA.md ve docs/P10.md ile docs/P16.md arasındaki aşama belgelerini oku. Belgeler ile uygulama arasındaki farkları kaydet.
2. src ve include içindeki satranç kurallarını, hamle üretimini, aramayı, değerlendirmeyi ve öğrenme kodunu izle. Beyaz ve siyah için skor işaretlerini, beraberlikleri ve arama sınırlarını kontrol et.
3. kaggle/p10.py, kaggle/round_integrity.py, kaggle/replay_pool.py ve senkronizasyon kodunu incele. Özel arşivde rounds/000003 altındaki plan.json, training.json ve decision.json ile başla. Önceki turlara geri git. Model zincirini, veri tekrarını, eğitim/test ayrımını, kesintiden sonra devam etmeyi ve terfi kararını doğrula.
4. Ana modelin beklenen SHA-256 özeti `80cbb1ba3934c98b2a7e1da5c1b4193b05b6cc777035be043ce73b00832ace68`. Arşivde models altında aynı adla .bwdl dosyasını kontrol et. P15'te 20.000 yeni maçtan 19.930 benzersiz oyun ve 2.000 eski oyun kullanıldı. Aday önceki modele karşı 276/400 puanla kabul edildi.
5. tests/p14_benchmark.py, tests/p14_report.py, tests/p15_colors.py, tests/p16_report.py ve docs/P16.md üzerinden ölçümü incele. Arşivde external/p14 ile external/p16/benchmark ve external/p16/duel kayıtlarını karşılaştır. Mevcut kayıtları yeniden oynatıp doğrula. Stockfish maçlarını eğitim verisine katma.
6. P16'da Stockfish 16 UCI_Elo 1320 karşısında 59/96 puan, her renkte 29,5/48 ve yaklaşık 1401 nominal performans raporlandı. Bu resmî Elo değildir. Ayrı seride Elo sınırı kapalıyken iki motor da 5 yarım hamlede oynadı. Bilge 0 galibiyet, 7 beraberlik, 17 yenilgi aldı. İki seriyi birleştirme. Kayıpları oyun, renk ve hamle numarasıyla incele. Sonuçtan tek başına hata nedeni çıkarma.

## Beklediğim çıktı

Önce mimariyi ve veri akışını özetle. Ardından önem sırasına göre bulgularını dosya ve satır, mümkünse maç ve hamle, yeniden üretim adımı ve önerilen testle sun. Doğrulanmış hataları hipotezlerden ayır. Ölçümlerin güvenilirliğini değerlendir. Son olarak P17 için en önemli üç işi ve başarı ölçütlerini öner. Uygulamaya geçmeden önce raporu paylaş.
