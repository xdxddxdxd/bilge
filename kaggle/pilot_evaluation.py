"""Play color-swapped matches with independent starting positions."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import math
import subprocess
import sys
from tempfile import TemporaryFile
import time

from archive import INITIAL_FEN, json_bytes, require, validate_game


SEARCH_DEPTH = 3
DEAD_CHECK = "material"
CONFIDENCE = 0.95


@dataclass(frozen=True)
class EvaluationOptions:
    pairs: int = 200
    opening_seed: int = 202612050001
    opening_plies: int = 4
    max_plies: int = 20_000
    seconds_per_game: int = 0
    jobs: int = 1

    def validate(self):
        require(self.pairs > 0 and self.opening_plies > 0 and self.max_plies > 0 and self.jobs > 0,
                "Evaluation counts and plies must be positive")
        require(self.seconds_per_game >= 0, "Evaluation time limit must be zero or positive")
        require(0 <= self.opening_seed <= 2**64 - 32 * self.pairs, "Invalid evaluation seed range")


def play(cli, white, black, seed, plies, seconds, exploration, moves=(), *, profile_timing=False, progress_every=0):
    command = [str(cli), "self-play", "--model", str(white), "--seed", str(seed), "--max-plies", str(plies),
               "--seconds", str(seconds), "--exploration-percent", str(exploration),
               "--dead-check", DEAD_CHECK]
    if black is not None:
        command.extend(["--black-model", str(black)])
    if profile_timing:
        command.append("--profile-timing")
    if progress_every:
        command.extend(["--progress-every", str(progress_every)])
    if moves:
        command.extend(["--moves", *moves])
    if not progress_every:
        return json.loads(subprocess.check_output(command, text=True, encoding="utf-8"))

    # Keep the final JSON separate while draining diagnostics live. A file lets
    # the engine write a long report without blocking on an unread stdout pipe.
    with TemporaryFile(mode="w+", encoding="utf-8") as report:
        with subprocess.Popen(command, stdout=report, stderr=subprocess.PIPE, text=True, encoding="utf-8") as match:
            for line in match.stderr:
                destination = sys.stdout if line.startswith("Self-play progress: ") else sys.stderr
                print(line, end="", file=destination, flush=True)
            exit_code = match.wait()
        if exit_code:
            raise subprocess.CalledProcessError(exit_code, command)
        report.seek(0)
        return json.load(report)


def starting_position(cli, moves):
    command = [str(cli), "status", "--position-key", "--dead-check", DEAD_CHECK, "--moves", *moves]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=False)
    require(result.returncode in (0, 2), "Generated evaluation opening could not be replayed")
    fields = dict(line.split("=", 1) for line in result.stdout.splitlines())
    if result.returncode == 0 and fields.get("status") == "ongoing":
        return fields["position_key"], fields["fen"]
    return None


def choose_openings(cli, baseline, options, training_seeds, training_positions):
    openings, used_positions = [], set(training_positions)
    for offset in range(32 * options.pairs):
        seed = options.opening_seed + offset
        if seed in training_seeds:
            continue
        opening = play(cli, baseline, None, seed, options.opening_plies, options.seconds_per_game, 100)
        moves = [move["uci"] for move in opening["moves"]]
        if len(moves) != options.opening_plies or opening["termination"] != "ply_limit":
            continue
        position = starting_position(cli, moves)
        if position is None:
            continue
        key, fen = position
        if key in used_positions:
            continue
        used_positions.add(key)
        openings.append({"seed": str(seed), "moves": moves, "position_key": key, "fen": fen})
        if len(openings) == options.pairs:
            return openings
    raise ValueError("Could not generate enough separate evaluation positions in the configured seed range")


def candidate_score(result, color):
    if result is None:
        return None
    if result == "1/2-1/2":
        return 0.5
    return float((result == "1-0") == (color == "white"))


def play_match(cli, run_id, ordinal, opening, candidate_color, players, options):
    started_at = datetime.now(timezone.utc).isoformat()
    started = time.perf_counter()
    white, black = (players[color][0] for color in ("white", "black"))
    result = play(cli, white, black, int(opening["seed"]), options.max_plies, options.seconds_per_game, 0,
                  opening["moves"])
    moves = [{"uci": move} for move in opening["moves"]] + result["moves"]
    game = {**result, "type": "game", "schema_version": 1, "partition": "evaluation_internal",
            "game_id": f"{run_id}:{ordinal}:0", "run_id": run_id, "ordinal": ordinal, "attempt": 0,
            "initial_fen": INITIAL_FEN, "seed": opening["seed"], "moves": moves, "ply_count": len(moves),
            "started_at": started_at, "ended_at": datetime.now(timezone.utc).isoformat(),
            "dead_check": DEAD_CHECK, "witness_retry_budget": 0,
            "players": {color: {"model_id": model_id, "search": {"algorithm": "alphabeta", "depth": SEARCH_DEPTH}}
                        for color, (_, model_id) in players.items()},
            "candidate_color": candidate_color, "seconds": round(time.perf_counter() - started, 3)}
    return game


def paired_summary(pairs):
    played = [game["candidate_score"] for pair in pairs for game in pair["games"]
              if game["candidate_score"] is not None]
    scores = [pair["score"] for pair in pairs if pair["score"] is not None]
    mean = sum(scores) / len(scores) if scores else None
    lower = None
    if scores and len(scores) == len(pairs):
        # Hoeffding's one-sided bound treats each complete color pair as one sample in [0, 1].
        lower = max(0.0, mean - math.sqrt(math.log(1 / (1 - CONFIDENCE)) / (2 * len(scores))))
    detected = lower is not None and lower > 0.5
    reason = "lower_bound_exceeds_half" if detected else "incomplete_pairs" if lower is None else "insufficient_evidence"
    return {"planned_pairs": len(pairs), "completed_pairs": len(scores), "completed_games": len(played),
            "wins": played.count(1.0), "draws": played.count(0.5), "losses": played.count(0.0),
            "paired_score": mean, "confidence": CONFIDENCE, "confidence_method": "one_sided_hoeffding",
            "lower_confidence_bound": lower, "decision": "learning_detected" if detected else "inconclusive",
            "reason": reason}


def evaluate(cli, source_commit, run_id, baseline, candidate, options, training_seeds, training_positions):
    """Return the compact report and the full game records, in ordinal order."""
    options.validate()
    if options.pairs < 6:
        print(f"Warning: {options.pairs} pairs can never reach learning_detected; at least 6 are required", flush=True)
    openings = choose_openings(cli, baseline[0], options, training_seeds, training_positions)
    jobs = [(2 * index + side + 1, opening, color) for index, opening in enumerate(openings)
            for side, color in enumerate(("white", "black"))]

    def run(job):
        ordinal, opening, candidate_color = job
        players = ({"white": candidate, "black": baseline} if candidate_color == "white"
                   else {"white": baseline, "black": candidate})
        game = play_match(cli, run_id, ordinal, opening, candidate_color, players, options)
        game["engine_commit"] = source_commit
        validate_game(game)
        game["candidate_score"] = candidate_score(game["result"], candidate_color)
        print(f"Evaluation game {ordinal}/{len(jobs)} (candidate {candidate_color}) ended at "
              f"{game['ply_count']} plies: {game['termination']} ({game['result'] or 'no score'})", flush=True)
        return game

    with ThreadPoolExecutor(max_workers=options.jobs) as pool:
        records = list(pool.map(run, jobs))
    pairs = []
    for index, opening in enumerate(openings):
        games = records[2 * index:2 * index + 2]
        scores = [game["candidate_score"] for game in games]
        # The published report stays small; moves are kept in the full game file.
        compact = [{key: game[key] for key in ("ordinal", "candidate_color", "candidate_score", "result",
                                               "status", "termination", "ply_count", "seconds")} for game in games]
        pairs.append({"pair": index + 1, "opening": {key: opening[key] for key in ("seed", "moves", "fen")},
                      "games": compact,
                      "score": sum(scores) / 2 if all(score is not None for score in scores) else None})
    report = {"type": "pilot_evaluation", "schema_version": 2, "partition": "evaluation_internal",
              "run_id": run_id, "engine_commit": source_commit, "baseline_model_id": baseline[1],
              "candidate_model_id": candidate[1], "settings": {**asdict(options),
                  "opening_seed": str(options.opening_seed), "search_depth": SEARCH_DEPTH, "dead_check": DEAD_CHECK,
                  "opening_exploration_percent": 100, "match_exploration_percent": 0,
                  "time_limit_enabled": options.seconds_per_game > 0},
              "pairs": pairs, "summary": paired_summary(pairs)}
    return report, b"".join(json_bytes(game) for game in records)
