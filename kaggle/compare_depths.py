"""Paired P7 depth tournament and single-process-at-a-time search benchmark."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
import statistics
import subprocess
import time

DEPTHS = (3, 4, 5)
PAIRS = tuple(itertools.combinations(DEPTHS, 2))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def summary(games):
    # One independent unit is an opening played both ways.
    scores = [g["white_score"] if g["white"] > g["black"] else 1 - g["white_score"] for g in games]
    paired = [(a + b) / 2 for a, b in zip(scores[::2], scores[1::2], strict=True)]
    mean = statistics.mean(paired)
    # Two tails and three comparisons, Bonferroni-adjusted Hoeffding intervals.
    radius = math.sqrt(math.log(2 * len(PAIRS) / 0.05) / (2 * len(paired)))
    return dict(wins=scores.count(1), draws=scores.count(0.5), losses=scores.count(0),
                score=mean, interval=[max(0, mean - radius), min(1, mean + radius)],
                white=statistics.mean(scores[::2]), black=statistics.mean(scores[1::2]),
                pairs_won=sum(x > 0.5 for x in paired), pairs_lost=sum(x < 0.5 for x in paired),
                plies=sum(g["plies"] for g in games), endings=dict(Counter(g["termination"] for g in games)))


def run(cli, folder, out, jobs, count, previous):
    model = folder / "candidate.bwdl"
    evaluation = json.loads((folder / "evaluation.json").read_bytes())
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    require(evaluation["candidate_model_id"] == "wdl-v1-sha256-" + digest, "wrong model")
    openings = [p["opening"] for p in evaluation["pairs"][:count]]
    require(len({o["fen"] for o in openings}) == count and count > 0, "missing/duplicate openings")
    require(all(len(o["moves"]) == 4 for o in openings), "unexpected opening length")
    out.mkdir(parents=True, exist_ok=False)
    common = ["--model", model, "--dead-check", "material"]
    archive = folder / evaluation["games_file"]["path"]
    require(hashlib.sha256(archive.read_bytes()).hexdigest() == evaluation["games_file"]["sha256"],
            "unexpected evaluation games")
    with gzip.open(archive, "rt") as stream:
        games = [json.loads(line) for line in stream]
    positions = [o["moves"] for o in openings]
    for game in games:
        moves = game["moves"]
        if len(moves) >= 30:
            positions.append([m["uci"] for m in moves[:len(moves) // 2]])
        if len(positions) == count * 2:
            break
    require(len(positions) == count * 2, "insufficient positions")

    def analyze(engine, moves, depth):
        cmd = [engine, "search", *common, "--moves", *moves]
        if depth:
            cmd += ["--depth", str(depth), "--profile-timing"]
        result = dict(line.split("=", 1) for line in subprocess.check_output(cmd, text=True).splitlines())
        require(result["depth"] == str(depth or 3) and "score" in result, "invalid search")
        return result

    for d in ("2", "6"):
        require(subprocess.run([cli, "search", "--depth", d], capture_output=True).returncode != 0,
                "unsupported depth accepted")
    samples = {d: [] for d in DEPTHS}
    for i, moves in enumerate(positions):
        order = DEPTHS[i % 3:] + DEPTHS[:i % 3]
        for depth in order:
            samples[depth].append(analyze(cli, moves, depth))
        if previous:
            reference = analyze(previous, moves, None)
            require(reference == {k: v for k, v in samples[3][-1].items() if k != "search_ns"},
                    f"P6 mismatch at position {i}")
    speed = {}
    for d, rows in samples.items():
        times = [int(row["search_ns"]) / 1e6 for row in rows]
        speed[d] = dict(mean_ms=statistics.mean(times), median_ms=statistics.median(times),
                        nodes=sum(int(r["nodes"]) for r in rows), positions=len(rows))
    (out / "search.json").write_text(json.dumps(dict(positions=positions, samples=samples)))
    print("Speed", speed, flush=True)

    def play(task):
        index, white, black = task
        opening = openings[index]
        cmd = [cli, "self-play", *common, "--depth", str(white), "--black-depth", str(black),
               "--max-plies", "20000", "--seconds", "0", "--exploration-percent", "0",
               "--seed", opening["seed"], "--moves", *opening["moves"]]
        start = time.perf_counter()
        game = json.loads(subprocess.check_output(cmd))
        require(game["status"] == "complete", f"incomplete match {task}")
        require(all(m["search"]["depth"] == (white, black)[i % 2] and not m["exploration"]["explored"]
                    for i, m in enumerate(game["moves"])), "wrong depth or exploration")
        return {**game, "opening": opening, "index": index, "white": white, "black": black,
                "seconds": time.perf_counter() - start, "plies": len(game["moves"]) + 4,
                "white_score": {"1-0": 1, "0-1": 0, "1/2-1/2": 0.5}[game["result"]]}

    tasks = [(i, w, b) for i in range(count) for lo, hi in PAIRS for w, b in ((hi, lo), (lo, hi))]
    started = time.perf_counter()
    matches = []
    with ThreadPoolExecutor(max_workers=jobs) as pool, gzip.open(out / "matches.jsonl.gz", "wt") as stream:
        for record in pool.map(play, tasks):
            stream.write(json.dumps(record) + "\n")
            matches.append(record)
            if len(matches) % 12 == 0:
                print(len(matches), "/", len(tasks), "games", round(time.perf_counter()-started), "s", flush=True)
    report = dict(candidate_sha256=digest, jobs=jobs, speed=speed, openings=count, matches=len(matches),
                  tournament_seconds=time.perf_counter() - started, p6_checked=bool(previous), results={})
    for lo, hi in PAIRS:
        group = [g for g in matches if {g["white"], g["black"]} == {lo, hi}]
        require(len(group) == 2 * count, "missing matches")
        report["results"][f"{hi}v{lo}"] = summary(group)
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--openings", type=int, default=50)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    run(args.cli.resolve(), args.folder, args.output, args.jobs, args.openings, args.previous)
