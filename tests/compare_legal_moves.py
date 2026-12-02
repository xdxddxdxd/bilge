"""Compare Bilge's legal moves with python-chess on synthetic test positions."""

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import subprocess
import time

import chess


# Reference positions shared with the C++ Perft suite.
REFERENCES = {
    "start": chess.STARTING_FEN,
    "kiwipete": "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "rook-and-pawns": "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "promotions": "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
    "checking-promotions": "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
    "middle-game": "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
}

SPECIAL_CASES = {
    "castling": "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1",
    "castling-through-check": "4kr2/8/8/8/8/8/8/R3K2R w KQ - 0 1",
    "castling-into-check": "4k1r1/8/8/8/8/8/8/R3K2R w KQ - 0 1",
    "en-passant": "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 17",
    "pinned-en-passant": "k7/8/8/r4pPK/8/8/8/8 w - f6 0 20",
    "quiet-and-capture-promotions": "1r5k/P7/8/8/8/8/8/K7 w - - 0 1",
    "double-check": "4r1k1/8/8/8/1b6/8/8/4K3 w - - 0 1",
    "checkmate": "7k/6Q1/5K2/8/8/8/8/8 b - - 0 1",
    "stalemate": "7k/5K2/6Q1/8/8/8/8/8 b - - 0 1",
}

REQUIRED_EVENTS = (
    "kingside-castle", "queenside-castle", "en-passant", "rejected-en-passant",
    "quiet-promotion-q", "quiet-promotion-r", "quiet-promotion-b", "quiet-promotion-n",
    "capture-promotion-q", "capture-promotion-r", "capture-promotion-b", "capture-promotion-n",
    "double-check", "checkmate", "stalemate",
)


def reference_position(fen):
    position = chess.Board(fen)
    if not position.is_valid():
        raise ValueError(f"Invalid reference FEN ({position.status()}): {fen}")
    return position


def record_events(coverage, board, moves):
    side = "white" if board.turn == chess.WHITE else "black"
    if len(board.checkers()) > 1:
        coverage[f"{side}:double-check"] += 1
    if not moves:
        event = "checkmate" if board.is_check() else "stalemate"
        coverage[f"{side}:{event}"] += 1
    if board.has_pseudo_legal_en_passant() and not board.has_legal_en_passant():
        coverage[f"{side}:rejected-en-passant"] += 1
    for move in moves:
        if board.is_castling(move):
            side_of_board = "kingside" if board.is_kingside_castling(move) else "queenside"
            coverage[f"{side}:{side_of_board}-castle"] += 1
        if board.is_en_passant(move):
            coverage[f"{side}:en-passant"] += 1
        if move.promotion:
            kind = "capture" if board.is_capture(move) else "quiet"
            coverage[f"{side}:{kind}-promotion-{chess.piece_symbol(move.promotion)}"] += 1


class Comparison:
    def __init__(self, process):
        self.process = process
        self.coverage = Counter()
        self.positions = 0
        self.moves = 0
        self.states = 0

    def validate(self, board, case, verify_state):
        fen = board.fen(en_passant="fen")
        mode = "state" if verify_state else "moves"
        expected = {move.uci(): move for move in board.legal_moves}

        try:
            self.process.stdin.write(f"{mode}\t{fen}\n")
            self.process.stdin.flush()
            response = self.process.stdout.readline()
        except OSError as error:
            self.fail(case, board, fen, f"Probe communication failed: {error}")

        if not response:
            self.fail(case, board, fen, "Bilge stopped before returning its legal moves.")
        fields = response.rstrip("\r\n").split("\t")
        if len(fields) < 2:
            self.fail(case, board, fen, f"Invalid probe response: {response!r}")
        actual_fen, checked, *entries = fields
        if actual_fen != fen:
            self.fail(case, board, fen, f"Bilge FEN: {actual_fen}")
        if checked != ("check" if board.is_check() else "clear"):
            self.fail(case, board, fen, f"Check status mismatch. Bilge returned {checked!r}.")

        if verify_state and len(entries) % 2:
            self.fail(case, board, fen, "Missing child FEN in probe response.")
        actual = entries[::2] if verify_state else entries
        actual_moves = set(actual)
        missing = sorted(expected.keys() - actual_moves)
        extra = sorted(actual_moves - expected.keys())
        if missing or extra or len(actual) != len(actual_moves):
            duplicates = sorted(uci for uci, count in Counter(actual).items() if count > 1)
            self.fail(case, board, fen, f"Missing: {missing}\nExtra: {extra}\nDuplicates: {duplicates}")

        if verify_state:
            record_events(self.coverage, board, expected.values())
            for uci, child in zip(actual, entries[1::2]):
                board.push(expected[uci])
                expected_child = board.fen(en_passant="fen")
                board.pop()
                if child != expected_child:
                    self.fail(case, board, fen, f"Move: {uci}\nExpected child: {expected_child}\nBilge child: {child}")
            self.states += len(actual)
        self.positions += 1
        self.moves += len(actual)
        return list(expected.values())

    @staticmethod
    def fail(case, board, fen, message):
        path = " ".join(move.uci() for move in board.move_stack)
        raise ValueError(f"{case}\nFEN: {fen}\nPath: {path or '(root)'}\n{message}")


def compare_tree(comparison, board, case, depth, root=True):
    moves = comparison.validate(board, case, verify_state=root)
    if depth > 1:
        for move in moves:
            board.push(move)
            compare_tree(comparison, board, case, depth - 1, root=False)
            board.pop()


def compare_positions(comparison, args):
    for name, fen in SPECIAL_CASES.items():
        board = reference_position(fen)
        comparison.validate(board, name, verify_state=True)
        comparison.validate(board.mirror(), f"{name}/mirrored", verify_state=True)
    missing_events = [
        f"{side}:{event}"
        for side in ("white", "black")
        for event in REQUIRED_EVENTS
        if not comparison.coverage[f"{side}:{event}"]
    ]
    if missing_events:
        raise ValueError(f"Missing special-rule coverage: {', '.join(missing_events)}")

    for name, fen in REFERENCES.items():
        before = comparison.positions
        compare_tree(comparison, reference_position(fen), name, args.depth)
        print(f"{name}: {comparison.positions - before} positions compared", flush=True)

    rng = random.Random(args.seed)
    starting_positions = list(REFERENCES.items())
    for index in range(args.games):
        name, fen = starting_positions[index % len(starting_positions)]
        board = reference_position(fen)
        case = f"random game {index + 1}/{name}, seed {args.seed}"
        for ply in range(args.plies + 1):
            moves = comparison.validate(board, case, verify_state=True)
            if ply == args.plies or board.is_game_over(claim_draw=False):
                break
            board.push(rng.choice(sorted(moves, key=chess.Move.uci)))


def build_probe():
    source = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True,
    ).strip()
    build = source.parent / f"engine-build-legal-{commit[:12]}"
    print(f"Bilge source commit: {commit}", flush=True)
    subprocess.run([
        "cmake", "-S", str(source), "-B", str(build),
        "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=ON",
    ], check=True)
    subprocess.run([
        "cmake", "--build", str(build), "--config", "Release",
        "--target", "chess_legal_probe", "--parallel",
    ], check=True)
    for path in (build / "chess_legal_probe", build / "chess_legal_probe.exe",
                 build / "Release" / "chess_legal_probe.exe"):
        if path.is_file():
            return path, source.parent / f"legal-moves-{commit[:12]}.json", commit
    raise FileNotFoundError(f"chess_legal_probe was not found under {build}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", type=Path, help="Use an already compiled chess_legal_probe")
    parser.add_argument("--source-commit", help="Record the commit used to build an existing --probe")
    parser.add_argument("--depth", type=int, default=4, help="Number of move-set levels from each reference")
    parser.add_argument("--games", type=int, default=64, help="Number of synthetic random games")
    parser.add_argument("--plies", type=int, default=160, help="Maximum half-moves per synthetic game")
    parser.add_argument("--seed", type=int, default=20261202)
    parser.add_argument("--report", type=Path, help="Write JSON summary and failure details")
    args = parser.parse_args()
    if args.depth < 1 or args.games < 0 or args.plies < 0:
        parser.error("depth must be positive and games and plies must be nonnegative")

    commit = args.source_commit
    if args.probe is None:
        args.probe, default_report, commit = build_probe()
        if args.report is None:
            args.report = default_report

    start = time.perf_counter()
    with subprocess.Popen(
        [str(args.probe.resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        text=True, encoding="utf-8", bufsize=1,
    ) as process:
        comparison = Comparison(process)
        failure = None
        try:
            compare_positions(comparison, args)
        except (OSError, ValueError) as error:
            failure = str(error)
        finally:
            try:
                process.stdin.close()
            except BrokenPipeError:
                pass
        exit_code = process.wait()
        if failure is None and exit_code:
            failure = f"Bilge probe exited with code {exit_code}."

    summary = {
        "status": "passed" if failure is None else "failed",
        "reference": f"python-chess {chess.__version__}",
        "bilge_commit": commit,
        "depth": args.depth,
        "games": args.games,
        "plies": args.plies,
        "seed": args.seed,
        "positions_checked": comparison.positions,
        "legal_moves_compared": comparison.moves,
        "child_states_and_undos_checked": comparison.states,
        "special_rule_coverage": dict(sorted(comparison.coverage.items())),
        "elapsed_seconds": round(time.perf_counter() - start, 2),
    }
    if failure is not None:
        summary["failure"] = failure
        print(failure, flush=True)
    report = json.dumps(summary, ensure_ascii=False, indent=2)
    print(report, flush=True)
    if args.report:
        args.report.write_text(report + "\n", encoding="utf-8")
        print(f"Report: {args.report}", flush=True)
    return int(failure is not None)


if __name__ == "__main__":
    raise SystemExit(main())
