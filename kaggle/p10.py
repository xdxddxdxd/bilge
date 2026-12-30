"""Bilge P10. One trainer (Kaggle), disjoint deterministic workers, immutable rounds."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import NAMESPACE_URL, uuid5

from archive import publish_bytes, require, validate_game
from p8_train import generate_game, sha, steps, train
from p8_evaluate import match_game
from pilot_dataset import Dataset, export_games, game_trajectory
from pilot_evaluation import EvaluationOptions, candidate_score, choose_openings

A = "ae8ca5ab42f33f8bd9fda0dee7a542df7216be8a36aad1850188a180f06165f2"
ENGINE = "1fbee179accf0ab5816faa6953b130f3c01dc1a7"
ROOT = dict(model=A, steps=2226750, source="thisdoukan/bilge-p8-d4/1")
SIZE = 10


def save(path, value):
    publish_bytes(path, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode())


def read(path):
    return json.loads(path.read_bytes())


def model(state, digest):
    return state / "models" / (digest + ".bwdl")


def setup(state, source):
    require(sha(source) == A and steps(source) == ROOT["steps"], "invalid P8 A")
    publish_bytes(model(state, A), source.read_bytes())
    save(state / "initial.json", ROOT)


def active(state, n):
    require(read(state / "initial.json") == ROOT and n >= 1, "invalid initial state")
    digest = A
    for j in range(1, n):
        d = folder(state, j)
        decision = read(d / "decision.json")
        cfg = read(d / "plan.json")
        passed = promote(cfg, decision["score"])
        require(cfg["parent"] == decision["parent"] == digest and
                decision["promoted"] == passed and decision["pilot"] == cfg["pilot"] and
                decision["wins"]+decision["draws"]+decision["losses"] == 2*cfg["pairs"] and
                decision["score"] == (decision["wins"]+.5*decision["draws"])/(2*cfg["pairs"]),
                "invalid champion history")
        digest = decision["candidate"] if passed else digest
        require(decision["champion"] == digest, "broken champion chain")
    path = model(state, digest)
    require(sha(path) == digest, "corrupt champion")
    return path


def folder(state, n):
    return state / "rounds" / f"{n:06d}"


def owner(i):
    return "colab" if i % 3 == 2 else "kaggle"


def pack(rows):
    return gzip.compress(b"".join((json.dumps(r, separators=(",", ":")) + "\n").encode()
                                  for r in rows), compresslevel=4, mtime=0)


def records(path):
    with gzip.open(path, "rt") as stream:
        for line in stream:
            record = json.loads(line)
            validate_game(record)
            yield record


def plan(state, n, pilot):
    parent = active(state, n)
    config = dict(engine=ENGINE, parent=parent.stem, round=n, pilot=pilot,
                  games=60 if pilot else 10000, pairs=8 if pilot else 200,
                  seed=1000000000 + 100000*n, recipe=1)
    config["id"] = str(uuid5(NAMESPACE_URL, json.dumps(config, sort_keys=True)))
    save(folder(state, n) / "plan.json", config)
    return config


def shard(d, i):
    return d / "games" / f"{i:05d}.gz"


def generate(cli, state, cfg, role, pool, sync):
    d = folder(state, cfg["round"])
    parent = model(state, cfg["parent"])
    player = {"model_id": "wdl-v1-sha256-" + parent.stem,
              "search": {"algorithm": "alphabeta", "depth": 4}}

    def play(ordinal):
        return generate_game(cli, parent, 4, ENGINE, cfg["id"], player, cfg["seed"], ordinal)

    for i in range(cfg["games"] // SIZE):
        if role not in ("all", owner(i)) or shard(d, i).exists():
            continue
        rows = list(pool.map(play, range(i*SIZE+1, (i+1)*SIZE+1)))
        publish_bytes(shard(d, i), pack(rows))
        print(role, "shard", i, len(rows), flush=True)
        sync()


def fresh(state, cfg):
    d = folder(state, cfg["round"])
    for i in range(cfg["games"] // SIZE):
        games = list(records(shard(d, i)))
        require(len(games) == SIZE, "partial shard")
        for ordinal, g in enumerate(games, i*SIZE+1):
            require(g["run_id"] == cfg["id"] and g["ordinal"] == ordinal and
                    g["seed"] == str(cfg["seed"] + ordinal-1) and g["partition"] == "self_play"
                    and g["engine_commit"] == ENGINE and g["status"] == "complete"
                    and all(g["players"][side]["model_id"] == "wdl-v1-sha256-" + cfg["parent"]
                            and g["players"][side]["search"]["depth"] == 4 for side in ("white", "black")),
                    "wrong shard")
            yield g


def replay(state, n):
    for previous in range(n-1, 0, -1):
        cfg = read(folder(state, previous) / "plan.json")
        if not cfg["pilot"]:
            yield from fresh(state, cfg)
    for game in records(state / "replay.gz"):
        require(game["partition"] == "self_play" and game["selected"], "bad replay")
        yield game


def dataset(state, cfg, out):
    seen = set()
    plies = count = 0
    with (out / "games.tsv").open("wb") as tsv:
        for source in (fresh(state, cfg), replay(state, cfg["round"])):
            before = count
            for game in source:
                key = game_trajectory(game)
                if key in seen:
                    continue
                seen.add(key)
                row = export_games(Dataset([game], [], {}))
                tsv.write(row if not count else row.split(b"\n", 1)[1])
                plies += game["ply_count"]
                count += 1
                if before and count-before == cfg["games"] // 10:
                    break
            if not before:
                require(count >= cfg["games"] * .9, "too many duplicates")
                new = count
    require(count-new == cfg["games"] // 10, "insufficient replay")
    return new, count, plies


def fit(cli, state, cfg):
    n = cfg["round"]
    d = folder(state, n)
    parent = active(state, n)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        unique, count, plies = dataset(state, cfg, out)
        metrics = train(cli, parent, out, count, plies)
        candidate = metrics["model_sha256"]
        require(candidate != parent.stem, "unchanged model")
        publish_bytes(model(state, candidate), (out / "candidate.bwdl").read_bytes())
        positions = gzip.compress(gzip.decompress((out / "positions.gz").read_bytes()), mtime=0)
        publish_bytes(d / "positions.gz", positions)
        metrics["keys_sha256"] = sha(d / "positions.gz")
        options = EvaluationOptions(pairs=2*cfg["pairs"], opening_seed=cfg["seed"]+50000, opening_plies=8)
        openings = choose_openings(cli, parent, options, set(), set())
        keys = {o["position_key"] for o in openings}
        for path in [state / "initial-positions.gz"] + [folder(state, j) / "positions.gz" for j in range(1,n+1)]:
            with gzip.open(path, "rt") as stream:
                for line in stream:
                    keys.discard(line.strip())
        openings = [o for o in openings if o["position_key"] in keys][:cfg["pairs"]]
        require(len(openings) == cfg["pairs"], "too few unseen positions")
        save(d / "training.json", dict(candidate=candidate, parent=parent.stem, unique=unique,
             replay=count-unique, data_sha256=sha(out / "games.tsv"), metrics=metrics, openings=openings))
        print("trained", candidate, unique, count, flush=True)


def pair_path(d, i):
    return d / "pairs" / f"{i:04d}.gz"


def evaluate(cli, state, cfg, role, pool, sync):
    d = folder(state, cfg["round"])
    info = read(d / "training.json")
    models = {1: model(state, info["candidate"]), 0: active(state, cfg["round"])}
    require(sha(models[1]) == info["candidate"] and models[0].stem == info["parent"], "wrong models")
    reports = {i: {"training": {"model_sha256": path.stem}} for i, path in models.items()}
    run = str(uuid5(NAMESPACE_URL, cfg["id"]+info["candidate"]))

    def play(job):
        return match_game(cli, models, reports, info["openings"], ENGINE, (1, 0), run, job)

    pending = [i for i in range(cfg["pairs"]) if role in ("all", owner(i)) and not pair_path(d,i).exists()]
    tasks = [(i, arm) for i in pending for arm in (1, 0)]
    results = pool.map(play, tasks)
    for i in pending:
        publish_bytes(pair_path(d, i), pack([next(results), next(results)]))
        print("pair", i, flush=True)
        sync()


def promote(cfg, score):
    return not cfg["pilot"] and cfg["pairs"] >= 200 and score-math.sqrt(math.log(40)/(2*cfg["pairs"])) > .5


def decide(state, cfg):
    d = folder(state, cfg["round"])
    info = read(d / "training.json")
    scores = []
    require(len(info["openings"]) == cfg["pairs"] and info["parent"] == cfg["parent"], "wrong round")
    for i, opening in enumerate(info["openings"]):
        games = list(records(pair_path(d, i)))
        require(len(games) == 2, "incomplete pair")
        for arm, game in zip((1, 0), games):
            require(game["white_arm"] == arm and game["opening"] == opening and
                    game["status"] == "complete" and game["partition"] == "evaluation_internal"
                    and game["ordinal"] == 2*i+2-arm, "invalid pairing")
            for side, is_candidate in (("white", arm), ("black", 1-arm)):
                player = game["players"][side]
                digest = info["candidate" if is_candidate else "parent"]
                require(player["model_id"] == "wdl-v1-sha256-"+digest and
                        player["search"]["depth"] == 5, "wrong opponent")
            scores.append(candidate_score(game["result"], "white" if arm else "black"))
    score = sum(scores) / len(scores)
    passed = promote(cfg, score)
    result = dict(score=score, wins=scores.count(1), draws=scores.count(.5), losses=scores.count(0),
                  promoted=passed, pilot=cfg["pilot"], parent=cfg["parent"], candidate=info["candidate"],
                  champion=info["candidate"] if passed else cfg["parent"])
    save(d / "decision.json", result)
    print(result, flush=True)


def exchange(state):
    """Use a dedicated private p10 checkout. Only append files, never force push."""
    def git(*args, check=True):
        return subprocess.run(["git", "-C", state, "-c", "user.name=Bilge",
                               "-c", "user.email=bilge@localhost", *args], check=check,
                              stdout=subprocess.PIPE, text=True, encoding="utf-8")

    require(git("branch", "--show-current").stdout.strip() == "p10" and
            Path(git("rev-parse", "--show-toplevel").stdout.strip()).resolve() == state.resolve(),
            "use a dedicated p10 checkout")
    git("add", "--", *[x for x in ("rounds", "models") if (state / x).is_dir()])
    if git("diff", "--cached", "--quiet", check=False).returncode:
        git("commit", "-m", "P10 checkpoint")
    for delay in (1, 2, 4, 8, 16):
        git("pull", "--rebase", "origin", "p10")
        if not git("push", "origin", "HEAD:p10", check=False).returncode:
            return
        time.sleep(delay)
    raise RuntimeError("push failed, local checkpoints preserved")


def cycle(cli, state, n, pilot, role, jobs, online, timeout):
    if online:
        exchange(state)
    cfg = plan(state, n, pilot)
    d = folder(state, n)
    deadline = time.monotonic()+timeout
    last = 0

    def sync(force=False):
        nonlocal last
        if online and (force or time.monotonic()-last > 90):
            exchange(state)
            last = time.monotonic()

    def wait(ready):
        sync(True)
        while not ready():
            require(online and time.monotonic() < deadline, "waiting for peer, resume same round")
            time.sleep(45)
            sync(True)

    if (d / "decision.json").exists():
        active(state, n+1)
        return
    with ThreadPoolExecutor(jobs) as pool:
        generate(cli, state, cfg, role, pool, sync)
        sync(True)
        if role != "colab":
            wait(lambda: all(shard(d,i).exists() for i in range(cfg["games"]//SIZE)))
            if not (d / "training.json").exists():
                fit(cli, state, cfg)
        wait(lambda: (d / "training.json").exists())
        evaluate(cli, state, cfg, role, pool, sync)
        sync(True)
        if role != "colab":
            wait(lambda: all(pair_path(d,i).exists() for i in range(cfg["pairs"])))
            decide(state, cfg)
        wait(lambda: (d / "decision.json").exists())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("state", type=Path)
    parser.add_argument("--role", choices=("kaggle", "colab", "all"), default="all")
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--sync", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--timeout", type=int, default=36000)
    parser.add_argument("--play", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    require(args.start > 0 and args.rounds > 0 and args.jobs > 0, "invalid counts")
    if args.play is not None:
        if args.sync:
            exchange(args.state)
        require(args.play and args.play[0] in ("search", "self-play") and "--model" not in args.play,
                "use search or self-play without --model")
        n = 1
        while (folder(args.state, n) / "decision.json").exists():
            n += 1
        subprocess.run([args.cli, *args.play, "--model", active(args.state, n)], check=True)
        return
    for n in range(args.start, args.start+args.rounds):
        cycle(args.cli, args.state, n, not args.full, args.role, args.jobs, args.sync, args.timeout)


if __name__ == "__main__":
    main()
