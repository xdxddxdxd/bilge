# Veri sözleşmesi, sürüm 1

## Kimlikler ve kayıt

Tüm kayıtlar UTF-8 JSON'dur. Satır sonu LF, tarih UTC ISO 8601, içerik özeti küçük harfli SHA-256 hex olur. Tohumlar diller arasında 64 bit hassasiyeti korumak için ondalık dizge olarak saklanır. Büyük veri parçaları gzip sıkıştırılmış JSONL'dir. Bir satır bir ham kayıttır. Parça dosya adı sıkıştırılmış dosyanın SHA-256 özetini taşır ve dosya tamamlandığında sabitlenir.

Kimlikler birbirinden bağımsızdır. `engine_commit` tam Git commit özeti, `model_id` kendi sürüm dizgesine sahip model kimliği, `run_id` bir oturum UUID'si, `schema_version` veri türünün sürümü olur. Tamamlanan ve yarım kalan oyunların kimliği `run_id:ordinal:attempt` biçimindedir. `ordinal` iş sırası ve `attempt` gerçek oyun denemesidir. Aynı aktarımın tekrarında kimlik ve dosya değişmez. Kesilmiş bir denemenin yerine başlayan gerçek yeni oyun, farklı deneme numarası taşır. Bir iş sırası için en fazla bir tamamlanmış maç kabul edilir. Ayrı işler aynı hamle dizisini üretirse hepsi korunur.

## Ham maç kaydı

Aşağıdaki ana alanlar zorunludur. `evaluation` ve arama telemetrisi her hamlede değer varsa kaydedilir. Alternatif hamle puanları ve keşif ayrıntıları basit eklenti alanlarıdır. `moves` baştan sona koordinat hamleleridir. Hamle sırası, konum ve yarım hamle no başlangıç FEN'i ve hamle dizisiyle yeniden üretilebilir. Model ve arama ayarı standart durumda taraf bazında kaydedilir, hamleye özgü değişiklik varsa ilgili hamlede belirtilir.

```json
{
  "type": "game",
  "schema_version": 1,
  "game_id": "2b524dbb-443d-4de8-8ca4-11e131c45182:1:0",
  "run_id": "2b524dbb-443d-4de8-8ca4-11e131c45182",
  "ordinal": 1,
  "attempt": 0,
  "partition": "self_play",
  "engine_commit": "0123456789abcdef0123456789abcdef01234567",
  "started_at": "2026-12-02T08:00:00Z",
  "ended_at": "2026-12-02T08:00:01Z",
  "initial_fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
  "players": {
    "white": {"model_id": "model-v0.0.0", "search": {"algorithm": "alphabeta", "depth": 3}},
    "black": {"model_id": "model-v0.0.0", "search": {"algorithm": "alphabeta", "depth": 3}}
  },
  "seed": "8934620587592342831",
  "moves": [
    {
      "uci": "f2f3",
      "evaluation": {"kind": "wdl", "scale": "probability", "perspective": "side_to_move", "values": [0.3, 0.4, 0.3]},
      "search": {"depth": 3, "nodes": 248, "duration_ns": 625012},
      "exploration": {"policy": "epsilon_greedy", "epsilon": 0.1, "explored": true}
    },
    {"uci": "e7e5"}, {"uci": "g2g4"}, {"uci": "d8h4"}
  ],
  "ply_count": 4,
  "status": "complete",
  "result": "0-1",
  "termination": "checkmate"
}
```

`partition` değerleri `self_play`, `evaluation_internal`, `evaluation_external` olur. Sonuç tamamlanan kayıtlarda `1-0`, `0-1` veya `1/2-1/2` olur. `interrupted` ve `aborted` durumları `result: null` taşır, bitiş nedeni kesintiyi, sınırı veya hatayı belirtir. Bitiş nedenleri için kural kodları ve operasyon kodları ayrı tutulur. Beyan edilmiş beraberlikte gerekçe ve varsa bildirilen hamle saklanır. Bildirilen hamle oynanan listeye eklenmez. WDL olasılık sırası kazanma, beraberlik, kaybetmedir. Diğer değerlendirme türleri için birim ve perspektif açıkça kaydedilir.

## Manifestler ve model dosyaları

- **Parça manifesti** tür ve sürüm, bölüm, oturum, kayıt ve bayt sayıları, sıkıştırma türü, özet, ilk ve son sıra, bağlı asset kimliği ve uzak doğrulama anını taşır. Kayıt okuyucusu özet, JSONL şeması, oyun kimliği ve yasal yeniden oynatmayı doğrular. Çelişen kayıt kimlikleri işlem hatasıdır.
- **Eğitim manifesti** üst model ve aday model, kaynak kodu, veri parçalarının özetleri ve seçim kuralı, mimari, optimizer, batch, öğrenme oranı, adımlar, kayıp örnekleri, başlangıç/bitiş, donanım, tohumlar ve hataları taşır. Veri seçimi yalnızca tamamlanmış `self_play` kayıtlarından yapılır.
- **Değerlendirme manifesti** model kimlikleri, eşleştirilmiş başlangıç ve renkler, skorlar, arama bütçesi, W/D/L, performans, varsa koşullu Elo farkı, belirsizlik, örneklem ve karar gerekçesini taşır.
- **Model manifesti** model ve üst model kimliği, mimari sürümü, kod ve eğitim manifesti, ağırlık biçimi ve özeti, değerlendirme manifestleri ve tarihli terfi kararlarına bağlanır. Checkpoint modeli, optimizeri, eğitim adımını, rastgeleliği, iş sayacını, bekleyen işleri ve veri seçimini geri yüklemeye yeter.
- **Türetilmiş dosyalar** kendi şemalarını, üretici kodunu ve kaynak manifest özetlerini taşır. İnsan incelemesi için PGN, eğitim için daha verimli bir biçim seçilebilir.

İlk model checkpoint'i `.bwdl` biçimindedir. `BILGEWDL` imzasını izleyen `1` sürüm baytından sonra little-endian `uint64` tohum ve SGD adım sayacı gelir. Ardından 13.475 adet little-endian IEEE 754 `binary64` parametre bulunur. Gizli katman önce, çıktı katmanı sonra yazılır. Her nöronun ağırlıklarını bias değeri izler. Bu sürümde SGD güncellemesi rastgelelik veya ek optimizer durumu kullanmaz. Kaggle raporu başlangıç modelinin SHA-256 özetini kaydeder.

## GitHub aktarımı ve kurtarma

1. Yerel dosyayı son dosyayla aynı dizinde geçici adla yaz, diske aktar, özeti doğrula ve atomik yeniden adlandırmayla tamamla.
2. Tamamlanan parçaları ve checkpoint'leri yapılandırılan aralıkta özel deponun Release eklerine yükle. İçerik özetinden türetilen dosya adı aynı aktarımı tekrar kullanılabilir yapar. Aynı adlı uzak dosya varsa boyutunu, durumunu ve SHA-256 özetini doğrula. Gerekirse dosyayı indirerek özeti hesapla. Bir uyuşmazlığın üzerine yazma.
3. Yalnızca doğrulanmış uzaktaki dosyalar için Git'te arşiv üstverisini kaydet. Oturum bitiminde nihai checkpoint ve raporu da aktar. Aktarım başarısızsa yerel kuyruğu koru ve artan bekleme ile yeniden dene.
4. Devam ederken en yeni geçerli checkpoint'i seç. Sonraki doğrulanmış parçaları tara, tamamlanmış işleri bir daha başlatma ve kesinti sonrasında yeni deneme kimliği kullan. Eksik veya bozuk parça varsa raporla. Yarım dosyayı veri seti manifestine dahil etme.

İlk aktarım ayarları `flush_every_seconds = 300` ve `target_shard_bytes = 33554432` olacak. Tam kayıt sınırında parça kapatılır. Ayarların hangisine önce ulaşılırsa tamamlanmış kayıtlar aktarım kuyruğuna alınır. GitHub, Release başına 1000 ek ve ek başına 2 GiB'ın altında dosya sınırı bildirir. Bir Release dolmaya yaklaştığında aynı oturum için bir sonraki arşiv etiketi açılır. Büyük ikili dosyalar Git nesnesi olarak eklenmez. [GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases), [GitHub depo sınırları](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits)

Yalnızca doğrulanan uzak kopya kalıcı yedektir. Kaggle tamamen kesilirse doğrulanmamış yerel çalışmanın kaybı mümkündür. Arşiv boyutu ve aktarım hızı ilk kullanımdan itibaren ölçülür. Uygun kapasite aşılırsa alternatif depolama için kullanıcı onayı alınır.

Çok maçlı self-play serisi `self-play/<seri>/config.json` altında kaynak sürümünü, modeli ve üretim ayarlarını sabitler. Her maçın `games/<ordinal>/checkpoints/` dizinindeki dosyalar aynı oyunun ilerleme kayıtlarıdır. Checkpoint ekinin adı numarayı, üst parçanın SHA-256 özetini ve kendi SHA-256 özetini taşır. Tamamlanan maçın `games/<ordinal>/game.json` manifesti doğrulanmış son eki gösterir. Eğitim seçiminde bu nihai manifest kullanılır. Eski pilot dizinleri kendi yollarında kalır.

Onarılan bir maçta üst düzey `engine_commit` serinin ilk motor sürümünü gösterir. `segments` içindeki isteğe bağlı `engine_commit`, ilgili parçayı oynayan motor sürümünü belirtir. Alanı taşımayan eski parçalar serinin ilk motor sürümüyle oynanmıştır.

## Aşama 5 pilot dosyaları

`dataset.json`, arşiv commit'ini, seçilen tamamlanmış oyun kimliklerini, parça özetlerini ve eğitim dışa aktarımının SHA-256 özetini taşır. `training-games.tsv` bir türetilmiş dosyadır. İlk satırı `bilge-training-games-v1` olur. Sonraki her satırda başlangıç FEN'i, sonuç, bitiş nedeni, ölü konum bütçesi, ek mat arama bütçesi, varsa bildirilen hamle ve boşlukla ayrılmış koordinat hamleleri sekmeyle ayrılır. Bildirilen hamle alanı boşsa `-` kullanılır.

`training.json` veri manifestine ve aday ağırlıklarına, `model.json` eğitim ve değerlendirme raporlarına SHA-256 ile bağlanır. `evaluation.json`, iki renkli eşleşmeleri ve yasal açılış geçmişlerini `evaluation_internal` bölümünde saklar. Eksik eşleşmelerin skoru `null` olur.

## Değişiklik ve uyumluluk

İsteğe bağlı alanlar eklenebilir. Aynı sürümde mevcut alanın anlamı, ölçeği veya türü değişmez. Okuyucu tanımadığı isteğe bağlı alanları tolere eder. Zorunlu alan veya anlam değişikliği yeni şema sürümü ve sürüme özel okuyucu gerektirir. Ham dosyalar yerinde dönüştürülmez. Yeni biçim gerekirse eski dosyadan türetilir ve kaynak özetleri kaydedilir. Gelecekteki bir sürüm okunamıyorsa açık hata verilir.

## P0 ekleri

- Oyun kaydında isteğe bağlı `dead_check`: `full` (yoksa varsayılan) veya `material`. Eğitim dosyasında `material` maçlar için ölü konum bütçesi alanı `material` yazılır.
- Toplu self-play: `self-play/<seri>/config.json` ve `self-play/<seri>/shards/NNNNNN.json` parça manifestleri; maç parçaları serinin Release ekleridir.
- `evaluation.json` sürüm 2 yalnız maç özetlerini taşır. Hamleli kayıtlar Kaggle çıktısındaki `evaluation-games.jsonl.gz` dosyasındadır.
