"""Paired color audit of the frozen P14 benchmark, independent of training."""
from collections import Counter
import json
from pathlib import Path
import sys
import statistics

from p14_report import audit


def paired_test(deltas):
    # Each pair may exchange its two scores under the symmetry null.
    ways = Counter({0: 1})
    for delta in deltas:
        updated = Counter()
        for total, count in ways.items():
            updated[total + delta] += count
            updated[total - delta] += count
        ways = updated
    return sum(count for diff, count in ways.items() if abs(diff) >= abs(sum(deltas))) / 2**len(deltas)


def analyze(root, model):
    folders = [root / name for name in ("colab", "kaggle")]
    report = audit(folders, model)
    deltas = []
    summary = {}
    for white in (True, False):
        games = [json.loads(p.read_bytes()) for d in folders for p in d.glob(f"*-{int(white)}.json")]
        wins = "1-0" if white else "0-1"
        losses = [g for g in games if g["result"] not in (wins, "1/2-1/2")]
        summary["white" if white else "black"] = dict(
            wins=sum(g["result"] == wins for g in games), losses=len(losses),
            draws=sum(g["result"] == "1/2-1/2" for g in games),
            losses_within_40_played_plies=sum(len(g["moves"]) <= 48 for g in losses),
            median_plies_to_loss=statistics.median([len(g["moves"])-8 for g in losses]) if losses else None)
    for d, run in zip(folders, report["sources"]):
        for i in range(run["settings"]["pairs"]):
            a,b = [json.loads((d / f"{i:04d}-{j}.json").read_bytes())["result"] for j in (1,0)]
            points = {"1-0": 2, "0-1": 0, "1/2-1/2": 1}
            deltas.append(points[a] - (2 - points[b]))
    return dict(summary, white_better=sum(d>0 for d in deltas), black_better=sum(d<0 for d in deltas),
                equal=deltas.count(0), two_sided_p=paired_test(deltas),
                white_minus_black=sum(deltas)/(2*len(deltas)))


if __name__ == "__main__":
    print(json.dumps(analyze(Path(sys.argv[1]),sys.argv[2]), indent=2))
