"""Produce independent self-play games with immutable, recoverable checkpoints."""

from collections import Counter
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from gzip import BadGzipFile
import hashlib
import json
import re
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, uuid5
import zlib

from archive import GameShard, decode_shard, encode_shard, json_bytes, read_shard_records, require, shard_metadata, timestamp
from github_storage import GitHubError
from private_archive_probe import attach_asset, release_for
from run_phase1 import write_line
from self_play_pilot import OPENING, play_segment, prepare_model, verify_model, verify_replay, verify_timing


@dataclass(frozen=True)
class BatchProfile:
    games: int = 3
    base_seed: int = 43
    segment_plies: int = 16
    segment_seconds: int = 45
    dead_budget: int = 250_000
    witness_retry_budget: int = 65_536

    def validate(self):
        require(self.games > 0 and 0 <= self.base_seed <= 2**64 - self.games,
                "maç sayısı ve tohumlar geçerli bir 64 bit aralık oluşturmalı")
        require(self.segment_plies > 0 and self.segment_seconds > 0, "parça sınırları pozitif olmalı")
        require(self.dead_budget > 0 and self.witness_retry_budget >= 0, "kural bütçeleri geçersiz")


@dataclass(frozen=True)
class Job:
    tag: str
    run_id: str
    ordinal: int
    commit: str
    profile: BatchProfile
    repair_commit: str | None = None

    @property
    def seed(self):
        return self.profile.base_seed + self.ordinal - 1

    @property
    def path(self):
        return f"self-play/{self.tag}/games/{self.ordinal:06d}"

    @property
    def release_tag(self):
        return f"{self.tag}-g{self.ordinal:06d}"

    def checkpoint_path(self, number):
        return f"{self.path}/checkpoints/{number:06d}.json"


def read_manifest(client, branch, path):
    raw = client.read_file(path, branch)
    if raw is None:
        return None
    data = json.loads(raw)
    require(isinstance(data, dict), "uzak manifest bir JSON nesnesi olmalı")
    return data


def write_manifest(client, branch, path, data, message):
    try:
        client.write_file_once(path, branch, json_bytes(data), message)
    except ValueError:
        # A concurrent writer may have published the immutable slot first.
        if client.read_file(path, branch) is None:
            raise
    stored = read_manifest(client, branch, path)
    require(isinstance(stored, dict), "uzak manifest geri yüklenemedi")
    return stored


def load_model(report, client, branch, tag, run_id, settings, cli, root, *, existing_only=False):
    path = f"self-play/{tag}/config.json"
    config = read_manifest(client, branch, path)
    model_file = root / f"{tag}.bwdl"
    identity = {"type": "self_play_batch", "schema_version": 1, "run_id": run_id, "settings": settings}
    if config is None:
        require(not existing_only, "onarım için mevcut bir self-play serisi gerekli")
        release = release_for(client, tag, branch, name=tag, body="Bilge self-play serisinin başlangıç modeli.")
        model = prepare_model(report, client, release, cli, model_file)
        config = write_manifest(client, branch, path, {**identity, "model": model}, "Record Bilge self-play batch")
    model = config.get("model")
    require(isinstance(model, dict) and config == {**identity, "model": model},
            "self-play serisinin kayıtlı ayarları farklı")
    model_file.write_bytes(verify_model(client, model))
    return model_file, model


def verify_record(cli, record, model, job, number):
    expected_players = {color: {"model_id": model["model_id"], "search": {"algorithm": "alphabeta", "depth": 3}}
                        for color in ("white", "black")}
    require(record["run_id"] == job.run_id and record["ordinal"] == job.ordinal and record["attempt"] == 0
            and record["checkpoint_number"] == number and record["engine_commit"] == job.commit
            and record["partition"] == OPENING.partition and record["initial_fen"] == OPENING.initial_fen
            and record["seed"] == str(job.seed) and record["players"] == expected_players
            and record["dead_budget"] == job.profile.dead_budget
            and record["witness_retry_budget"] == job.profile.witness_retry_budget,
            "devam kaydı başka bir maça veya üretim ayarlarına ait")
    parent = record["parent_sha256"]
    require(isinstance(parent, str) and re.fullmatch(r"start|[0-9a-f]{64}", parent),
            "devam kaydının üst parça özeti geçersiz")
    for move in record["moves"]:
        verify_timing(move.get("timing"))
    verify_timing(record.get("final_turn_timing"))
    through = 0
    for segment in record["segments"]:
        require(type(segment["through_ply"]) is int and segment["from_ply"] == through
                and through <= segment["through_ply"] <= record["ply_count"]
                and segment["through_ply"] - through <= job.profile.segment_plies
                and re.fullmatch(r"[0-9a-f]{40}", segment.get("engine_commit", job.commit))
                and timestamp(segment["started_at"]) <= timestamp(segment["ended_at"]),
                "devam kaydının hamle veya zaman aralıkları uyuşmuyor")
        through = segment["through_ply"]
    require(record["segments"] and through == record["ply_count"]
            and record["segments"][-1]["termination"] == record["termination"],
            "devam kaydının son parçası eksik veya farklı")
    verify_replay(cli, record)


def read_checkpoint(client, cli, manifest, job, number, model):
    require(manifest["type"] == "self_play_checkpoint" and manifest["number"] == number
            and manifest["model"] == model, "devam kaydı manifesti uyuşmuyor")
    shard = manifest["shard"]
    records = decode_shard(client.download_asset(shard["asset_id"]), shard)
    require(len(records) == 1, "devam kaydı bir maç içermeli")
    record = records[0]
    verify_record(cli, record, model, job, number)
    return record


def checkpoint_numbers(client, branch, job):
    query = urlencode({"ref": branch})
    entries = client.json(f"/contents/{job.path}/checkpoints?{query}", missing_ok=True)
    require(entries is None or isinstance(entries, list) and len(entries) < 1000,
            "devam kaydı dizininin tamamı listelenemedi")
    return sorted(int(entry["name"][:-5]) for entry in entries or ()
                  if re.fullmatch(r"[0-9]{6}\.json", entry["name"]))


def restore_latest(report, client, branch, cli, job, model):
    numbers = checkpoint_numbers(client, branch, job)
    next_number = numbers[-1] + 1 if numbers else 1
    for number in reversed(numbers):
        try:
            manifest = read_manifest(client, branch, job.checkpoint_path(number))
            require(manifest is not None, "devam kaydı eksik")
            return read_checkpoint(client, cli, manifest, job, number, model), manifest, next_number
        except GitHubError as error:
            if error.status not in (404, 410):
                raise
        except (ValueError, TypeError, KeyError, BadGzipFile, EOFError, zlib.error):
            pass
        write_line(report, f"Maç {job.ordinal} devam kaydı {number} geçersiz. Önceki kayıt aranıyor.\n")
    require(not numbers, f"Maç {job.ordinal} için geçerli bir devam kaydı bulunamadı")
    return None, None, next_number


def check_extension(record, previous, parent):
    require(record["parent_sha256"] == parent, "devam kaydı başka bir üst parçaya ait")
    moves = previous["moves"] if previous else []
    segments = previous["segments"] if previous else []
    require(record["moves"][:len(moves)] == moves and record["segments"][:-1] == segments,
            "devam kaydının geçmişi üst parçayla uyuşmuyor")


def extend_game(cli, model_file, model, job, number, previous, parent):
    history = previous["moves"] if previous else []
    started = datetime.now(timezone.utc).isoformat()
    pilot = replace(OPENING, ply_limit=job.profile.segment_plies, time_limit=job.profile.segment_seconds)
    segment = play_segment(cli, model_file, pilot, history, seed=job.seed,
                           dead_budget=job.profile.dead_budget, witness_retry_budget=job.profile.witness_retry_budget)
    ended = datetime.now(timezone.utc).isoformat()
    moves = [*history, *segment["moves"]]
    return {
        **segment, "type": "game", "schema_version": 1, "run_id": job.run_id,
        "game_id": f"{job.run_id}:{job.ordinal}:0", "ordinal": job.ordinal, "attempt": 0,
        "partition": OPENING.partition, "engine_commit": job.commit, "initial_fen": OPENING.initial_fen,
        "seed": str(job.seed), "started_at": previous["started_at"] if previous else started, "ended_at": ended,
        "moves": moves, "ply_count": len(moves), "checkpoint_number": number, "parent_sha256": parent,
        "dead_budget": job.profile.dead_budget, "witness_retry_budget": job.profile.witness_retry_budget,
        "players": {color: {"model_id": model["model_id"], "search": {"algorithm": "alphabeta", "depth": 3}}
                    for color in ("white", "black")},
        "segments": [*(previous["segments"] if previous else []),
                     {"from_ply": len(history), "through_ply": len(moves), "started_at": started,
                      "ended_at": ended, "time_limit_seconds": job.profile.segment_seconds,
                      "termination": segment["termination"], "engine_commit": job.repair_commit or job.commit}],
    }


def checkpoint_prefix(number, parent):
    return f"checkpoint-{number:06d}-{parent}-"


def recover_pending(report, client, cli, release, job, number, model, previous, parent):
    prefix = checkpoint_prefix(number, parent)
    candidates = sorted((asset for asset in client.release_assets(release["id"])
                         if asset["state"] == "uploaded" and asset["name"].startswith(prefix)),
                        key=lambda asset: asset["id"])
    for asset in candidates:
        try:
            data = client.download_asset(asset["id"])
            digest = hashlib.sha256(data).hexdigest()
            require(asset["name"] == f"{prefix}{digest}.jsonl.gz" and len(data) == asset["size"],
                    "manifesti eksik devam eki bozuk")
            records = read_shard_records(data)
            require(len(records) == 1, "manifesti eksik ek bir maç içermeli")
            shard = GameShard(data, shard_metadata(records, data))
            verify_record(cli, records[0], model, job, number)
            check_extension(records[0], previous, parent)
        except GitHubError as error:
            if error.status not in (404, 410):
                raise
            continue
        except (ValueError, KeyError, TypeError, BadGzipFile, EOFError, zlib.error):
            continue
        write_line(report, f"Maç {job.ordinal} devam eki {number} manifest öncesi kesintiden geri alındı.\n")
        return shard, asset["id"]
    return None


def publish_checkpoint(client, branch, cli, job, number, model, previous, parent, shard, asset_id):
    manifest = {"type": "self_play_checkpoint", "number": number, "model": model,
                "shard": {**shard.metadata, "asset_id": asset_id,
                          "verified_at": datetime.now(timezone.utc).isoformat()}}
    stored = write_manifest(client, branch, job.checkpoint_path(number), manifest, "Record Bilge self-play checkpoint")
    if stored == manifest:
        return read_shard_records(shard.data)[0], stored
    record = read_checkpoint(client, cli, stored, job, number, model)
    check_extension(record, previous, parent)
    return record, stored


def run_game(report, client, branch, cli, model_file, model, job, segment_limit):
    final_path = f"{job.path}/game.json"
    final = read_manifest(client, branch, final_path)
    if final is not None:
        number = final["checkpoint_number"]
        record = read_checkpoint(client, cli, {"type": "self_play_checkpoint", "number": number,
                                                "model": final["model"], "shard": final}, job, number, model)
        require(record["status"] == "complete", "nihai manifest tamamlanmış bir maçı göstermeli")
        return game_metrics(job, record, number, 0, 0, 0, "complete")

    record, manifest, number = restore_latest(report, client, branch, cli, job, model)
    if job.repair_commit is not None:
        require(record is not None, "onarım için mevcut bir maç checkpoint'i gerekli")
    start = record["ply_count"] if record else 0
    used = recovered = 0
    timeout_retries = 0
    release = None
    stop = "segment_limit"
    while segment_limit is None or used < segment_limit:
        if record:
            if record["status"] == "complete":
                break
            last_engine = record["segments"][-1].get("engine_commit", job.commit)
            if record["termination"] == "rule_undetermined" and (
                    job.repair_commit is None or last_engine == job.repair_commit):
                break
            require(last_engine == job.commit or job.repair_commit is not None,
                    "bu maçın devamı için onarım motoru gerekli")
        if release is None:
            release = release_for(client, job.release_tag, branch, name=job.release_tag,
                                  body="Bilge self-play maçının devam kayıtları.")
        parent = manifest["shard"]["sha256"] if manifest else "start"
        pending = recover_pending(report, client, cli, release, job, number, model, record, parent)
        if pending:
            shard, asset_id = pending
            recovered += 1
        else:
            seconds = job.profile.segment_seconds * 2**timeout_retries
            segment_job = replace(job, profile=replace(job.profile, segment_seconds=seconds))
            start_ply = record["ply_count"] if record else 0
            write_line(report, f"Maç {job.ordinal}, tohum {job.seed}, başlangıç yarım hamlesi {start_ply}, süre {seconds} sn.\n")
            candidate = extend_game(cli, model_file, model, segment_job, number, record, parent)
            shard = encode_shard([candidate])
            verify_record(cli, candidate, model, job, number)
            name = f"{checkpoint_prefix(number, parent)}{shard.metadata['sha256']}.jsonl.gz"
            asset_id = attach_asset(client, release, name, shard.data)
        previous_plies = record["ply_count"] if record else 0
        record, manifest = publish_checkpoint(client, branch, cli, job, number, model, record, parent, shard, asset_id)
        used += 1
        write_line(report, f"Maç {job.ordinal}, checkpoint {number}, toplam {record['ply_count']} yarım hamle, "
                   f"durma nedeni {record['termination']}.\n")
        number += 1
        if record["ply_count"] > previous_plies:
            timeout_retries = 0
            continue
        if segment_limit is None and record["termination"] == "time_limit" and timeout_retries < 2:
            timeout_retries += 1
            continue
        stop = "no_progress"
        break

    if record["status"] == "complete":
        stop = "complete"
        final = {**manifest["shard"], "model": model, "checkpoint_number": manifest["number"]}
        client.write_file_once(final_path, branch, json_bytes(final), "Record completed Bilge game")
    elif record["termination"] == "rule_undetermined":
        stop = "rule_undetermined"
        if unresolved_fen := record.get("unresolved_fen"):
            write_line(report, f"Maç {job.ordinal}, kuralı kesinleştirilemeyen konum {json.dumps(unresolved_fen)}.\n")
    return game_metrics(job, record, manifest["number"], record["ply_count"] - start, used, recovered, stop)


def game_metrics(job, record, checkpoint, added, segments, recovered, stop):
    active_seconds = sum((timestamp(segment["ended_at"]) - timestamp(segment["started_at"])).total_seconds()
                         for segment in record["segments"])
    return {"game": job.ordinal, "seed": str(job.seed), "status": record["status"], "stop": stop,
            "termination": record["termination"], "result": record["result"], "plies": record["ply_count"],
            "added_plies": added, "checkpoint": checkpoint, "segments_this_run": segments,
            "recovered_uploads": recovered, "play_seconds": round(active_seconds, 2)}


def run_batch(report, client, branch, cli, commit, root, profile, segment_limit, *, repair=None):
    profile.validate()
    require(segment_limit is None or segment_limit > 0, "koşu başına parça sayısı pozitif olmalı")
    settings = {**asdict(profile), "engine_commit": commit, "initial_fen": OPENING.initial_fen,
                "exploration_percent": 10, "search_depth": 3}
    # The deadline can pause generation. It does not affect the choice of a completed move.
    del settings["segment_seconds"]
    fingerprint = hashlib.sha256(json_bytes(settings)).hexdigest()[:12]
    tag = f"bilge-self-play-v2-{commit[:12]}-{fingerprint}"
    run_id = str(uuid5(NAMESPACE_URL, f"https://github.com/{client.repository}/{tag}"))
    rows = []
    ordinals = range(1, profile.games + 1)
    repair_commit = None
    if repair is not None:
        ordinal, repair_commit = repair
        require(ordinal in ordinals and re.fullmatch(r"[0-9a-f]{40}", repair_commit) and repair_commit != commit,
                "onarım maç numarası veya motor sürümü geçersiz")
        ordinals = (ordinal,)
    model_file, model = load_model(report, client, branch, tag, run_id, settings, cli, root,
                                   existing_only=repair is not None)
    for ordinal in ordinals:
        job = Job(tag, run_id, ordinal, commit, profile, repair_commit)
        row = run_game(report, client, branch, cli, model_file, model, job, segment_limit)
        rows.append(row)
        write_line(report, "Bilge self-play game " + json_bytes(row).decode("utf-8"))

    completed = sum(row["status"] == "complete" for row in rows)
    summary = {"tag": tag, "run_id": run_id, "engine_commit": commit,
               "model_sha256": model["sha256"], "games": len(rows),
               "completed": completed, "completion_rate": completed / len(rows),
               "stop_counts": dict(Counter(row["stop"] for row in rows)),
               "total_play_seconds": round(sum(row["play_seconds"] for row in rows), 2)}
    if repair_commit is not None:
        summary.update(repair_game=ordinal, repair_engine_commit=repair_commit)
    write_line(report, "Bilge self-play batch " + json_bytes(summary).decode("utf-8"))
