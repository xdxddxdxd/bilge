"""Export verified, completed self-play from a pinned private GitHub archive."""

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import re
from urllib.parse import urlencode

from archive import decode_shard, require
from self_play_pilot import verify_model


TRAINING_HEADER = "bilge-training-games-v1"
BASELINE_SHA256 = "3ff5b0a50a8f1168ee6974dfe7ec3dec9e6b24f481b283178cbf824a3af3b369"


@dataclass(frozen=True)
class Dataset:
    games: list[dict]
    sources: list[dict]
    excluded: dict[str, int]


def read_manifest(client, commit, path):
    content = client.read_file(path, commit)
    if content is None:
        return None
    document = json.loads(content)
    require(isinstance(document, dict), f"Invalid archive manifest: {path}")
    return document


def check_archive(client, commit):
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "An exact archive commit SHA is required")
    require(client.json("").get("visibility") == "private", "Training archive must be private")
    require(client.json(f"/git/commits/{commit}").get("sha") == commit, "Archive commit could not be verified")


def series_path(series):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", series), "Invalid self-play series name")
    return f"self-play/{series}"


def game_manifest_paths(client, commit, series):
    base = series_path(series)
    query = urlencode({"ref": commit})
    shards = client.json(f"/contents/{base}/shards?{query}", missing_ok=True)
    if shards is not None:
        require(isinstance(shards, list) and len(shards) < 1000, f"Could not enumerate all shards in {series}")
        for entry in sorted(shards, key=lambda value: value["name"]):
            if entry["type"] == "file" and re.fullmatch(r"[0-9]{6}[.]json", entry["name"]):
                yield f"{base}/shards/{entry['name']}", None
        return
    entries = client.json(f"/contents/{base}/games?{query}", missing_ok=True)
    if entries is None:
        yield f"{base}/game.json", None
        return
    require(isinstance(entries, list) and len(entries) < 1000, f"Could not enumerate all games in {series}")
    for entry in sorted(entries, key=lambda value: value["name"]):
        slot = entry["name"]
        if entry["type"] == "dir" and re.fullmatch(r"[0-9]{6}", slot):
            yield f"{base}/games/{slot}/game.json", int(slot)


def archive_model(client, commit, series):
    base = series_path(series)
    manifest = read_manifest(client, commit, f"{base}/config.json")
    if manifest is None:
        manifest = read_manifest(client, commit, f"{base}/game.json")
    model = (manifest or {}).get("model")
    require(isinstance(model, dict) and model.get("sha256") == BASELINE_SHA256
            and model.get("seed") == "1" and isinstance(model.get("model_id"), str) and bool(model["model_id"])
            and type(model.get("asset_id")) is int and model["asset_id"] > 0
            and type(model.get("byte_count")) is int and model["byte_count"] > 0,
            "Archive manifest does not identify the frozen initial model")
    return model, verify_model(client, model)


def game_trajectory(record):
    claim = record.get("draw_claim") or {}
    require(isinstance(claim, dict) and (claim.get("intended") is None or isinstance(claim["intended"], str)),
            f"Invalid draw claim for game: {record['game_id']}")
    return (record["initial_fen"], tuple(move["uci"] for move in record["moves"]), record["result"],
            record["termination"], claim.get("intended"))


def load_dataset(client, commit, series_names):
    games, sources = [], []
    seen, complete_jobs, trajectories = {}, {}, set()
    excluded = Counter()
    for series in sorted(set(series_names)):
        found = False
        for path, ordinal in game_manifest_paths(client, commit, series):
            shard = read_manifest(client, commit, path)
            if shard is None:
                excluded["without_final_manifest"] += 1
                continue
            found = True
            asset_id = shard.get("asset_id")
            require(type(asset_id) is int and asset_id > 0, f"Invalid game asset ID: {path}")
            records = decode_shard(client.download_asset(asset_id), shard)
            if ordinal is not None:
                require(len(records) == 1 and records[0]["ordinal"] == ordinal,
                        f"Game ordinal does not match the final manifest: {path}")
            for record in records:
                if record["partition"] != "self_play" or record.get("synthetic", False):
                    excluded["not_training_self_play"] += 1
                    continue
                if record["status"] != "complete":
                    excluded["incomplete"] += 1
                    continue
                game_id = record["game_id"]
                if game_id in seen:
                    require(record == seen[game_id], f"Conflicting archived game ID: {game_id}")
                    excluded["duplicate_game_id"] += 1
                    continue
                seen[game_id] = record
                job = (record["run_id"], record["ordinal"])
                require(job not in complete_jobs, f"Multiple completed attempts for archive job: {game_id}")
                complete_jobs[job] = game_id
                if not record["moves"]:
                    excluded["zero_plies"] += 1
                    continue
                trajectory = game_trajectory(record)
                if trajectory in trajectories:
                    excluded["duplicate_trajectory"] += 1
                    continue
                trajectories.add(trajectory)
                games.append(record)
                sources.append({"game_id": game_id, "archive_path": path, "asset_id": asset_id,
                                "sha256": shard["sha256"], "engine_commit": record["engine_commit"],
                                "plies": record["ply_count"], "result": record["result"]})
        require(found, f"No game manifests found for self-play series: {series}")
    require(games, "No completed self-play games with training examples were found")
    return Dataset(games, sources, dict(excluded))


def export_games(dataset):
    rows = [TRAINING_HEADER]
    for game in dataset.games:
        dead = game.get("dead_budget", 250_000)
        witness = game.get("witness_retry_budget", 0)
        if game.get("dead_check") == "material":
            dead = "material"
        else:
            require(type(dead) is int and dead > 0, f"Invalid rule budgets for game: {game['game_id']}")
        require(type(witness) is int and witness >= 0, f"Invalid rule budgets for game: {game['game_id']}")
        claim = game.get("draw_claim") or {}
        if game["termination"].startswith("claimed_"):
            require(claim.get("kind") == game["termination"].removeprefix("claimed_"),
                    f"Invalid draw claim for game: {game['game_id']}")
        fields = [game["initial_fen"], game["result"], game["termination"], str(dead), str(witness),
                  claim.get("intended") or "-", " ".join(move["uci"] for move in game["moves"])]
        require(all(isinstance(field, str) and field and not any(c in field for c in "\t\r\n") for field in fields),
                f"Invalid training export field for game: {game['game_id']}")
        rows.append("\t".join(fields))
    return ("\n".join(rows) + "\n").encode("utf-8")


def dataset_manifest(client, commit, series_names, dataset, export):
    return {"type": "training_dataset", "schema_version": 1, "archive_repo": client.repository,
            "archive_commit": commit, "series": sorted(set(series_names)), "partition": "self_play",
            "selection": "completed_final_manifests_unique_game_and_trajectory",
            "example_policy": "pre_move_position_with_side_to_move_result",
            "games": dataset.sources, "excluded": dataset.excluded,
            "game_count": len(dataset.games), "example_count": sum(game["ply_count"] for game in dataset.games),
            "export": {"path": "training-games.tsv", "sha256": hashlib.sha256(export).hexdigest()}}
