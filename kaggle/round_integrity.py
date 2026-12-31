"""Integrity checks for archived Bilge rounds. All paths are relative to a private state."""
import gzip
import hashlib
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from archive import INITIAL_FEN, require
from p8_train import sha, steps
from pilot_dataset import Dataset, export_games


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def file_hash(path):
    if path.suffix == ".json":
        return fingerprint(json.loads(path.read_bytes()))
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def evidence(state, d, cfg, info, size):
    """Bind each input by path and content, independent of checkout line endings."""
    files = [state / name for name in ("initial.json", "initial-positions.gz", "replay.gz")]
    files += [d / name for name in ("plan.json", "training.json", "positions.gz")]
    if cfg["recipe"] >= 2:
        workers = sorted((d / "workers").glob("*.json"))
        roles = {p.stem for p in workers}
        require("all" in roles or {"kaggle", "colab"} <= roles, "missing worker identity")
        for worker in workers:
            identity = json.loads(worker.read_bytes())
            require(identity["engine"] == cfg["engine"] and
                    re.fullmatch("[a-f0-9]{64}", identity["binary_sha256"]), "wrong worker identity")
        files.extend(workers)
        marker = d / "takeover.json"
        if marker.exists():
            claim = json.loads(marker.read_bytes())
            require("all" in roles and claim["id"] == cfg["id"] and claim["role"] in roles
                    and claim["role"] in ("kaggle", "colab"), "invalid takeover")
            files.append(marker)
    for group, count, width in (("games", cfg["games"]//size, 5), ("pairs", cfg["pairs"], 4)):
        expected = [d / group / f"{i:0{width}d}.gz" for i in range(count)]
        require(set((d / group).glob("*.gz")) == set(expected), f"incomplete or extra {group} in {d}")
        files.extend(expected)
    for key in (cfg["parent"], info["candidate"]):
        require(re.fullmatch("[a-f0-9]{64}", key), "invalid checkpoint ID")
        path = state / "models" / (key + ".bwdl")
        require(sha(path) == key, "invalid checkpoint content")
        files.append(path)
    return fingerprint({path.relative_to(state).as_posix(): file_hash(path) for path in files})


def check_training(state, d, cfg, info):
    if cfg["recipe"] >= 3:
        selection = info["selection"]
        require(selection["seed"] == cfg["seed"]+25000 and
                selection["scanned"] >= selection["eligible"] >= info["replay"] and
                len(set(selection["game_ids"])) == len(selection["game_ids"]) == info["replay"]
                and all(sum(selection[k].values()) == info["replay"]
                        for k in ("generations", "results", "lengths")), "invalid replay report")
    metrics = info["metrics"]
    parent, candidate = cfg["parent"], info["candidate"]
    require(parent == info["parent"] and candidate != parent and candidate == metrics["model_sha256"],
            "invalid model lineage")
    require(metrics["keys_sha256"] == sha(d / "positions.gz"), "invalid training positions")
    before = steps(state / "models" / (parent + ".bwdl"))
    after = steps(state / "models" / (candidate + ".bwdl"))
    require(metrics["recipe"] == "game_balanced_color_flip" and math.isfinite(metrics["epoch_loss"])
            and metrics["games"] == info["unique"] + info["replay"]
            and info["replay"] == cfg["games"] // 10 and cfg["games"]*.9 <= info["unique"] <= cfg["games"]
            and after == metrics["training_steps"] == before + 2*metrics["examples"]
            and metrics["updates_per_epoch"] == 2*metrics["examples"]
            and metrics["examples"] == sum(metrics[k+"_examples"] for k in ("win", "draw", "loss")),
            "inconsistent training metrics")
    openings = info["openings"]
    require(len(openings) == cfg["pairs"] == len({o["position_key"] for o in openings})
            == len({o["seed"] for o in openings}) and all(len(o["moves"]) == 8 for o in openings),
            "missing or repeated opening")


def held_out(state, cfg, info):
    keys = {o["position_key"] for o in info["openings"]}
    paths = [state / "initial-positions.gz"]
    paths.extend(state / "rounds" / f"{j:06d}" / "positions.gz" for j in range(1, cfg["round"]+1))
    for path in paths:
        with gzip.open(path, "rt") as stream:
            require(keys.isdisjoint(line.strip() for line in stream), f"training overlap in {path}")


def check_match(game, cfg, info, opening):
    run = str(uuid5(NAMESPACE_URL, cfg["id"]+info["candidate"]))
    require(game["run_id"] == run and game["engine_commit"] == cfg["engine"]
            and game["initial_fen"] == INITIAL_FEN and game["seed"] == opening["seed"]
            and game["dead_check"] == "material" and game["attempt"] == 0
            and [m["uci"] for m in game["moves"][:8]] == opening["moves"]
            and all(not m["exploration"]["explored"] and m["exploration"]["epsilon"] == 0
                    and m["search"]["depth"] == 5 for m in game["moves"][8:]),
            "wrong match identity, opening or search settings")


def replay_export(cli, path, games, plies, openings=()):
    """The C++ training reader verifies every move, draw claim and terminal result."""
    output = subprocess.run([cli, "model", "validate", path, "8" if openings else "0"],
                            capture_output=True, text=True, check=False)
    require(output.returncode == 0, "illegal archive game: " + output.stderr.strip())
    expected = [o["position_key"]+"\t"+o["fen"] for o in openings]
    expected.extend([f"games={games}", f"examples={plies}"])
    require(output.stdout.splitlines() == expected, "wrong opening or replay counts")


def replay_matches(cli, matches):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "evaluation.tsv"
        path.write_bytes(export_games(Dataset(matches, [], {})))
        replay_export(cli, path, len(matches), sum(g["ply_count"] for g in matches),
                      [g["opening"] for g in matches])
