"""Paired color audit of the frozen P14 benchmark, independent of training."""
from collections import Counter
import argparse
import json
from pathlib import Path
import statistics
import subprocess

import chess
from p14_benchmark import openings, digest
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


def analyze(root, model, *, verified=None):
    folders = [root / name for name in ("colab", "kaggle")]
    report = audit(folders, model) if verified is None else verified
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


def mirror_probe(root, cli, model):
    """Change color, turn and rank together. No history is passed to either side."""
    def probe(board):
        def fields(command):
            output = subprocess.check_output([cli, *command, "--fen", board.fen()], text=True)
            return dict(line.split("=",1) for line in output.splitlines())
        prediction = fields(["model", "predict", model])
        search = fields(["search", "--model", model, "--depth", "5", "--dead-check", "material"])
        return (float(prediction["win"])-float(prediction["loss"]), int(search["score"]),
                chess.Move.from_uci(search["bestmove"]))

    rows = []
    for name in ("colab", "kaggle"):
        settings = json.loads((root/name/"settings.json").read_bytes())
        for moves in openings(settings["pairs"], settings["seed"]):
            board = chess.Board()
            for m in moves:
                board.push_uci(m)
            a,x,m = probe(board)
            b,y,k = probe(board.mirror())
            same = k == chess.Move(m.from_square ^ 56, m.to_square ^ 56, m.promotion)
            rows.append((a,b,x,y,same))
    return dict(positions=len(rows), mirrored_move_matches=sum(r[4] for r in rows),
                prediction_mae=statistics.mean(abs(r[0]-r[1]) for r in rows),
                search_mae=statistics.mean(abs(r[2]-r[3]) for r in rows),
                white_score=statistics.mean(r[2] for r in rows),
                black_score=statistics.mean(r[3] for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--cli", type=Path)
    args = parser.parse_args()
    result = analyze(args.root, digest(args.model))
    if args.cli:
        result["mirror"] = mirror_probe(args.root, args.cli, args.model)
    print(json.dumps(result, indent=2))
