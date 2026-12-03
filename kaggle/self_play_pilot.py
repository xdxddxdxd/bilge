"""Play and recover one bounded, privately archived self-play pilot."""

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


PILOT_TAG = "bilge-self-play-pilot-v3"
PILOT_MANIFEST = f"self-play/{PILOT_TAG}/game.json"
PLY_LIMIT = 4
TIME_LIMIT = 60
PILOT_SEED = 43
WITNESS_RETRY_BUDGET = 32_768


def verify_game(cli, record, run_id):
    validate_game(record)
    require(record["run_id"] == run_id and record["ordinal"] == 1 and record["attempt"] == 0
            and record["partition"] == "self_play", "kayıt ilk self-play provasına ait değil")
    require(record["initial_fen"] == INITIAL_FEN and record["seed"] == str(PILOT_SEED)
            and record["ply_count"] <= PLY_LIMIT, "arşivdeki pilot ayarları beklenen koşuyla uyuşmuyor")
    require(record.get("witness_retry_budget") == WITNESS_RETRY_BUDGET,
            "arşivdeki pilotun ek mat arama bütçesi uyuşmuyor")
    command = [str(cli), "status", "--fen", record["initial_fen"],
               "--witness-retry", str(WITNESS_RETRY_BUDGET)]
    if record["moves"]:
        command.extend(["--moves", *(move["uci"] for move in record["moves"])])
    claim = record.get("draw_claim")
    if claim and claim.get("intended"):
        command.extend(["--intended", claim["intended"]])
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=False)
    require(result.returncode in (0, 2), "arşivlenen maç motorla yeniden oynatılamadı")
    actual = dict(line.split("=", 1) for line in result.stdout.splitlines())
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


def create_game(cli, model_file, model_id, commit, run_id):
    started = datetime.now(timezone.utc).isoformat()
    output = subprocess.check_output([
        str(cli), "self-play", "--model", str(model_file), "--seed", str(PILOT_SEED),
        "--max-plies", str(PLY_LIMIT), "--seconds", str(TIME_LIMIT), "--exploration-percent", "10",
        "--witness-retry", str(WITNESS_RETRY_BUDGET),
    ], text=True, encoding="utf-8")
    game = json.loads(output)
    return {
        **game, "type": "game", "schema_version": 1,
        "run_id": run_id, "game_id": f"{run_id}:1:0", "ordinal": 1, "attempt": 0,
        "partition": "self_play", "engine_commit": commit,
        "witness_retry_budget": WITNESS_RETRY_BUDGET,
        "started_at": started, "ended_at": datetime.now(timezone.utc).isoformat(),
        "seed": str(PILOT_SEED), "initial_fen": INITIAL_FEN, "ply_count": len(game["moves"]),
        "players": {color: {"model_id": model_id, "search": {"algorithm": "alphabeta", "depth": 3}}
                    for color in ("white", "black")},
    }


def verify_model(client, model):
    data = client.download_asset(model["asset_id"])
    require(len(data) == model["byte_count"] and hashlib.sha256(data).hexdigest() == model["sha256"],
            "arşivdeki başlangıç modelinin özeti uyuşmuyor")


def restore_pilot(client, branch, cli, run_id):
    stored = client.read_file(PILOT_MANIFEST, branch)
    if stored is None:
        return None
    manifest = json.loads(stored)
    require(manifest["run_id"] == run_id, "kayıtlı pilot başka bir oturuma ait")
    records = decode_shard(client.download_asset(manifest["asset_id"]), manifest)
    require(len(records) == 1, "ilk pilot bir maç kaydı içermeli")
    record = records[0]
    model = manifest["model"]
    verify_model(client, model)
    require(all(player["model_id"] == model["model_id"] for player in record["players"].values()),
            "arşivdeki maç ile başlangıç modeli uyuşmuyor")
    verify_game(cli, record, run_id)
    return record


def recover_attachment(client, release):
    assets = client.json(f"/releases/{release['id']}/assets?per_page=100")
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


def run_pilot(report, client, branch, cli, commit, root):
    run_id = str(uuid5(NAMESPACE_URL, f"https://github.com/{client.repository}/{PILOT_TAG}"))
    record = restore_pilot(client, branch, cli, run_id)
    reused = record is not None
    if record is None:
        release = release_for(client, PILOT_TAG, branch, name="Bilge kısa self-play pilotu v3",
                              body="Tek kaynak kaydı ve sıfır eğitim adımlı başlangıç modeli.")
        model_file = root / "pilot-model.bwdl"
        run_logged(report, [str(cli), "model", "init", "1", str(model_file)])
        weights = model_file.read_bytes()
        digest = hashlib.sha256(weights).hexdigest()
        model_id = f"wdl-v1-seed-1-{digest}"
        model = {"model_id": model_id, "sha256": digest, "byte_count": len(weights), "seed": "1",
                 "asset_id": attach_asset(client, release, f"model-{digest}.bwdl", weights,
                                          content_type="application/octet-stream")}

        recovered = recover_attachment(client, release)
        if recovered is None:
            write_line(report, f"Self-play pilotu en çok {PLY_LIMIT} yarım hamle ve {TIME_LIMIT} saniye.\n")
            record = create_game(cli, model_file, model_id, commit, run_id)
            shard = encode_shard([record])
        else:
            shard, record = recovered
            reused = True
        verify_game(cli, record, run_id)
        require(all(player["model_id"] == model_id for player in record["players"].values()),
                "geri yüklenen pilot eki farklı bir başlangıç modeline ait")
        asset_id = attach_remote(client, release, shard)
        manifest = {**shard.metadata, "asset_id": asset_id, "model": model,
                    "verified_at": datetime.now(timezone.utc).isoformat()}
        client.write_file_once(PILOT_MANIFEST, branch, json_bytes(manifest), "Record verified Bilge self-play pilot")
        record = restore_pilot(client, branch, cli, run_id)
        require(record is not None, "ilk self-play manifesti geri yüklenemedi")

    reuse = "yes" if reused else "no"
    elapsed = (timestamp(record["ended_at"]) - timestamp(record["started_at"])).total_seconds()
    write_line(report, f"Bilge self-play pilot: status={record['status']} plies={record['ply_count']} reused={reuse} seconds={elapsed:.2f}\n")
    write_line(report, f"Self-play pilot kaydı özel arşivden doğrulandı: {record['termination']}.\n")
