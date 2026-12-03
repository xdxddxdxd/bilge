"""Continue one standard-start game using immutable, verified checkpoints."""

from datetime import datetime, timezone
import json
import re
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, uuid5

from archive import decode_shard, encode_shard, json_bytes, require, timestamp, validate_game
from private_archive_probe import attach_remote, release_for
from run_phase1 import write_line
from self_play_pilot import (
    OPENING, PILOT_SEED, WITNESS_RETRY_BUDGET, play_segment, prepare_model, report_timing,
    restore_pilot, verify_model, verify_replay, verify_timing,
)


SESSION_TAG = "bilge-self-play-session-v1"
SESSION_PATH = f"self-play/{SESSION_TAG}"


def run_id_for(client, tag):
    return str(uuid5(NAMESPACE_URL, f"https://github.com/{client.repository}/{tag}"))


def checkpoint_path(number):
    return f"{SESSION_PATH}/checkpoints/{number:06d}.json"


def latest_number(client, branch):
    entries = client.json(f"/contents/{SESSION_PATH}/checkpoints?{urlencode({'ref': branch})}", missing_ok=True)
    numbers = sorted(int(entry["name"][:-5]) for entry in entries or ()
                     if re.fullmatch(r"[0-9]{6}\.json", entry["name"]))
    require(all(number == index for index, number in enumerate(numbers, 1)),
            "self-play devam kayıtlarının sırası bozuk")
    return len(numbers)


def verify_record(cli, record, model, run_id):
    validate_game(record)
    require(record["run_id"] == run_id and record["ordinal"] == 1 and record["attempt"] == 0
            and record["partition"] == OPENING.partition and record["initial_fen"] == OPENING.initial_fen
            and record["seed"] == str(PILOT_SEED) and record["witness_retry_budget"] == WITNESS_RETRY_BUDGET
            and all(player["model_id"] == model["model_id"] for player in record["players"].values()),
            "devam kaydı başka bir maça veya modele ait")
    for move in record["moves"]:
        verify_timing(move.get("timing"))
    verify_timing(record.get("final_turn_timing"))
    through = 0
    for segment in record["segments"]:
        require(segment["from_ply"] == through and through <= segment["through_ply"] <= record["ply_count"]
                and timestamp(segment["started_at"]) <= timestamp(segment["ended_at"]),
                "devam kaydının hamle veya zaman aralıkları uyuşmuyor")
        through = segment["through_ply"]
    require(record["segments"] and through == record["ply_count"], "devam kaydının son parçası eksik")
    verify_replay(cli, record)


def restore_checkpoint(client, branch, cli, number, run_id):
    raw = client.read_file(checkpoint_path(number), branch)
    require(raw is not None, "devam kaydı geri yüklenemedi")
    manifest = json.loads(raw)
    require(manifest["type"] == "self_play_checkpoint" and manifest["number"] == number,
            "devam kaydı kimliği uyuşmuyor")
    shard = manifest["shard"]
    records = decode_shard(client.download_asset(shard["asset_id"]), shard)
    require(len(records) == 1, "devam kaydı bir maç içermeli")
    verify_record(cli, records[0], manifest["model"], run_id)
    return records[0], manifest


def segment_metadata(record, first_ply, started_at, ended_at):
    return {"engine_commit": record["engine_commit"], "from_ply": first_ply, "through_ply": record["ply_count"],
            "started_at": started_at, "ended_at": ended_at, "termination": record["termination"]}


def extend_game(cli, model_file, model, commit, run_id, previous):
    history = previous["moves"] if previous else []
    started = datetime.now(timezone.utc).isoformat()
    segment = play_segment(cli, model_file, OPENING, history)
    ended = datetime.now(timezone.utc).isoformat()
    record = {
        **segment, "type": "game", "schema_version": 1, "run_id": run_id,
        "game_id": f"{run_id}:1:0", "ordinal": 1, "attempt": 0, "partition": OPENING.partition,
        "engine_commit": commit, "initial_fen": OPENING.initial_fen, "seed": str(PILOT_SEED),
        "started_at": previous["started_at"] if previous else started, "ended_at": ended,
        "moves": [*history, *segment["moves"]], "ply_count": len(history) + len(segment["moves"]),
        "witness_retry_budget": WITNESS_RETRY_BUDGET,
        "players": {color: {"model_id": model["model_id"], "search": {"algorithm": "alphabeta", "depth": 3}}
                    for color in ("white", "black")},
    }
    segments = previous.get("segments") if previous else []
    if segments is None:
        segments = [segment_metadata(previous, 0, previous["started_at"], previous["ended_at"])]
    record["segments"] = [*segments, segment_metadata(record, len(history), started, ended)]
    return record


def publish_checkpoint(client, branch, cli, release, number, record, model):
    shard = encode_shard([record])
    asset_id = attach_remote(client, release, shard)
    manifest = {"type": "self_play_checkpoint", "number": number, "model": model,
                "shard": {**shard.metadata, "asset_id": asset_id,
                          "verified_at": datetime.now(timezone.utc).isoformat()}}
    path = checkpoint_path(number)
    try:
        client.write_file_once(path, branch, json_bytes(manifest), "Record Bilge self-play checkpoint")
    except ValueError:
        if client.read_file(path, branch) is None:
            raise
    return restore_checkpoint(client, branch, cli, number, record["run_id"])


def stop_reason(record, commit):
    if record is None:
        return None
    if record["status"] == "complete":
        return "complete"
    if record["termination"] == "rule_undetermined" and record["engine_commit"] == commit:
        return "rule_undetermined"
    return None


def run_session(report, client, branch, cli, commit, root):
    run_id = run_id_for(client, SESSION_TAG)
    number = latest_number(client, branch)
    record, manifest = restore_checkpoint(client, branch, cli, number, run_id) if number else (None, None)
    stop = stop_reason(record, commit)
    reused = stop is not None
    elapsed = 0.0
    segments = 0
    if reused:
        verify_model(client, manifest["model"])
    else:
        release = release_for(client, SESSION_TAG, branch, name=SESSION_TAG,
                              body="Standart başlangıçtan devam eden Bilge self-play kaydı.")
        model_file = root / f"{SESSION_TAG}.bwdl"
        if manifest:
            model = manifest["model"]
            model_file.write_bytes(verify_model(client, model))
        else:
            path = f"self-play/{OPENING.tag}/game.json"
            record = restore_pilot(client, branch, cli, run_id_for(client, OPENING.tag), OPENING, path)
            model = prepare_model(report, client, release, cli, model_file)
            require(record is None or all(player["model_id"] == model["model_id"]
                                          for player in record["players"].values()),
                    "önceki açılış pilotu farklı bir model kullanıyor")

    start = record["ply_count"] if record else 0
    while stop is None:
        segment_start = record["ply_count"] if record else 0
        write_line(report, f"Bilge {segment_start}. yarım hamleden sonra en çok {OPENING.ply_limit} yeni yarım hamle "
                   f"ve {OPENING.time_limit} saniye oynayacak.\n")
        record = extend_game(cli, model_file, model, commit, run_id, record)
        verify_record(cli, record, model, run_id)
        number += 1
        record, manifest = publish_checkpoint(client, branch, cli, release, number, record, model)
        segment = record["segments"][-1]
        elapsed += (timestamp(segment["ended_at"]) - timestamp(segment["started_at"])).total_seconds()
        segments += 1
        write_line(report, f"Devam kaydı {number} doğrulandı. Maç {record['ply_count']} yarım hamlede.\n")
        report_timing(report, record, start=segment_start)
        stop = stop_reason(record, commit)
        if stop is None and record["ply_count"] == segment_start:
            stop = "no_progress"
            write_line(report, "Bu parçada yeni hamle oynanamadı. Son doğrulanmış maç kaydı saklandı.\n")

    if record["status"] == "complete":
        final = {**manifest["shard"], "model": manifest["model"]}
        client.write_file_once(f"{SESSION_PATH}/game.json", branch, json_bytes(final), "Record completed Bilge game")

    played = record["ply_count"] - start
    reuse = "yes" if reused else "no"
    write_line(report, f"Bilge self-play pilot: status={record['status']} plies={record['ply_count']} reused={reuse} "
               f"seconds={elapsed:.2f} termination={record['termination']}\n")
    write_line(report, f"Bilge self-play resume: from_ply={start} added_plies={played} checkpoint={number}\n")
    result = record["result"] or "none"
    write_line(report, f"Bilge self-play session: segments={segments} stop={stop} result={result}\n")
