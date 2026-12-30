"""Compare three Release CLI builds on complete games, rotating execution order."""
import argparse
import json
from pathlib import Path
import subprocess
import time


def compare(engines, baseline, candidate):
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
        seconds = [0.0] * 3
        order = [(index + offset) % 3 for offset in range(3)]
        if index >= 3:
            order.reverse()
        for side in order:
            start = time.perf_counter()
            raw = subprocess.check_output([str(engines[side]), *args])
            seconds[side] = time.perf_counter() - start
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
    totals = [sum(row["seconds"][i] for row in rows) for i in range(3)]
    report = {"builds": ["p0", "p1", "p2"], "games": rows, "seconds": totals,
              "p1_over_p0": totals[0] / totals[1], "p2_over_p1": totals[1] / totals[2],
              "p2_over_p0": totals[0] / totals[2]}
    print(json.dumps(report), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engines", type=Path, nargs=3)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    compare([path.resolve() for path in args.engines], args.baseline, args.candidate)
