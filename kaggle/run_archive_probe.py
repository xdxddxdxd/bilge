"""Exercise archive staging, retries and recovery with two synthetic jobs."""

import argparse
from copy import deepcopy
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from archive import (
    INITIAL_FEN, attach_shard, decode_shard, encode_shard, next_attempt, publish_shard,
    require, restore_games,
)
from github_storage import GitHubError
from private_archive_probe import exercise_private_archive
from run_phase1 import run_logged, verify_results, write_line
from self_play_pilot import run_endgame
from self_play_session import BatchProfile, run_batch


RUN_ID = "2b524dbb-443d-4de8-8ca4-11e131c45182"
MATE = ("f2f3", "e7e5", "g2g4", "d8h4")


def sample_game(commit, ordinal, attempt, *, complete):
    moves = MATE if complete else MATE[:2]
    return {
        "type": "game", "schema_version": 1, "run_id": RUN_ID,
        "game_id": f"{RUN_ID}:{ordinal}:{attempt}", "ordinal": ordinal, "attempt": attempt,
        "partition": "evaluation_internal", "synthetic": True, "engine_commit": commit,
        "started_at": "2026-12-02T08:00:00Z", "ended_at": "2026-12-02T08:00:01Z",
        "initial_fen": INITIAL_FEN, "seed": "1",
        "players": {color: {"model_id": "archive-probe", "search": {"algorithm": "alphabeta", "depth": 3}}
                    for color in ("white", "black")},
        "moves": [{"uci": move} for move in moves], "ply_count": len(moves),
        "status": "complete" if complete else "interrupted", "result": "0-1" if complete else None,
        "termination": "checkmate" if complete else "session_interrupted",
    }


def check_replay(cli, record):
    command = [str(cli), "status", "--fen", record["initial_fen"], "--verify-history"]
    if record["moves"]:
        command.extend(["--moves", *(move["uci"] for move in record["moves"])])
    output = subprocess.check_output(command, text=True, encoding="utf-8")
    actual = dict(line.split("=", 1) for line in output.splitlines())
    if record["status"] == "complete":
        require(actual["status"] == "checkmate" and actual.get("winner") == "black", "synthetic mate did not replay")
    else:
        require(actual["status"] == "ongoing", "interrupted game must replay to an ongoing position")


def expect_rejection(action, message):
    try:
        action()
    except (ValueError, OSError, EOFError):
        return
    raise ValueError(message)


def exercise_archive(report, cli, commit, root):
    complete = sample_game(commit, 1, 0, complete=True)
    interrupted = sample_game(commit, 2, 0, complete=False)
    shard = encode_shard([complete, interrupted])
    require(encode_shard([complete, interrupted]) == shard, "retry changed the shard identity")
    for record in (complete, interrupted):
        check_replay(cli, record)

    directory = root / "archive"
    attach_shard(directory, shard)
    require(restore_games(directory, RUN_ID) == [], "an attachment without a manifest was restored")
    publish_shard(directory, shard)
    publish_shard(directory, shard)
    require(len(list((directory / "assets").iterdir())) == 1, "retry duplicated an attachment")
    require(len(list((directory / "manifests").iterdir())) == 1, "retry duplicated a manifest")
    recovered = restore_games(directory, RUN_ID)
    require(len(recovered) == 2 and next_attempt(recovered, 1) is None and next_attempt(recovered, 2) == 1,
            "interrupted job did not resume with a fresh attempt")
    require(next_attempt(recovered, 3) == 0, "a new job must start at attempt zero")
    require(next(record for record in recovered if record["status"] == "interrupted")["result"] is None,
            "an interrupted record must remain resultless")
    write_line(report, "Kesinti ve tekrar deneme geçti. Tamamlanan iş atlandı; yarım kalan iş yeni deneme aldı.\n")

    retried = sample_game(commit, 2, 1, complete=True)
    recovered_shard = encode_shard([retried, complete])
    publish_shard(directory, recovered_shard)
    recovered = restore_games(directory, RUN_ID)
    require(len(recovered) == 3 and next_attempt(recovered, 2) is None, "recovery duplicated a completed record")
    for record in recovered:
        check_replay(cli, record)
    write_line(report, "Geri yüklenen üç kayıt tekrar oynatıldı. Yinelenen tamamlanmış kayıt oluşmadı.\n")

    invalid = deepcopy(interrupted)
    invalid["result"] = "0-1"
    expect_rejection(lambda: encode_shard([invalid]), "unfinished game with result was accepted")
    invalid["result"] = None
    invalid["schema_version"] = 2
    expect_rejection(lambda: encode_shard([invalid]), "unsupported game version was accepted")
    expect_rejection(lambda: decode_shard(shard.data[:-1], shard.metadata), "truncated shard was accepted")
    corrupt = bytearray(shard.data)
    corrupt[-1] ^= 1
    (directory / "assets" / shard.name).write_bytes(corrupt)
    expect_rejection(lambda: restore_games(directory, RUN_ID), "corrupt archive was restored")
    expect_rejection(lambda: publish_shard(directory, shard), "retry overwrote a corrupt attachment")

    conflicting = root / "conflicting"
    publish_shard(conflicting, shard)
    publish_shard(conflicting, encode_shard([sample_game(commit, 1, 1, complete=True)]))
    expect_rejection(lambda: restore_games(conflicting, RUN_ID), "two completed attempts were accepted")
    write_line(report, "Geçersiz şema, yarım parça, SHA-256 uyuşmazlığı ve sonuç çakışması reddedildi.\n")
    return (shard, recovered_shard)


def pilot_engine_commit(source, commit, requested, *, repair=False):
    if requested is None:
        require(not repair, "onarım için serinin ilk motor commit'i gerekli")
        return commit
    require(re.fullmatch(r"[0-9a-f]{40}", requested), "pilot için tam motor commit'i gerekli")
    engine_paths = ["CMakeLists.txt", "src", "include", "kaggle/self_play_pilot.py"]
    compare_paths = [*engine_paths, ":(exclude)src/game.cpp"] if repair else engine_paths
    git = ["git", "-C", str(source), "diff", "--quiet"]
    for revisions, paths in (([requested, commit], compare_paths), ([commit], engine_paths)):
        result = subprocess.run([*git, *revisions, "--", *paths], check=False)
        require(result.returncode == 0, "pilot motor commit'i alınamadı veya motor kaynakları mevcut sürümden farklı")
    return requested


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, help="Use an existing chess_cli for a quick local probe")
    parser.add_argument("--archive-repo", help="Private owner/repository for the synthetic GitHub archive probe")
    parser.add_argument("--pilot", action="store_true", help="Continue self-play automatically after the archive probe")
    parser.add_argument("--pilot-games", type=int, default=BatchProfile.games)
    parser.add_argument("--pilot-base-seed", type=int, default=BatchProfile.base_seed)
    parser.add_argument("--pilot-plies", type=int, default=BatchProfile.segment_plies)
    parser.add_argument("--pilot-seconds", type=int, default=BatchProfile.segment_seconds)
    parser.add_argument("--pilot-segments", type=int, default=1, help="Maximum new checkpoints per game in this run")
    parser.add_argument("--pilot-until-complete", action="store_true", help="Continue each game until it ends or stalls")
    parser.add_argument("--pilot-engine-commit", help="Resume a series if its motor sources match this checkout")
    parser.add_argument("--pilot-repair-game", type=int, help="Resume one archived game with the updated rule engine")
    args = parser.parse_args()
    if args.pilot and not args.archive_repo:
        parser.error("--pilot requires a private --archive-repo")
    if args.pilot and args.cli:
        parser.error("the pilot needs a Kaggle build with the full rule suite")
    if args.pilot_repair_game is not None and not args.pilot:
        parser.error("--pilot-repair-game requires --pilot")
    profile = BatchProfile(args.pilot_games, args.pilot_base_seed, args.pilot_plies, args.pilot_seconds)
    if args.pilot:
        try:
            profile.validate()
            require(args.pilot_segments > 0, "koşu başına parça sayısı pozitif olmalı")
            require(args.pilot_repair_game is None or 1 <= args.pilot_repair_game <= profile.games,
                    "onarım maç numarası seride yok")
        except ValueError as error:
            parser.error(str(error))
    source = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    try:
        repair = args.pilot_repair_game is not None
        engine_commit = pilot_engine_commit(source, commit, args.pilot_engine_commit, repair=repair) if args.pilot else commit
        require(not repair or engine_commit != commit, "onarım için yeni bir motor sürümü gerekli")
    except ValueError as error:
        parser.error(str(error))
    workspace = source.parent
    build = workspace / f"engine-build-archive-{commit[:12]}"
    if args.cli and not args.archive_repo:
        with tempfile.TemporaryDirectory() as directory, open(os.devnull, "w", encoding="utf-8") as report:
            exercise_archive(report, args.cli.resolve(), commit, Path(directory))
            run_logged(report, [sys.executable, "-B", str(source / "tests/self_play_archive_tests.py"),
                                str(args.cli.resolve())])
            print("Aşama 4 yerel sentetik arşiv denemesi geçti.")
        return 0

    report_path = workspace / f"archive-probe-{commit[:12]}.log"
    print(f"Aşama 4 arşiv denemesi raporu: {report_path}", flush=True)
    with report_path.open("w", encoding="utf-8") as report:
        write_line(report, f"Doğrulanan Git kaynağı {commit}\n")
        try:
            cli = args.cli.resolve() if args.cli else build / "chess_cli"
            if not args.cli:
                extended = "ON" if args.pilot else "OFF"
                run_logged(report, [
                    "cmake", "-S", str(source), "-B", str(build),
                    "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=ON", f"-DCHESS_EXTENDED_TESTS={extended}",
                ])
                jobs = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
                targets = ["chess_cli", "chess_self_play_tests"]
                if args.pilot:
                    targets.extend(["chess_tests", "chess_knight_endgames", "chess_dead_position_batch",
                                    "chess_search_tests", "chess_model_tests"])
                run_logged(report, [
                    "cmake", "--build", str(build), "--parallel", str(jobs),
                    "--target", *targets,
                ])
                ctest = ["ctest", "--test-dir", str(build), "--no-tests=error", "--verbose", "-L"]
                if args.pilot:
                    verify_results(run_logged(report, [*ctest, "^(quick|extended)$"]))
                    run_logged(report, [*ctest, "^(search|model)$"])
                run_logged(report, [*ctest, "^self_play$"])
            run_logged(report, [sys.executable, "-B", str(source / "tests/self_play_archive_tests.py"), str(cli)])
            with tempfile.TemporaryDirectory(dir=workspace) as directory:
                root = Path(directory)
                shards = exercise_archive(report, cli, commit, root)
                write_line(report, "Aşama 4 yerel sentetik arşiv denemesi geçti.\n")
                if args.archive_repo:
                    client, branch = exercise_private_archive(report, args.archive_repo, commit, root, shards,
                                                               lambda record: check_replay(cli, record))
                    if args.pilot:
                        run_endgame(report, client, branch, cli, commit, root)
                        segment_limit = None if args.pilot_until_complete else args.pilot_segments
                        repair_job = (args.pilot_repair_game, commit) if repair else None
                        run_batch(report, client, branch, cli, engine_commit, root, profile, segment_limit,
                                  repair=repair_job)
        except (ValueError, OSError, EOFError, subprocess.CalledProcessError, GitHubError) as error:
            write_line(report, f"Aşama 4 arşiv denemesi tamamlanmadı: {error}\n")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
