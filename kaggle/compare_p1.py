"""Compare two Release builds using identical P0 self-play prefixes."""
import json
from pathlib import Path
import subprocess
import sys
import time


def measure(cli, model, seed):
    start = time.perf_counter()
    raw = subprocess.check_output([str(cli), "self-play", "--model", str(model),
        "--seed", str(seed), "--max-plies", "48", "--seconds", "0",
        "--exploration-percent", "10", "--dead-check", "material", "--profile-timing"])
    elapsed = time.perf_counter() - start
    result = json.loads(raw)
    times = [move.pop("timing") for move in result["moves"]]
    result.pop("final_turn_timing", None)
    return result, {"wall": elapsed, **{key.removesuffix("_ns"): sum(t[key] for t in times) / 1e9
        for key in ("model_ns", "rules_ns", "search_ns")}}


def compare(before, after, baseline, candidate):
    runs = [[], []]
    for index, (model, seed) in enumerate([(baseline, 1000000), (candidate, 1000001),
                                            (candidate, 1000002), (baseline, 1000003)]):
        results = []
        for side in ([0, 1] if index % 2 == 0 else [1, 0]):
            game, timings = measure((before, after)[side], model, seed)
            results.append(game)
            runs[side].append(timings)
        if results[0] != results[1]:
            raise ValueError(f"Different engine results at seed {seed}")
        print(seed, len(results[0]["moves"]), "plies matched", flush=True)
    totals = [{k: sum(row[k] for row in rows) for k in rows[0]} for rows in runs]
    print(json.dumps({"seconds_p0_p1": totals, "speedup": totals[0]["wall"] / totals[1]["wall"]}))


if __name__ == "__main__":
    compare(*(Path(arg).resolve() for arg in sys.argv[1:]))
