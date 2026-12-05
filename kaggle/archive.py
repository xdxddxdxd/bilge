"""Validate version-one game records and recover a content-addressed archive."""

from dataclasses import dataclass
from datetime import datetime, timedelta
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import UUID


PARTITIONS = {"self_play", "evaluation_internal", "evaluation_external"}
INITIAL_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
DRAW_TERMINATIONS = {
    "stalemate", "dead_position", "fivefold_repetition", "seventy_five_moves",
    "claimed_threefold", "claimed_fifty_moves",
}
UCI = re.compile(r"[a-h][1-8][a-h][1-8][qrbn]?")
SHA256 = re.compile(r"[0-9a-f]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def timestamp(value):
    require(isinstance(value, str), "game timestamps must be UTC ISO 8601 strings")
    iso_value = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(iso_value)
    require(parsed.utcoffset() == timedelta(0), "game timestamps must use UTC")
    return parsed


def validate_game(record):
    require(isinstance(record, dict) and record.get("type") == "game", "expected a game record")
    require(type(record.get("schema_version")) is int and record["schema_version"] == 1,
            "unsupported game schema version")
    run_id = record.get("run_id")
    require(isinstance(run_id, str) and str(UUID(run_id)) == run_id, "invalid run UUID")
    ordinal, attempt = record.get("ordinal"), record.get("attempt")
    require(type(ordinal) is int and ordinal >= 0 and type(attempt) is int and attempt >= 0,
            "invalid game ordinal or attempt")
    require(record.get("game_id") == f"{run_id}:{ordinal}:{attempt}", "game ID does not match its fields")
    require(isinstance(record.get("partition"), str) and record["partition"] in PARTITIONS,
            "invalid game partition")
    commit = record.get("engine_commit")
    require(isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit), "invalid engine commit")
    require(timestamp(record.get("ended_at")) >= timestamp(record.get("started_at")),
            "game ends before it starts")
    require(isinstance(record.get("initial_fen"), str) and bool(record["initial_fen"].strip()),
            "missing initial FEN")
    seed = record.get("seed")
    require(isinstance(seed, str) and re.fullmatch(r"[0-9]{1,20}", seed) and int(seed) < 2**64,
            "invalid game seed")

    require(record.get("dead_check", "full") in ("full", "material"), "invalid dead-position check mode")

    players = record.get("players")
    require(isinstance(players, dict), "expected player settings")
    for color in ("white", "black"):
        player = players.get(color)
        require(isinstance(player, dict) and isinstance(player.get("model_id"), str) and bool(player["model_id"]),
                f"missing {color} model ID")
        search = player.get("search")
        require(isinstance(search, dict) and isinstance(search.get("algorithm"), str) and bool(search["algorithm"])
                and type(search.get("depth")) is int and search["depth"] > 0, f"invalid {color} search settings")

    moves = record.get("moves")
    require(isinstance(moves, list) and all(isinstance(move, dict) and isinstance(move.get("uci"), str)
            and UCI.fullmatch(move["uci"]) for move in moves), "expected coordinate moves")
    require(type(record.get("ply_count")) is int and record["ply_count"] == len(moves), "incorrect ply count")
    require("result" in record, "missing game result")
    status, result, termination = record.get("status"), record["result"], record.get("termination")
    require(isinstance(termination, str) and bool(termination), "missing game termination")
    if status == "complete":
        if termination == "checkmate":
            require(result in ("1-0", "0-1"), "a checkmate must have a winner")
        else:
            require(termination in DRAW_TERMINATIONS and result == "1/2-1/2", "invalid completed draw result")
    else:
        require(status in ("interrupted", "aborted") and result is None,
                "unfinished games must have a null result")
        require(termination not in DRAW_TERMINATIONS and termination != "checkmate",
                "unfinished games require an operational termination reason")


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode(
        "utf-8",
    )


@dataclass(frozen=True)
class GameShard:
    data: bytes
    metadata: dict

    @property
    def name(self):
        return f"games-{self.metadata['sha256']}.jsonl.gz"


def shard_metadata(records, data):
    require(bool(records), "a game shard must contain a record")
    for record in records:
        validate_game(record)
    run, partition = records[0]["run_id"], records[0]["partition"]
    require(all(record["run_id"] == run and record["partition"] == partition for record in records),
            "a shard must belong to one run and partition")
    return {
        "type": "game_shard", "schema_version": 1, "partition": partition, "run_id": run,
        "record_count": len(records), "byte_count": len(data), "compression": "gzip",
        "sha256": hashlib.sha256(data).hexdigest(),
        "first_ordinal": min(record["ordinal"] for record in records),
        "last_ordinal": max(record["ordinal"] for record in records),
    }


def encode_shard(records):
    records = list(records)
    data = gzip.compress(b"".join(json_bytes(record) for record in records), mtime=0)
    return GameShard(data, shard_metadata(records, data))


def decode_shard(data, metadata):
    require(metadata.get("sha256") == hashlib.sha256(data).hexdigest(), "shard SHA-256 mismatch")
    require(metadata.get("byte_count") == len(data), "shard size mismatch")
    records = read_shard_records(data)
    for key, expected in shard_metadata(records, data).items():
        require(key in metadata and type(metadata[key]) is type(expected) and metadata[key] == expected,
                f"shard metadata mismatch: {key}")
    return records


def read_shard_records(data):
    content = gzip.decompress(data)
    require(content.endswith(b"\n"), "shard contains a partial record")
    return [json.loads(line.decode("utf-8")) for line in content[:-1].split(b"\n")]


def publish_bytes(path, content):
    """Publish once. An identical retry succeeds without replacing the file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            try:
                os.link(temporary, path)
            except FileExistsError:
                require(path.read_bytes() == content, f"existing archive file differs: {path.name}")
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def attach_shard(directory, shard):
    path = directory / "assets" / shard.name
    publish_bytes(path, shard.data)
    decode_shard(path.read_bytes(), shard.metadata)


def publish_shard(directory, shard):
    attach_shard(directory, shard)
    publish_bytes(directory / "manifests" / f"{shard.name}.json", json_bytes(shard.metadata))


def restore_games(directory, run_id):
    games = {}
    completed = {}
    for path in sorted((directory / "manifests").glob("games-*.jsonl.gz.json")):
        metadata = json.loads(path.read_text(encoding="utf-8"))
        require(isinstance(metadata, dict), "expected a shard manifest")
        if metadata.get("run_id") != run_id:
            continue
        digest = metadata.get("sha256")
        require(isinstance(digest, str) and SHA256.fullmatch(digest), "invalid shard digest")
        asset_name = f"games-{digest}.jsonl.gz"
        require(path.name == f"{asset_name}.json", "shard filename does not match its digest")
        data = (directory / "assets" / asset_name).read_bytes()
        for record in decode_shard(data, metadata):
            game_id, ordinal = record["game_id"], record["ordinal"]
            require(games.setdefault(game_id, record) == record, "conflicting game ID")
            if record["status"] == "complete":
                require(completed.setdefault(ordinal, game_id) == game_id, "two completed attempts for one game")
    return list(games.values())


def next_attempt(records, ordinal):
    attempts = [record for record in records if record["ordinal"] == ordinal]
    if any(record["status"] == "complete" for record in attempts):
        return None
    return 1 + max((record["attempt"] for record in attempts), default=-1)
