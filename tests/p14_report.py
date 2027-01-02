"""Audit and score an isolated external benchmark. Requires chess==1.11.2."""
from collections import Counter
import argparse
import json
import math
from pathlib import Path

import chess
from p14_benchmark import openings


def require(ok, message):
    if not ok:
        raise ValueError(message)


def bounds(score, n):
    """Invert two one-sided Chernoff bounds for independent scores in [0,1]."""
    def lower(x):
        if x == 0:
            return 0.0
        lo, hi = 0.0, x
        for _ in range(60):
            p = (lo + hi)/2
            divergence = x*math.log(x/p)
            if x < 1:
                divergence += (1-x)*math.log((1-x)/(1-p))
            if n*divergence > math.log(40):
                lo = p
            else:
                hi = p
        return lo
    return lower(score), 1-lower(1-score)


def rating(score, anchor):
    if anchor is None or not 0 < score < 1:
        return None
    return round(anchor + 400*math.log10(score/(1-score)), 1)


def summarize(pairs, anchor):
    require(len(pairs) > 0, "empty benchmark")
    scores = [s for pair in pairs for s in pair]
    average = sum(scores)/len(scores)
    limits = bounds(average, len(pairs))
    return dict(games=len(scores), pairs=len(pairs), wins=scores.count(1),
                draws=scores.count(.5), losses=scores.count(0), points=sum(scores), score=average,
                white=sum(scores[::2])/len(pairs), black=sum(scores[1::2])/len(pairs),
                pair_points=dict(sorted(Counter(sum(pair) for pair in pairs).items())),
                score_interval=limits, nominal_performance=rating(average, anchor),
                nominal_interval=[rating(x, anchor) for x in limits])


def audit(folders, model):
    signature = None
    seen, pairs, sources = set(), [], []
    plies = 0
    for folder in folders:
        cfg = json.loads((folder/"settings.json").read_bytes())
        require(cfg["partition"] == "evaluation_external" and cfg["model"] == model,
                "wrong model or partition")
        sig = [cfg[k] for k in ("reference", "elo", "depth", "arbiter")]
        require(signature is None or sig == signature, "incompatible settings")
        signature = sig
        batch = []
        require(len(list(folder.glob("*-*.json"))) == 2*cfg["pairs"], "incomplete run")
        for i, prefix in enumerate(openings(cfg["pairs"], cfg["seed"])):
            board = chess.Board()
            for m in prefix:
                board.push_uci(m)
            key = tuple(board.fen().split()[:4])
            require(key not in seen, "duplicate opening")
            seen.add(key)
            pair = []
            for white in (True, False):
                game = json.loads((folder/f"{i:04d}-{int(white)}.json").read_bytes())
                require(game["pair"] == i and game["white"] is white and game["moves"][:8] == prefix
                        and game["opponent"] == "Stockfish 16", "invalid opening or opponent")
                b = board.copy()
                for move in game["moves"][8:]:
                    require(not b.is_game_over(claim_draw=True), "game continued after termination")
                    parsed = chess.Move.from_uci(move)
                    require(parsed in b.legal_moves, "illegal move")
                    b.push(parsed)
                outcome = b.outcome(claim_draw=True)
                require(outcome and outcome.result() == game["result"]
                        and outcome.termination.name == game["termination"], "result mismatch")
                plies += len(b.move_stack)
                pair.append(.5 if outcome.winner is None else int(outcome.winner == white))
            batch.append(pair)
        pairs.extend(batch)
        sources.append(dict(settings=cfg, result=summarize(batch,cfg["elo"])))
    require(signature, "no inputs")
    return dict(sources=sources, plies=plies, overall=summarize(pairs,signature[1]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_sha256")
    parser.add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.folders, args.model_sha256), indent=2))
