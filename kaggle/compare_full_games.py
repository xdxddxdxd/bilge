"""Compare Release builds on complete games, optionally measuring reply ordering."""
import argparse
import json
from pathlib import Path
import subprocess
import time


def compare(engines, baseline, candidate, isolate_cache=False, ordering_base=None, inference=False):
    if len(engines) not in (2, 3):
        raise ValueError("Supply two or three CLI builds")
    paired = len(engines) == 2
    if inference and (not paired or ordering_base == "p3"):
        raise ValueError("Use P4 and P5, or --ordering p0 with P0 and P5")
    if ordering_base and not paired:
        raise ValueError("--ordering requires a reference build and P4")
    if isolate_cache and paired:
        raise ValueError("--isolate-cache requires P2, P3 without cache, P3")
    repeats = 2 if paired or isolate_cache else 1
    if inference and not ordering_base:
        repeats = 4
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
        node_counts = [None] * len(engines)
        seconds = [0.0] * len(engines)
        if paired:
            order = [1, 0, 0, 1] if index % 2 else [0, 1, 1, 0]
            if repeats == 4:
                order += [1 - side for side in order]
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
            if ordering_base:
                # Compare all other fields, including exploration, depth and claims.
                counts = [m["search"].pop("nodes") for m in game["moves"] if "search" in m]
                if not counts or any(type(n) is not int or n <= 0 for n in counts):
                    raise ValueError("Missing or invalid search node counts")
                if node_counts[side] is not None and counts != node_counts[side]:
                    raise ValueError(f"Non-repeatable search at game {index} on build {side}")
                node_counts[side] = counts
            if reference is not None and game != reference:
                raise ValueError(f"Different game {index} on build {side}")
            reference = game
        row = {"seed": seed, "white": white.name, "black": black.name,
               "plies": len(game["moves"]) + (4 if mixed else 0),
               "nodes": [sum(counts) for counts in node_counts] if ordering_base else
                        sum(m.get("search", {}).get("nodes", 0) for m in game["moves"]),
               "termination": game["termination"], "result": game["result"], "seconds": seconds}
        print(json.dumps(row), flush=True)
        rows.append(row)
    totals = [sum(row["seconds"][i] for row in rows) for i in range(len(engines))]
    report = {"games": rows, "seconds": totals, "runs_per_case": repeats}
    if ordering_base:
        nodes = [sum(row["nodes"][i] for row in rows) for i in range(2)]
        target = "p5" if inference else "p4"
        report.update(builds=[ordering_base, target], nodes=nodes, node_reduction=1 - nodes[1] / nodes[0])
        report[f"{target}_over_{ordering_base}"] = totals[0] / totals[1]
    elif inference:
        report.update(builds=["p4", "p5"], p5_over_p4=totals[0] / totals[1])
    elif paired:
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
    parser.add_argument("--inference", action="store_true", help="compare P4 and P5, or P0 and P5 with --ordering p0")
    parser.add_argument("--ordering", choices=("p0", "p3"), help="reference build with different search node counts")
    parser.add_argument("--isolate-cache", action="store_true",
                        help="compare P2, P3 without cache and P3 with cache")
    parser.add_argument("engines", type=Path, nargs="+")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    compare([path.resolve() for path in args.engines], args.baseline, args.candidate,
            args.isolate_cache, args.ordering, args.inference)
