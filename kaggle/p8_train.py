"""Generate and train one fixed-recipe P8 arm from the frozen P0 candidate."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4

from archive import INITIAL_FEN, require, validate_game
from pilot_dataset import Dataset, export_games, game_trajectory

PARENT = "fa022b9cc6b86dba9a64f6ab6ce0a0d2bb125bd91690350580f0ade3944e2455"
ARMS = {4: (5000, 8000000), 5: (1000, 9000000)}
SHUFFLE = 800001
RATE = 0.01


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def steps(model):
    with model.open("rb") as f:
        require(f.read(9) in (b"BILGEWDL\x01", b"BILGEWDL\x02"), "wrong checkpoint format")
        f.read(8)
        return int.from_bytes(f.read(8), "little")


def train(cli, parent, out, count, plies):
    target = out / "candidate.bwdl"
    cmd = [cli, "model", "train", parent, out / "games.tsv", target, "1", str(RATE), str(SHUFFLE), "--balanced"]
    metrics = {}
    with (out / "training.log").open("wb") as log:
        subprocess.run(cmd, stdout=log, check=True)
    positions = 0
    with gzip.open(out / "positions.gz", "wt") as keys, (out / "training.log").open() as log:
        for line in log:
            key, value = line.strip().split("=", 1)
            if key == "position_key":
                keys.write(value + "\n")
                positions += 1
            else:
                metrics[key] = value if key == "recipe" else float(value) if key == "epoch_loss" else int(value)
    require(metrics["recipe"] == "game_balanced_color_flip" and metrics["games"] == count
            and metrics["examples"] == plies and metrics["updates_per_epoch"] == plies * 2
            and metrics["training_steps"] == steps(target) == steps(parent) + 2 * plies
            and positions > 0 and math.isfinite(metrics["epoch_loss"]), "unexpected training metrics")
    (out / "training.log").unlink()
    return dict(metrics, unique_positions=positions, model_sha256=sha(target), keys_sha256=sha(out / "positions.gz"))


def generate_game(cli, parent, depth, commit, run_id, player, base, ordinal):
    seed = base + ordinal - 1
    started = datetime.now(timezone.utc).isoformat()
    raw = json.loads(subprocess.check_output([cli, "self-play", "--model", parent, "--depth", str(depth),
                "--seed", str(seed), "--max-plies", "20000", "--seconds", "0",
                "--exploration-percent", "10", "--dead-check", "material"]))
    require(raw["status"] == "complete" and all(m["exploration"]["explored"] or
            m["search"]["depth"] == depth for m in raw["moves"]), f"incomplete or invalid game {seed}")
    record = dict(raw, type="game", schema_version=1, partition="self_play", run_id=run_id,
                  ordinal=ordinal, attempt=0, game_id=f"{run_id}:{ordinal}:0", engine_commit=commit,
                  started_at=started, ended_at=datetime.now(timezone.utc).isoformat(), initial_fen=INITIAL_FEN,
                  seed=str(seed), dead_check="material", witness_retry_budget=0, exploration_percent=10,
                  players={"white": player, "black": player}, ply_count=len(raw["moves"]))
    validate_game(record)
    return record


def run(cli, parent, out, depth, jobs, commit, limit=None):
    require(sha(parent) == PARENT, "unexpected parent")
    count, base = ARMS[depth]
    if limit is not None:
        require(0 < limit <= count, "invalid smoke test size")
        count = limit
    out.mkdir(parents=True, exist_ok=False)
    run_id = str(uuid4())
    player = {"model_id": "wdl-v1-sha256-" + PARENT, "search": {"algorithm": "alphabeta", "depth": depth}}

    def play(ordinal):
        return generate_game(cli, parent, depth, commit, run_id, player, base, ordinal)

    started = time.perf_counter()
    accepted, attempts, plies = 0, 0, 0
    seen, results = set(), Counter()
    with ThreadPoolExecutor(max_workers=jobs) as pool, gzip.open(out / "games.jsonl.gz", "wt", compresslevel=2) as raw, \
            (out / "games.tsv").open("wb") as tsv:
        while accepted < count:
            require(attempts < count * 3, "too many repeated trajectories")
            for game in pool.map(play, range(attempts + 1, attempts + count - accepted + 1)):
                attempts += 1
                trajectory = game_trajectory(game)
                game["selected"] = trajectory not in seen
                raw.write(json.dumps(game, separators=(",", ":")) + "\n")
                if not game["selected"]:
                    continue
                seen.add(trajectory)
                row = export_games(Dataset([game], [], {}))
                tsv.write(row if not accepted else row.split(b"\n", 1)[1])
                accepted += 1
                results[game["result"]] += 1
                plies += game["ply_count"]
                if accepted % 50 == 0:
                    print(depth, accepted, count, round(time.perf_counter() - started), flush=True)
    generated = time.perf_counter()
    report = dict(run_id=run_id, engine_commit=commit, parent_sha256=PARENT, parent_steps=steps(parent),
                  depth=depth, games=count, first_seed=base, attempts=attempts, duplicates=attempts-accepted,
                  results=results, plies=plies, jobs=jobs, generation_seconds=generated-started,
                  rate=RATE, epochs=1, shuffle_seed=SHUFFLE, exploration_percent=10,
                  data_sha256=sha(out / "games.tsv"), raw_sha256=sha(out / "games.jsonl.gz"))
    (out / "dataset.json").write_text(json.dumps(report, indent=2))
    before_train = time.perf_counter()
    report["training"] = train(cli, parent, out, count, plies)
    report["training_seconds"] = time.perf_counter() - before_train
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("parent", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("depth", type=int, choices=ARMS)
    parser.add_argument("commit")
    parser.add_argument("--jobs", type=int, default=len(os.sched_getaffinity(0)))
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    run(args.cli.resolve(), args.parent, args.out, args.depth, args.jobs, args.commit, args.limit)
