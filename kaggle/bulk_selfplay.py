"""Generate many self-play games in parallel and archive them as verified shards.

A shard manifest is written only after its release asset has been downloaded and
checked. Restarting with the same engine commit and settings skips archived shards.
"""

from collections import Counter, deque
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import subprocess
import time
from uuid import NAMESPACE_URL, uuid5

from archive import INITIAL_FEN, decode_shard, encode_shard, json_bytes, require, validate_game
from private_archive_probe import attach_remote, release_for
from pilot_dataset import BASELINE_SHA256, archive_model

# The first archived series identifies the uploaded frozen initial model.
MODEL_SERIES = "bilge-self-play-v2-d05c676b6b3a-d6eeeb77632b"
SEARCH_DEPTH = 3


@dataclass(frozen=True)
class BulkOptions:
    games: int = 1_000
    base_seed: int = 1_000_000
    shard_size: int = 50
    exploration_percent: int = 10
    max_plies: int = 20_000

    def validate(self):
        require(self.games > 0 and self.shard_size > 0 and self.max_plies > 0, "Game counts must be positive")
        require((self.games + self.shard_size - 1) // self.shard_size < 1000, "Use a larger shard size")
        require(0 <= self.exploration_percent <= 100, "Exploration must be a percentage")
        require(0 <= self.base_seed <= 2**64 - self.games, "Invalid seed range")


def series_name(commit, options):
    # The game count is left out so a series can be extended with more games.
    settings = {key: value for key, value in asdict(options).items() if key != "games"}
    digest = hashlib.sha256(json_bytes(settings)).hexdigest()[:12]
    return f"bilge-selfplay-fast-{commit[:12]}-{digest}"


def play_game(cli, model_file, model_id, commit, run_id, ordinal, options):
    seed = options.base_seed + ordinal - 1
    started_at = datetime.now(timezone.utc).isoformat()
    output = subprocess.check_output([
        str(cli), "self-play", "--model", str(model_file), "--seed", str(seed),
        "--max-plies", str(options.max_plies), "--seconds", "0",
        "--exploration-percent", str(options.exploration_percent), "--dead-check", "material",
    ], text=True, encoding="utf-8")
    result = json.loads(output)
    moves = [{"uci": move["uci"], "explored": move["exploration"]["explored"]} for move in result.pop("moves")]
    player = {"model_id": model_id, "search": {"algorithm": "alphabeta", "depth": SEARCH_DEPTH}}
    record = {**result, "type": "game", "schema_version": 1, "partition": "self_play",
              "run_id": run_id, "ordinal": ordinal, "attempt": 0, "game_id": f"{run_id}:{ordinal}:0",
              "engine_commit": commit, "started_at": started_at,
              "ended_at": datetime.now(timezone.utc).isoformat(), "initial_fen": INITIAL_FEN,
              "seed": str(seed), "dead_check": "material", "witness_retry_budget": 0,
              "exploration_percent": options.exploration_percent,
              "players": {"white": player, "black": player}, "moves": moves, "ply_count": len(moves)}
    validate_game(record)
    require(record["status"] == "complete", f"Self-play game {ordinal} did not finish: {record['termination']}")
    return record


def prepared_shards(client, branch, tag, options, jobs, play):
    """Keep at most two shards in flight. Only the caller accesses the archive."""
    pending = deque()
    pool = ThreadPoolExecutor(max_workers=jobs)
    try:
        for number, first in enumerate(range(1, options.games + 1, options.shard_size), 1):
            ordinals = list(range(first, min(first + options.shard_size, options.games + 1)))
            path = f"self-play/{tag}/shards/{number:06d}.json"
            stored = client.read_file(path, branch)
            futures = [pool.submit(play, ordinal) for ordinal in ordinals] if stored is None else []
            pending.append((number, path, ordinals, stored, futures))
            if len(pending) == 2:
                yield pending.popleft()
        if pending:
            yield pending.popleft()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def generate(cli, client, branch, commit, workspace, options, jobs):
    options.validate()
    tag = series_name(commit, options)
    run_id = str(uuid5(NAMESPACE_URL, tag))
    model, model_bytes = archive_model(client, branch, MODEL_SERIES)
    workspace.mkdir(parents=True, exist_ok=True)
    model_file = workspace / "baseline.bwdl"
    model_file.write_bytes(model_bytes)
    require(hashlib.sha256(model_bytes).hexdigest() == BASELINE_SHA256, "Unexpected initial model")

    config_path = f"self-play/{tag}/config.json"
    if client.read_file(config_path, branch) is None:
        settings = {key: value for key, value in asdict(options).items() if key != "games"}
        client.write_file_once(config_path, branch, json_bytes({
            "type": "self_play_batch", "schema_version": 1, "run_id": run_id, "model": model,
            "settings": {**settings, "base_seed": options.base_seed, "engine_commit": commit,
                         "dead_check": "material", "search_depth": SEARCH_DEPTH},
        }), f"Start {tag}")
    release = release_for(client, tag, branch, name=f"Bilge toplu self-play {tag}",
                          body="Bilge toplu self-play maç parçaları.")

    results, terminations = Counter(), Counter()
    games = plies = resumed = 0
    started = time.perf_counter()

    def play(ordinal):
        return play_game(cli, model_file, model["model_id"], commit, run_id, ordinal, options)

    with closing(prepared_shards(client, branch, tag, options, jobs, play)) as batches:
        for number, path, ordinals, stored, futures in batches:
            if stored is not None:
                manifest = json.loads(stored)
                records = decode_shard(client.download_asset(manifest["asset_id"]), manifest)
                require([record["ordinal"] for record in records] == ordinals,
                        f"Archived shard {number} holds different games; keep the same game count when resuming")
                resumed += len(records)
            else:
                records = [future.result() for future in futures]
                shard = encode_shard(records)
                asset_id = attach_remote(client, release, shard)
                client.write_file_once(path, branch, json_bytes({
                    **shard.metadata, "asset_id": asset_id,
                    "verified_at": datetime.now(timezone.utc).isoformat(),
                }), f"Record shard {number} of {tag}")
            for record in records:
                games += 1
                plies += record["ply_count"]
                results[record["result"]] += 1
                terminations[record["termination"]] += 1
            print(f"Self-play {games}/{options.games} games · {dict(results)} · "
                  f"{time.perf_counter() - started:.0f}s", flush=True)

    head = client.json(f"/git/ref/heads/{branch}")["object"]["sha"]
    return {"type": "bulk_self_play", "schema_version": 1, "series": tag, "archive_commit": head,
            "engine_commit": commit, "games": games, "resumed_games": resumed, "plies": plies,
            "results": dict(results), "terminations": dict(terminations), "jobs": jobs,
            "seconds": round(time.perf_counter() - started, 1), "settings": asdict(options)}
