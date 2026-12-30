"""Compare the two frozen P8 candidates on paired, held-out openings."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import time
from uuid import uuid4

from archive import INITIAL_FEN, require, validate_game
from p8_train import ARMS, PARENT, RATE, SHUFFLE, sha, steps
from pilot_evaluation import EvaluationOptions, choose_openings, candidate_score


def summarize(matches, arms=(4, 5), comparisons=1):
    labels = {0: "p0", 4: "d4", 5: "d5"}
    require(len(matches) == 400, "expected 400 games")
    scores = []
    pairs = []
    for index in range(200):
        a, b = matches[2*index:2*index+2]
        require(a["opening"] == b["opening"] and (a["white_arm"], b["white_arm"]) == arms,
                "incomplete color pair")
        x = candidate_score(a["result"], "white")
        y = candidate_score(b["result"], "black")
        require(x is not None and y is not None, "incomplete game")
        scores.extend([x, y])
        pairs.append((x + y) / 2)
    mean = statistics.mean(pairs)
    radius = math.sqrt(math.log(2 * comparisons / 0.05) / (2 * len(pairs)))
    return dict(perspective=labels[arms[0]], games=len(scores), wins=scores.count(1), draws=scores.count(0.5),
                losses=scores.count(0), score=mean, as_white=statistics.mean(scores[::2]),
                as_black=statistics.mean(scores[1::2]), pairs=len(pairs),
                pairs_won=sum(s > 0.5 for s in pairs), pairs_lost=sum(s < 0.5 for s in pairs),
                pairs_tied=pairs.count(0.5), hoeffding_95=[max(0, mean-radius), min(1, mean+radius)],
                decision=labels[arms[0]] if mean-radius > 0.5 else labels[arms[1]] if mean+radius < 0.5 else "inconclusive",
                plies=sum(g["ply_count"] for g in matches), endings=dict(Counter(g["termination"] for g in matches)))


def match_game(cli, models, reports, openings, commit, arms, run_id, job):
    index, white = job
    black = arms[1] if white == arms[0] else arms[0]
    opening = openings[index]
    ordinal = 2 * index + arms.index(white) + 1
    command = [cli, "self-play", "--model", models[white], "--black-model", models[black],
               "--depth", "5", "--black-depth", "5", "--exploration-percent", "0",
               "--dead-check", "material", "--max-plies", "20000", "--seconds", "0",
               "--seed", opening["seed"], "--moves", *opening["moves"]]
    started = datetime.now(timezone.utc).isoformat()
    result = json.loads(subprocess.check_output(command))
    require(result["status"] == "complete" and all(move["search"]["depth"] == 5 and
            not move["exploration"]["explored"] for move in result["moves"]), f"invalid game {ordinal}")
    moves = [{"uci": u} for u in opening["moves"]] + result["moves"]
    players = {color: {"model_id": "wdl-v1-sha256-" + reports[arm]["training"]["model_sha256"],
                       "search": {"algorithm": "alphabeta", "depth": 5}}
               for color, arm in (("white", white), ("black", black))}
    game = dict(result, type="game", schema_version=1, run_id=run_id, ordinal=ordinal,
                game_id=f"{run_id}:{ordinal}:0", attempt=0, partition="evaluation_internal",
                engine_commit=commit, players=players, white_arm=white, opening=opening,
                initial_fen=INITIAL_FEN, moves=moves, ply_count=len(moves), seed=opening["seed"],
                started_at=started, ended_at=datetime.now(timezone.utc).isoformat(), dead_check="material")
    validate_game(game)
    return game


def run(cli, folders, out, jobs, commit):
    models, reports, positions, seeds = {}, {}, set(), {SHUFFLE}
    for arm, folder in folders.items():
        model = folder / "candidate.bwdl"
        report = json.loads((folder / "report.json").read_text())
        t = report["training"]
        count, base = ARMS[arm]
        require(report["depth"] == arm and report["games"] == t["games"] == count and
                report["parent_sha256"] == PARENT and report["first_seed"] == base and
                report["epochs"] == 1 and report["rate"] == RATE and report["shuffle_seed"] == SHUFFLE and
                t["recipe"] == "game_balanced_color_flip" and t["model_sha256"] == sha(model) and
                steps(model) == report["parent_steps"] + 2 * report["plies"] and
                t["keys_sha256"] == sha(folder / "positions.gz"), f"invalid D{arm} input")
        with gzip.open(folder / "positions.gz", "rt") as stream:
            positions.update(line.strip() for line in stream)
        seeds.update(range(base, base+report["attempts"]))
        models[arm], reports[arm] = model, report
    require(sha(models[4]) != sha(models[5]), "identical models")
    out.mkdir(parents=True, exist_ok=False)
    options = EvaluationOptions(pairs=200, opening_seed=810000000, opening_plies=8, jobs=jobs)
    openings = choose_openings(cli, models[4], options, seeds, positions)
    require(len({o["position_key"] for o in openings}) == 200 and
            all(o["position_key"] not in positions for o in openings), "training overlap")
    (out / "openings.json").write_text(json.dumps(openings))
    del positions

    return tournament(cli, models, reports, openings, out, jobs, commit)


def tournament(cli, models, reports, openings, out, jobs, commit, arms=(4, 5), comparisons=1):
    run_id = str(uuid4())
    require(len(openings) == 200 and set(arms) == set(models) and len(models) == 2,
            "expected two models and 200 openings")

    def play(job):
        return match_game(cli, models, reports, openings, commit, arms, run_id, job)

    matches = []
    start = time.perf_counter()
    tasks = [(index, white) for index in range(200) for white in arms]
    with ThreadPoolExecutor(max_workers=jobs) as pool, gzip.open(out / "matches.jsonl.gz", "wt") as raw:
        for game in pool.map(play, tasks):
            raw.write(json.dumps(game, separators=(",", ":")) + "\n")
            matches.append({k: game[k] for k in ("ordinal", "opening", "white_arm", "result", "termination", "ply_count")})
            if len(matches) % 10 == 0:
                print(len(matches), "/400", round(time.perf_counter()-start), flush=True)
    summary = summarize(matches, arms, comparisons)
    report = dict(run_id=run_id, engine_commit=commit, training=reports, jobs=jobs, depth=5,
                  seconds=time.perf_counter()-start, summary=summary, matches_sha256=sha(out / "matches.jsonl.gz"))
    (out / "results.json").write_text(json.dumps(matches))
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("d4", type=Path)
    parser.add_argument("d5", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("commit")
    parser.add_argument("--jobs", type=int, default=len(os.sched_getaffinity(0)))
    args = parser.parse_args()
    run(args.cli.resolve(), {4: args.d4, 5: args.d5}, args.out, args.jobs, args.commit)
