"""Bilge P15. Balance replay across generations and verify each promotion."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import math
import re
from pathlib import Path
import subprocess
import tempfile
import time
import zlib
from uuid import NAMESPACE_URL, uuid5

from p12_sync import IdleTimer, Superseded, exchange, progress
from replay_pool import select_replay, trajectory_id
from round_integrity import (check_match, check_training, evidence, fingerprint, held_out,
                             replay_export, replay_matches)
from archive import INITIAL_FEN, publish_bytes, require, validate_game
from p8_train import generate_game, sha, steps, train
from p8_evaluate import match_game
from pilot_dataset import Dataset, export_games, game_trajectory
from pilot_evaluation import EvaluationOptions, candidate_score, choose_openings

A = "ae8ca5ab42f33f8bd9fda0dee7a542df7216be8a36aad1850188a180f06165f2"
LEGACY_ENGINE = "1fbee179accf0ab5816faa6953b130f3c01dc1a7"
ROOT = dict(model=A, steps=2226750, source="thisdoukan/bilge-p8-d4/1")
SIZE = 10

# Independent audit of the two unsealed rounds in bilge-archive@635d757.
LEGACY = {
    1: "57727894540f8af14d3302f56cb67384081aacad36a333d451044c01d3806f46",
    2: "95c69c2bea7aff7bb468c3b5107d9c73922075a61755e6a18bded7ce99c06ff9",
}


def save(path, value):
    publish_bytes(path, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode())


def read(path):
    return json.loads(path.read_bytes())


def model(state, digest):
    require(re.fullmatch("[a-f0-9]{64}", digest), "invalid model ID")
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
        info = read(d / "training.json")
        verify_plan(cfg, j, digest)
        proof = evidence(state, d, cfg, info, SIZE)
        check_training(state, d, cfg, info)
        if cfg["recipe"] == 1:
            require(LEGACY.get(j) == fingerprint([proof, decision]), "unverified legacy history")
        else:
            require(decision["evidence"] == proof, "round files changed")
            require(decision == score_round(state, cfg, info, proof), "decision differs from matches")
        require(decision["candidate"] == info["candidate"], "wrong candidate")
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


def configuration(n, pilot, parent, engine, recipe):
    config = dict(engine=engine, parent=parent, round=n, pilot=pilot,
                  games=60 if pilot else (20000 if recipe == 4 else 10000), pairs=8 if pilot else 200,
                  seed=1000000000 + 100000*n, recipe=recipe)
    config["id"] = str(uuid5(NAMESPACE_URL, json.dumps(config, sort_keys=True)))
    return config


def verify_plan(cfg, n, parent):
    require(type(cfg["pilot"]) is bool and cfg["recipe"] in (1, 2, 3, 4)
            and re.fullmatch("[a-f0-9]{40}", cfg["engine"])
            and (cfg["recipe"] >= 2 or cfg["engine"] == LEGACY_ENGINE)
            and cfg == configuration(n, cfg["pilot"], parent, cfg["engine"], cfg["recipe"]),
            "invalid plan")


def source_commit():
    root = Path(__file__).resolve().parents[1]
    return subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip()


def plan(state, n, pilot):
    parent = active(state, n)
    d = folder(state, n)
    if (d / "decision.json").exists():
        cfg = read(d / "plan.json")
        verify_plan(cfg, n, parent.stem)
        require(cfg["pilot"] == pilot, "wrong round type")
        return cfg
    cfg = configuration(n, pilot, parent.stem, source_commit(), 4)
    save(d / "plan.json", cfg)
    return cfg


def shard(d, i):
    return d / "games" / f"{i:05d}.gz"


def reusable(path, expected, frozen):
    if not path.exists():
        require(not frozen, f"missing frozen file: {path}")
        return False
    try:
        require(sum(1 for _ in records(path)) == expected, "partial file")
        return True
    except (gzip.BadGzipFile, EOFError, zlib.error, ValueError, TypeError, KeyError):
        if frozen:
            raise
        backup = path.parents[1] / "quarantine" / (path.name + "." + sha(path))
        publish_bytes(backup, path.read_bytes())
        path.unlink()
        print("quarantined", backup, flush=True)
        return False


def generate(cli, state, cfg, role, pool, sync):
    d = folder(state, cfg["round"])
    parent = model(state, cfg["parent"])
    player = {"model_id": "wdl-v1-sha256-" + parent.stem,
              "search": {"algorithm": "alphabeta", "depth": 4}}

    def play(ordinal):
        return generate_game(cli, parent, 4, cfg["engine"], cfg["id"], player, cfg["seed"], ordinal)

    for i in range(cfg["games"] // SIZE):
        if role not in ("all", owner(i)) or reusable(shard(d, i), SIZE, (d / "training.json").exists()):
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
                    and g["engine_commit"] == cfg["engine"] and g["status"] == "complete"
                    and g["initial_fen"] == INITIAL_FEN and g["dead_check"] == "material"
                    and g["attempt"] == 0 and g["exploration_percent"] == 10
                    and all(m["exploration"]["epsilon"] == .1 and
                            (m["exploration"]["explored"] or m["search"]["depth"] == 4) for m in g["moves"])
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


def legacy_dataset(state, cfg, out):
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


def dataset(state, cfg, out):
    if cfg["recipe"] < 3:
        return legacy_dataset(state, cfg, out)
    seen = set()
    plies = 0
    with (out / "games.tsv").open("wb") as tsv:
        for game in fresh(state, cfg):
            key = trajectory_id(game)
            if key in seen:
                continue
            row = export_games(Dataset([game], [], {}))
            tsv.write(row if not seen else row.split(b"\n", 1)[1])
            seen.add(key)
            plies += game["ply_count"]
        require(len(seen) >= cfg["games"] * .9, "too many duplicates")
        selected, report = select_replay(replay(state, cfg["round"]), seen,
                                         cfg["games"] // 10, cfg["seed"]+25000)
        for _, length, row in selected:
            tsv.write(row)
            plies += length
    save(out / "selection.json", report)
    return len(seen), len(seen)+len(selected), plies


def fit(cli, state, cfg):
    n = cfg["round"]
    require(active(state, n).stem == cfg["parent"], "parent changed")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        unique, count, plies = dataset(state, cfg, out)
        fit_prepared(cli, state, cfg, out, unique, count, plies, sha(out / "games.tsv"))


def fit_prepared(cli, state, cfg, out, unique, count, plies, dataset_hash):
    """Train a staged, locally audited dataset. Final approval still requires the full archive."""
    n = cfg["round"]
    d = folder(state, n)
    parent = model(state, cfg["parent"])
    verify_plan(cfg, n, cfg["parent"])
    require(sha(parent) == cfg["parent"] and sha(out / "games.tsv") == dataset_hash,
            "staged model or dataset mismatch")
    require(count-unique == cfg["games"]//10 and cfg["games"]*.9 <= unique <= cfg["games"],
            "unexpected game counts")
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
    info = dict(candidate=candidate, parent=parent.stem, unique=unique,
                replay=count-unique, data_sha256=sha(out / "games.tsv"), metrics=metrics, openings=openings)
    if cfg["recipe"] >= 3:
        info["selection"] = read(out / "selection.json")
    save(d / "training.json", info)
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
        return match_game(cli, models, reports, info["openings"], cfg["engine"], (1, 0), run, job)

    pending = [i for i in range(cfg["pairs"]) if role in ("all", owner(i))
               and not reusable(pair_path(d, i), 2, (d / "decision.json").exists())]
    # Bound work already in flight if the peer takes over during a disconnect.
    for start in range(0, len(pending), 4):
        batch = pending[start:start+4]
        results = pool.map(play, [(i, arm) for i in batch for arm in (1, 0)])
        for i in batch:
            publish_bytes(pair_path(d, i), pack([next(results), next(results)]))
            print("pair", i, flush=True)
            sync()


def promote(cfg, score):
    return not cfg["pilot"] and cfg["pairs"] >= 200 and score-math.sqrt(math.log(40)/(2*cfg["pairs"])) > .5


def score_round(state, cfg, info, proof, cli=None):
    d = folder(state, cfg["round"])
    scores, matches = [], []
    require(len(info["openings"]) == cfg["pairs"] and info["parent"] == cfg["parent"], "wrong round")
    for i, opening in enumerate(info["openings"]):
        games = list(records(pair_path(d, i)))
        require(len(games) == 2, "incomplete pair")
        for arm, game in zip((1, 0), games):
            require(game["white_arm"] == arm and game["opening"] == opening and
                    game["status"] == "complete" and game["partition"] == "evaluation_internal"
                    and game["ordinal"] == 2*i+2-arm, "invalid pairing")
            check_match(game, cfg, info, opening)
            matches.append(game)
            for side, is_candidate in (("white", arm), ("black", 1-arm)):
                player = game["players"][side]
                digest = info["candidate" if is_candidate else "parent"]
                require(player["model_id"] == "wdl-v1-sha256-"+digest and
                        player["search"]["depth"] == 5, "wrong opponent")
            scores.append(candidate_score(game["result"], "white" if arm else "black"))
    if cli is not None:
        replay_matches(cli, matches)
    score = sum(scores) / len(scores)
    passed = promote(cfg, score)
    result = dict(score=score, wins=scores.count(1), draws=scores.count(.5), losses=scores.count(0),
                  promoted=passed, pilot=cfg["pilot"], parent=cfg["parent"], candidate=info["candidate"],
                  champion=info["candidate"] if passed else cfg["parent"])
    if cfg["recipe"] >= 2:
        result["evidence"] = proof
    return result


def audit_round(cli, state, cfg):
    """Rebuild the data and replay moves before publishing any decision."""
    n = cfg["round"]
    d = folder(state, n)
    verify_plan(cfg, n, cfg["parent"])
    require(cfg == read(d / "plan.json"), "different plan on disk")
    info = read(d / "training.json")
    proof = evidence(state, d, cfg, info, SIZE)
    check_training(state, d, cfg, info)
    held_out(state, cfg, info)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        new, count, plies = dataset(state, cfg, out)
        if cfg["recipe"] >= 3:
            require(info["selection"] == read(out / "selection.json"), "replay selection changed")
        data = out / "games.tsv"
        require((new, count, plies) == (info["unique"], info["metrics"]["games"], info["metrics"]["examples"])
                and sha(data) == info["data_sha256"], "dataset differs from training")
        replay_export(cli, data, count, plies)
    result = score_round(state, cfg, info, proof, cli)
    require(evidence(state, d, cfg, info, SIZE) == proof, "files changed during verification")
    return result


def decide(cli, state, cfg):
    require(cfg["recipe"] in (2, 3, 4) and active(state, cfg["round"]).stem == cfg["parent"], "stale parent")
    result = audit_round(cli, state, cfg)
    save(folder(state, cfg["round"]) / "decision.json", result)
    print(result, flush=True)


def latest(state):
    completed = {int(p.parent.name) for p in (state / "rounds").glob("*/decision.json")}
    require(completed == set(range(1, len(completed)+1)), "gap in champion history")
    return len(completed)+1


def verify_history(cli, state):
    n = latest(state)
    current = active(state, n)
    for j in range(1, n):
        d = folder(state, j)
        result = audit_round(cli, state, read(d / "plan.json"))
        require(result == read(d / "decision.json"), f"wrong decision in round {j}")
        print("verified", j, result["score"], flush=True)
    print("champion", current.stem)
    return current


def cycle(cli, state, n, pilot, role, jobs, online, timeout, git_env=None, *,
          takeover_after=300, poll=30, interval=90):
    """Each role owns its share until a single, durable takeover wins a Git push."""
    require(takeover_after >= 0 and poll > 0 and interval >= 0, "invalid checkpoint timing")
    d = folder(state, n)
    deadline = time.monotonic()+timeout
    last = None
    marker = d / "takeover.json"

    def checkpoint():
        while True:
            try:
                exchange(state, git_env, number=n, role=role)
                return
            except ConnectionError:
                if time.monotonic() >= deadline:
                    raise
                print("waiting for archive; takeover disabled while offline", flush=True)
                time.sleep(poll)

    if online:
        checkpoint()
    cfg = plan(state, n, pilot)
    if (d / "decision.json").exists():
        active(state, n+1)
        return
    require(n == latest(state), "non-contiguous round")

    def report():
        status = progress(d, cfg, SIZE)
        print(json.dumps(dict(status, worker=role)), flush=True)
        return status

    def sync(force=False):
        nonlocal last
        if online and (force or last is None or time.monotonic()-last >= interval):
            checkpoint()
            last = time.monotonic()
            report()

    def identity(name):
        save(d / "workers" / (name + ".json"), dict(engine=cfg["engine"], binary_sha256=sha(cli)))

    def owns_all():
        if marker.exists():
            claim = read(marker)
            require(claim["id"] == cfg["id"], "wrong takeover round")
            if claim["role"] != role:
                raise Superseded(f"round {n} assigned to {claim['role']}")
            return True
        return role == "all"

    owns_all()
    identity(role)
    sync(True)

    def wait(ready):
        """Return False only when this worker must fill in the peer's missing work."""
        timer = IdleTimer(takeover_after)
        sync(True)
        while not ready():
            require(online and time.monotonic() < deadline, "waiting for peer, resume same round")
            status = progress(d, cfg, SIZE)
            if not owns_all() and timer.stalled(status, time.monotonic()):
                # No missing work is produced until the claim is confirmed remotely.
                save(marker, dict(id=cfg["id"], role=role, phase=status["phase"]))
                identity("all")
                sync(True)
                print(f"{role} taking over round {n}", flush=True)
                return False
            time.sleep(poll)
            sync(True)
        return True

    def trained():
        return (d / "training.json").exists()

    def done():
        return (d / "decision.json").exists()

    def games_ready():
        return all(shard(d, i).exists() for i in range(cfg["games"]//SIZE))

    def pairs_ready():
        return all(pair_path(d, i).exists() for i in range(cfg["pairs"]))

    with ThreadPoolExecutor(jobs) as pool:
        while not done():
            assignment = "all" if owns_all() else role
            trainer = assignment != "colab"
            if not trained():
                generate(cli, state, cfg, assignment, pool, sync)
                if trainer:
                    if not wait(games_ready):
                        continue
                    if not trained():
                        fit(cli, state, cfg)
                if not wait(trained):
                    continue
            if done():
                break
            evaluate(cli, state, cfg, assignment, pool, sync)
            if trainer:
                if not wait(pairs_ready):
                    continue
                if not done():
                    decide(cli, state, cfg)
            if not wait(done):
                continue
    active(state, n+1)
    report()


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
    parser.add_argument("--takeover-after", type=int, default=300, help="Idle seconds before takeover; 0 disables")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--status", action="store_true")
    modes.add_argument("--verify", action="store_true")
    modes.add_argument("--play", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    require(args.start > 0 and args.rounds > 0 and args.jobs > 0, "invalid counts")
    if args.status:
        if args.sync:
            exchange(args.state, read_only=True)
        d = folder(args.state, args.start)
        print(json.dumps(progress(d, read(d / "plan.json"), SIZE)))
        return
    if args.verify:
        verify_history(args.cli, args.state)
        return
    if args.play is not None:
        if args.sync:
            exchange(args.state, read_only=True)
        require(args.play and args.play[0] in ("search", "self-play") and "--model" not in args.play,
                "use search or self-play without --model")
        n = latest(args.state)
        subprocess.run([args.cli, *args.play, "--model", active(args.state, n)], check=True)
        return
    for n in range(args.start, args.start+args.rounds):
        cycle(args.cli, args.state, n, not args.full, args.role, args.jobs, args.sync, args.timeout,
              takeover_after=args.takeover_after)


if __name__ == "__main__":
    main()
