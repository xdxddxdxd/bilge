"""Play and recover bounded, privately archived self-play pilots."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import subprocess
from uuid import NAMESPACE_URL, uuid5

from archive import (
    GameShard, INITIAL_FEN, decode_shard, encode_shard, json_bytes, read_shard_records,
    require, shard_metadata, timestamp, validate_game,
)
from private_archive_probe import attach_asset, attach_remote, release_for
from run_phase1 import run_logged, write_line


PILOT_SEED = 43
WITNESS_RETRY_BUDGET = 32_768
TIMING_FIELDS = ("elapsed_ns", "search_ns", "rules_ns", "model_ns")
RULE_TIMING_FIELDS = ("legality_ns", "repetition_ns", "dead_position_ns", "rule_cache_hits")


@dataclass(frozen=True)
class Pilot:
    tag: str
    report_name: str
    partition: str
    initial_fen: str
    ply_limit: int
    time_limit: int
    profile_timing: bool = False


ENDGAME = Pilot("bilge-self-play-endgame-v1", "endgame", "evaluation_internal",
                "7k/8/5K2/6Q1/8/8/8/8 b - - 0 1", 12, 20)
OPENING = Pilot("bilge-self-play-pilot-v8", "pilot", "self_play", INITIAL_FEN, 16, 300, profile_timing=True)


def verify_timing(timing):
    require(isinstance(timing, dict) and all(type(timing.get(field)) is int and timing[field] >= 0
                                             for field in TIMING_FIELDS + RULE_TIMING_FIELDS),
            "pilot süre ölçümü eksik veya geçersiz")
    elapsed, search, rules, model = (timing[field] for field in TIMING_FIELDS)
    require(model <= search <= elapsed and rules + model <= elapsed, "pilot süre ölçümleri birbiriyle uyuşmuyor")
    require(sum(timing[field] for field in RULE_TIMING_FIELDS[:-1]) <= rules,
            "kural denetimi süreleri toplam kural süresini aşıyor")


def verify_game(cli, record, run_id, pilot):
    validate_game(record)
    require(record["run_id"] == run_id and record["ordinal"] == 1 and record["attempt"] == 0
            and record["partition"] == pilot.partition, "kayıt beklenen self-play koşusuna ait değil")
    require(record["initial_fen"] == pilot.initial_fen and record["seed"] == str(PILOT_SEED)
            and record["ply_count"] <= pilot.ply_limit and record.get("ply_limit") == pilot.ply_limit
            and record.get("time_limit_seconds") == pilot.time_limit,
            "arşivdeki pilot ayarları beklenen koşuyla uyuşmuyor")
    require(record.get("witness_retry_budget") == WITNESS_RETRY_BUDGET,
            "arşivdeki pilotun ek mat arama bütçesi uyuşmuyor")
    if pilot.profile_timing:
        for move in record["moves"]:
            verify_timing(move.get("timing"))
        verify_timing(record.get("final_turn_timing"))
    verify_replay(cli, record)


def verify_replay(cli, record):
    command = [str(cli), "status", "--fen", record["initial_fen"], "--verify-history",
               "--witness-retry", str(record["witness_retry_budget"])]
    if record.get("dead_check") == "material":
        command.extend(["--dead-check", "material"])
    elif "dead_budget" in record:
        command.extend(["--dead-budget", str(record["dead_budget"])])
    if record["moves"]:
        command.extend(["--moves", *(move["uci"] for move in record["moves"])])
    claim = record.get("draw_claim")
    if claim and claim.get("intended"):
        command.extend(["--intended", claim["intended"]])
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=False)
    require(result.returncode in (0, 2), "arşivlenen maç motorla yeniden oynatılamadı")
    actual = dict(line.split("=", 1) for line in result.stdout.splitlines())
    require(actual.get("history") != "undetermined", "arşivlenen önceki konumlardan biri kesinleştirilemedi")
    if record["status"] != "complete":
        require(actual.get("status") in ("ongoing", "undetermined"), "sonuçsuz kayıtta oyun zaten bitmiş")
        return

    termination = record["termination"]
    require(result.returncode == 0, "tamamlanmış maçın sonucu kesinleştirilemedi")
    if termination in ("claimed_threefold", "claimed_fifty_moves"):
        kind = termination.removeprefix("claimed_")
        require(claim and claim.get("kind") == kind and actual.get("status") == "ongoing",
                "beraberlik talebi maç geçmişiyle uyuşmuyor")
        prefix = "intended_claim_" if claim.get("intended") else "claim_"
        require(actual.get(prefix + kind) == "yes", "arşivlenen beraberlik talebi yasal değil")
    else:
        require(actual.get("status") == termination, "arşivlenen maçın bitiş nedeni uyuşmuyor")
        if termination == "checkmate":
            winner = "white" if record["result"] == "1-0" else "black"
            require(actual.get("winner") == winner, "arşivlenen maçın kazananı uyuşmuyor")


def play_segment(cli, model_file, pilot, history=(), *, seed=PILOT_SEED,
                 dead_budget=250_000, witness_retry_budget=WITNESS_RETRY_BUDGET):
    command = [
        str(cli), "self-play", "--model", str(model_file), "--seed", str(seed), "--fen", pilot.initial_fen,
        "--max-plies", str(pilot.ply_limit), "--seconds", str(pilot.time_limit), "--exploration-percent", "10",
        "--dead-budget", str(dead_budget), "--witness-retry", str(witness_retry_budget),
    ]
    if pilot.profile_timing:
        command.append("--profile-timing")
    if history:
        command.extend(["--moves", *(move["uci"] for move in history)])
    return json.loads(subprocess.check_output(command, text=True, encoding="utf-8"))


def create_game(cli, model_file, model_id, commit, run_id, pilot):
    started = datetime.now(timezone.utc).isoformat()
    game = play_segment(cli, model_file, pilot)
    return {
        **game, "type": "game", "schema_version": 1,
        "run_id": run_id, "game_id": f"{run_id}:1:0", "ordinal": 1, "attempt": 0,
        "partition": pilot.partition, "engine_commit": commit,
        "ply_limit": pilot.ply_limit, "time_limit_seconds": pilot.time_limit,
        "witness_retry_budget": WITNESS_RETRY_BUDGET,
        "started_at": started, "ended_at": datetime.now(timezone.utc).isoformat(),
        "seed": str(PILOT_SEED), "initial_fen": pilot.initial_fen, "ply_count": len(game["moves"]),
        "players": {color: {"model_id": model_id, "search": {"algorithm": "alphabeta", "depth": 3}}
                    for color in ("white", "black")},
    }


def verify_model(client, model):
    data = client.download_asset(model["asset_id"])
    require(len(data) == model["byte_count"] and hashlib.sha256(data).hexdigest() == model["sha256"],
            "arşivdeki başlangıç modelinin özeti uyuşmuyor")
    return data


def prepare_model(report, client, release, cli, path):
    run_logged(report, [str(cli), "model", "init", "1", str(path)])
    weights = path.read_bytes()
    digest = hashlib.sha256(weights).hexdigest()
    return {"model_id": f"wdl-v1-seed-1-{digest}", "sha256": digest, "byte_count": len(weights), "seed": "1",
            "asset_id": attach_asset(client, release, f"model-{digest}.bwdl", weights,
                                     content_type="application/octet-stream")}


def restore_pilot(client, branch, cli, run_id, pilot, path):
    stored = client.read_file(path, branch)
    if stored is None:
        return None
    manifest = json.loads(stored)
    require(manifest["run_id"] == run_id, "kayıtlı pilot başka bir oturuma ait")
    records = decode_shard(client.download_asset(manifest["asset_id"]), manifest)
    require(len(records) == 1, "pilot bir maç kaydı içermeli")
    record = records[0]
    model = manifest["model"]
    verify_model(client, model)
    require(all(player["model_id"] == model["model_id"] for player in record["players"].values()),
            "arşivdeki maç ile başlangıç modeli uyuşmuyor")
    verify_game(cli, record, run_id, pilot)
    return record


def recover_attachment(client, release):
    assets = client.release_assets(release["id"])
    candidates = [asset for asset in assets if asset["name"].startswith("games-") and asset["state"] == "uploaded"]
    require(len(candidates) <= 1, "manifest öncesi birden fazla pilot eki bulundu")
    if not candidates:
        return None
    asset = candidates[0]
    data = client.download_asset(asset["id"])
    records = read_shard_records(data)
    shard = GameShard(data, shard_metadata(records, data))
    require(shard.name == asset["name"] and len(records) == 1 and len(data) == asset["size"],
            "manifest öncesi pilot ekinin özeti uyuşmuyor")
    return shard, records[0]


def report_timing(report, record, start=0):
    turns = [("yes", move["timing"]) for move in record["moves"][start:]]
    turns.append(("no", record["final_turn_timing"]))
    for index, (played, timing) in enumerate(turns, start=start + 1):
        values = " ".join(f"{field}={timing[field]}" for field in TIMING_FIELDS + RULE_TIMING_FIELDS)
        write_line(report, f"Bilge self-play pilot timing: turn={index} played={played} {values}\n")


def run_pilot(report, client, branch, cli, commit, root, pilot):
    run_id = str(uuid5(NAMESPACE_URL, f"https://github.com/{client.repository}/{pilot.tag}"))
    path = f"{pilot.partition.replace('_', '-')}/{pilot.tag}/game.json"
    record = restore_pilot(client, branch, cli, run_id, pilot, path)
    reused = record is not None
    if record is None:
        release = release_for(client, pilot.tag, branch, name=pilot.tag,
                              body="Tek kaynak kaydı ve sıfır eğitim adımlı başlangıç modeli.")
        model_file = root / f"{pilot.tag}.bwdl"
        model = prepare_model(report, client, release, cli, model_file)
        model_id = model["model_id"]

        recovered = recover_attachment(client, release)
        if recovered is None:
            write_line(report, f"{pilot.tag} en çok {pilot.ply_limit} yarım hamle ve {pilot.time_limit} saniye.\n")
            record = create_game(cli, model_file, model_id, commit, run_id, pilot)
            shard = encode_shard([record])
        else:
            shard, record = recovered
            reused = True
        verify_game(cli, record, run_id, pilot)
        require(all(player["model_id"] == model_id for player in record["players"].values()),
                "geri yüklenen pilot eki farklı bir başlangıç modeline ait")
        asset_id = attach_remote(client, release, shard)
        manifest = {**shard.metadata, "asset_id": asset_id, "model": model,
                    "verified_at": datetime.now(timezone.utc).isoformat()}
        try:
            client.write_file_once(path, branch, json_bytes(manifest), "Record verified Bilge self-play pilot")
        except ValueError:
            if client.read_file(path, branch) is None:
                raise
            reused = True
        record = restore_pilot(client, branch, cli, run_id, pilot, path)
        require(record is not None, "self-play manifesti geri yüklenemedi")

    reuse = "yes" if reused else "no"
    elapsed = (timestamp(record["ended_at"]) - timestamp(record["started_at"])).total_seconds()
    write_line(report, f"Bilge self-play {pilot.report_name}: status={record['status']} plies={record['ply_count']} "
               f"reused={reuse} seconds={elapsed:.2f} termination={record['termination']}\n")
    if pilot.profile_timing:
        report_timing(report, record)
    return record


def run_endgame(report, client, branch, cli, commit, root):
    endgame = run_pilot(report, client, branch, cli, commit, root, ENDGAME)
    require(endgame["status"] == "complete" and endgame["ply_count"] > 0,
            "oyunsonu denemesi doğrulanmış bir maç sonucu üretmedi")
