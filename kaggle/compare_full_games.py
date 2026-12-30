"""Compare P0/P1/P2 or P2/P3 Release builds on complete games."""
import argparse
import json
from pathlib import Path
import subprocess
import time


def compare(engines, baseline, candidate, isolate_cache=False):
    if len(engines) not in (2, 3):
        raise ValueError("Supply either P2 P3 or P0 P1 P2")
    paired = len(engines) == 2
    if isolate_cache and paired:
        raise ValueError("--isolate-cache requires P2, P3 without cache, P3")
    repeats = 2 if paired or isolate_cache else 1
    cases = [(1000000, baseline, baseline), (1000001, candidate, candidate),
             (202612050001, candidate, baseline), (1000003, baseline, baseline),
             (1000002, candidate, candidate), (202612050001, baseline, candidate)]
    rows = []
    for index, (seed, white, black) in enumerate(cases):
        mixed = white != black
        args = ["self-play", "--model", str(white), "--seed", str(seed),
                "--max-plies", "20000", "--seconds", "0", "--dead-check", "material",
                "--exploration-percent", "0" if mixed else "10"]
        if mixed:
            args.extend(["--black-model", str(black), "--moves", "h2h3", "g8f6", "g2g3", "h7h5"])
        reference = None
        seconds = [0.0] * len(engines)
        if paired:
            order = [1, 0, 0, 1] if index % 2 else [0, 1, 1, 0]
        else:
            order = [(index + offset) % 3 for offset in range(3)]
            if isolate_cache:
                order += order[::-1]
            elif index >= 3:
                order.reverse()
        for side in order:
            start = time.perf_counter()
            raw = subprocess.check_output([str(engines[side]), *args])
            seconds[side] += (time.perf_counter() - start) / repeats
            game = json.loads(raw)
            if game["status"] != "complete" or not game["result"]:
                raise ValueError(f"Incomplete game {index} on build {side}")
            if reference is not None and game != reference:
                raise ValueError(f"Different game {index} on build {side}")
            reference = game
        row = {"seed": seed, "white": white.name, "black": black.name,
               "plies": len(game["moves"]) + (4 if mixed else 0),
               "nodes": sum(m.get("search", {}).get("nodes", 0) for m in game["moves"]),
               "termination": game["termination"], "result": game["result"], "seconds": seconds}
        print(json.dumps(row), flush=True)
        rows.append(row)
    totals = [sum(row["seconds"][i] for row in rows) for i in range(len(engines))]
    report = {"games": rows, "seconds": totals, "runs_per_case": repeats}
    if paired:
        report.update(builds=["p2", "p3"], p3_over_p2=totals[0] / totals[1])
    elif isolate_cache:
        report.update(builds=["p2", "direct", "cached"], direct_over_p2=totals[0] / totals[1],
                      cached_over_direct=totals[1] / totals[2])
    else:
        report.update(builds=["p0", "p1", "p2"], p1_over_p0=totals[0] / totals[1],
                      p2_over_p1=totals[1] / totals[2], p2_over_p0=totals[0] / totals[2])
    print(json.dumps(report), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isolate-cache", action="store_true",
                        help="compare P2, P3 without cache and P3 with cache")
    parser.add_argument("engines", type=Path, nargs="+")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    compare([path.resolve() for path in args.engines], args.baseline, args.candidate, args.isolate_cache)
