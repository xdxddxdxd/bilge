"""External benchmark only. Nothing in this module supplies training examples."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import random
import subprocess
import time

import chess
import chess.engine


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def openings(count, seed):
    """Four mirrored legal moves per side, sampled without a book or evaluations."""
    rng = random.Random(seed)
    seen = set()
    for _ in range(count * 100):
        board = chess.Board()
        for _ in range(4):
            m = rng.choice(sorted(board.legal_moves, key=lambda move: move.uci()))
            board.push(m)
            reply = chess.Move(m.from_square ^ 56, m.to_square ^ 56, m.promotion)
            if not board.is_legal(reply):
                break
            board.push(reply)
        key = tuple(board.fen().split()[:4])
        if len(board.move_stack) != 8 or key in seen or board.is_game_over(claim_draw=True):
            continue
        seen.add(key)
        yield [move.uci() for move in board.move_stack]
        if len(seen) == count:
            return
    raise ValueError("not enough distinct openings")


def bilge_move(cli, model, board, depth):
    result = subprocess.run([cli, "search", "--model", model, "--depth", str(depth),
                             "--dead-check", "material", "--moves",
                             *(m.uci() for m in board.move_stack)],
                            capture_output=True, text=True, timeout=90, check=True)
    fields = dict(line.split("=", 1) for line in result.stdout.splitlines())
    if fields["action"] != "move" or int(fields["depth"]) != depth:
        raise ValueError(fields)
    return board.parse_uci(fields["bestmove"])


def play(args, index, prefix, color):
    board = chess.Board()
    for uci in prefix:
        board.push_uci(uci)
    started = time.monotonic()
    with chess.engine.SimpleEngine.popen_uci(str(args.stockfish), timeout=30) as sf:
        name = sf.id["name"]
        options = {"Threads": 1, "Hash": 16, "UCI_LimitStrength": args.elo is not None}
        if args.elo is None:
            options["Skill Level"] = 20
        else:
            options["UCI_Elo"] = args.elo
        sf.configure(options)
        while not (outcome := board.outcome(claim_draw=True)):
            if board.turn == color:
                move = bilge_move(args.cli, args.model, board, args.depth)
            else:
                move = sf.play(board, chess.engine.Limit(depth=args.depth)).move
            if move not in board.legal_moves:
                raise ValueError("illegal move")
            board.push(move)
    return dict(pair=index, white=color, result=outcome.result(), termination=outcome.termination.name,
                moves=[m.uci() for m in board.move_stack], opponent=name,
                seconds=round(time.monotonic()-started, 3))


def run(args):
    if args.pairs < 1 or args.jobs < 1:
        raise ValueError("positive pair and worker counts required")
    prefixes = list(openings(args.pairs, args.seed))
    args.out.mkdir(parents=True, exist_ok=False)
    settings = dict(partition="evaluation_external", pairs=args.pairs, seed=args.seed,
                    depth=args.depth, elo=args.elo, model=digest(args.model), cli=digest(args.cli),
                    reference=digest(args.stockfish), arbiter=chess.__version__)
    (args.out / "settings.json").write_text(json.dumps(settings))
    def worker(job):
        i, color = job
        game = play(args, i, prefixes[i], color)
        path = args.out / f"{i:04d}-{int(color)}.json"
        path.write_text(json.dumps(game))
        print(i, color, game["result"], len(game["moves"]), game["seconds"], flush=True)
    with ThreadPoolExecutor(args.jobs) as pool:
        list(pool.map(worker, [(i, c) for i in range(args.pairs) for c in (True, False)]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("cli", "model", "stockfish", "out"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--pairs", type=int, default=32)
    parser.add_argument("--seed", type=int, default=14000001)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--depth", type=int, choices=(3,4,5), default=5)
    strength = parser.add_mutually_exclusive_group()
    strength.add_argument("--elo", type=int, default=1320)
    strength.add_argument("--no-elo-limit", dest="elo", action="store_const", const=None)
    run(parser.parse_args())
