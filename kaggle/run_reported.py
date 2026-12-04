"""Run a Kaggle test suite and publish its structured summary."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from uuid import uuid4

from archive import DRAW_TERMINATIONS, json_bytes, publish_bytes
from github_storage import GitHub, GitHubError, kaggle_secret
from run_acceptance import source_commit, verify_source
from run_phase1 import run_logged
from self_play_pilot import RULE_TIMING_FIELDS, TIMING_FIELDS
from self_play_session import BatchProfile


SCRIPTS = {
    "acceptance": "run_acceptance.py", "rules": "run_phase1.py", "search": "run_phase2.py",
    "model": "run_phase3.py", "archive": "run_archive_probe.py",
}
REPORT_REPO = "xdxddxdxd/bilge"
REPORT_BRANCH = "test-results"


def commands_for(source, suite, archive_repo, pilot, pilot_args=()):
    if suite in SCRIPTS:
        command = [sys.executable, "-B", str(source / "kaggle" / SCRIPTS[suite])]
        if archive_repo:
            command.extend(["--archive-repo", archive_repo])
        if pilot:
            command.extend(["--pilot", *pilot_args])
        return [command]
    build = source.parent / "engine-build"
    jobs = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    return [
        ["cmake", "-S", str(source), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release",
         "-DBUILD_TESTING=ON", "-DCHESS_EXTENDED_TESTS=OFF"],
        ["cmake", "--build", str(build), "--parallel", str(jobs)],
        ["ctest", "--test-dir", str(build), "--no-tests=error", "--output-on-failure", "-L", "^quick$"],
        [str(build / "chess_cli"), "perft", "4"],
    ]


def collect_metrics(output):
    results = re.findall(r"tests passed, (\d+) tests failed out of (\d+)", output)
    metrics = {}
    if results:
        metrics["ctest_total"] = sum(int(total) for _, total in results)
        metrics["ctest_failed"] = sum(int(failed) for failed, _ in results)
    nonpassing = re.findall(r"(?m)^\s*\d+/\d+ Test\s+#\d+: (chess_[a-z0-9_]+)[^\n]*(?:Failed|Skipped|Not Run)", output)
    if nonpassing:
        metrics["ctest_nonpassing"] = sorted(set(nonpassing))
    for key in ("positions_checked", "legal_moves_compared", "child_states_and_undos_checked"):
        match = re.search(rf'"{key}": (\d+)', output)
        if match:
            metrics[key] = int(match[1])
    digest = re.search(r"(?m)^SHA-256 ([0-9a-f]{64})$", output)
    if digest:
        metrics["model_sha256"] = digest[1]
    terminations = DRAW_TERMINATIONS | {"checkmate", "ply_limit", "time_limit", "rule_undetermined"}
    pilots = re.findall(r"(?m)^Bilge self-play (pilot|endgame): status=(complete|aborted|interrupted) "
                        r"plies=(\d+) reused=(yes|no)(?: seconds=(\d+\.\d+))?(?: termination=([a-z_]+))?$", output)
    for name, status, plies, reused, seconds, termination in pilots:
        metrics[f"{name}_status"] = status
        metrics[f"{name}_plies"] = int(plies)
        metrics[f"{name}_reused"] = reused == "yes"
        if seconds:
            metrics[f"{name}_seconds"] = float(seconds)
        if name == "pilot" and not termination:
            earlier = re.search(r"(?m)^Self-play pilot kaydı özel arşivden doğrulandı: ([a-z_]+)\.$", output)
            termination = earlier[1] if earlier else ""
        if termination in terminations:
            metrics[f"{name}_termination"] = termination
    turns = re.findall(r"(?m)^Bilge self-play pilot timing: turn=(\d+) played=(yes|no) "
                       r"elapsed_ns=(\d+) search_ns=(\d+) rules_ns=(\d+) model_ns=(\d+)"
                       r"(?: legality_ns=(\d+) repetition_ns=(\d+) dead_position_ns=(\d+) rule_cache_hits=(\d+))?$",
                       output)
    if turns:
        fields = TIMING_FIELDS + RULE_TIMING_FIELDS
        rows = []
        for turn, played, *samples in turns:
            row = {field: int(sample) for field, sample in zip(fields, samples) if sample}
            rows.append(dict(row, turn=int(turn), played=played == "yes"))
        metrics["pilot_timing"] = {
            "turns": rows,
            "totals": {field: sum(row.get(field, 0) for row in rows) for field in fields
                       if any(field in row for row in rows)},
        }
    resume = re.search(r"(?m)^Bilge self-play resume: from_ply=(\d+) added_plies=(\d+) checkpoint=(\d+)$", output)
    if resume:
        metrics.update(pilot_resumed_from_ply=int(resume[1]), pilot_added_plies=int(resume[2]),
                       pilot_checkpoint=int(resume[3]))
    session = re.search(r"(?m)^Bilge self-play session: segments=(\d+) "
                        r"stop=(complete|rule_undetermined|no_progress) result=(1-0|0-1|1/2-1/2|none)$", output)
    if session:
        metrics.update(pilot_segments=int(session[1]), pilot_session_stop=session[2],
                       pilot_result=None if session[3] == "none" else session[3])
    games = re.findall(r"(?m)^Bilge self-play game (\{.*\})$", output)
    if games:
        metrics["self_play_games"] = [json.loads(game) for game in games]
    batch = re.search(r"(?m)^Bilge self-play batch (\{.*\})$", output)
    if batch:
        metrics["self_play_batch"] = json.loads(batch[1])
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=(*SCRIPTS, "quick"))
    parser.add_argument("--github", action="store_true", help="Publish the sanitized report to the test-results branch")
    parser.add_argument("--archive-repo", help="Explicit private repository for the archive probe")
    parser.add_argument("--no-pilot", action="store_true", help="Only verify the archive without running the self-play pilot")
    parser.add_argument("--pilot-games", type=int, default=BatchProfile.games)
    parser.add_argument("--pilot-base-seed", type=int, default=BatchProfile.base_seed)
    parser.add_argument("--pilot-plies", type=int, default=BatchProfile.segment_plies)
    parser.add_argument("--pilot-seconds", type=int, default=BatchProfile.segment_seconds)
    parser.add_argument("--pilot-segments", type=int, default=1)
    parser.add_argument("--pilot-until-complete", action="store_true")
    parser.add_argument("--pilot-engine-commit")
    parser.add_argument("--pilot-repair-game", type=int)
    args = parser.parse_args()
    if args.archive_repo and args.suite != "archive":
        parser.error("--archive-repo is only available for the archive suite")
    pilot = bool(args.archive_repo) and not args.no_pilot
    pilot_args = ["--pilot-games", str(args.pilot_games), "--pilot-base-seed", str(args.pilot_base_seed),
                  "--pilot-plies", str(args.pilot_plies), "--pilot-seconds", str(args.pilot_seconds),
                  "--pilot-segments", str(args.pilot_segments)]
    if args.pilot_until_complete:
        pilot_args.append("--pilot-until-complete")
    if args.pilot_engine_commit is not None:
        pilot_args.extend(["--pilot-engine-commit", args.pilot_engine_commit])
    if args.pilot_repair_game is not None:
        pilot_args.extend(["--pilot-repair-game", str(args.pilot_repair_game)])

    source = Path(__file__).resolve().parents[1]
    commit = source_commit(source)
    run_id = uuid4().hex
    started_at = datetime.now(timezone.utc)
    started = time.perf_counter()
    title = f"{args.suite}-{commit[:12]}-{run_id}"
    local_log = source.parent / f"test-{title}.log"
    output = []
    exit_code = 0
    with local_log.open("w", encoding="utf-8") as log:
        try:
            verify_source(source, commit)
            for command in commands_for(source, args.suite, args.archive_repo, pilot, pilot_args):
                output.append(run_logged(log, command))
            verify_source(source, commit)
        except subprocess.CalledProcessError as error:
            exit_code = error.returncode
            if error.output:
                output.append(error.output)
        except (OSError, ValueError) as error:
            print(f"Test koşusu durdu: {error}", flush=True)
            exit_code = 1

    summary = {
        "schema_version": 1, "source_commit": commit, "suite": args.suite, "run_id": run_id,
        "started_at": started_at.isoformat(), "duration_seconds": round(time.perf_counter() - started, 2),
        "status": "passed" if exit_code == 0 else "failed", "exit_code": exit_code,
        "metrics": collect_metrics("".join(output)),
    }
    if args.suite == "archive":
        summary["archive_probe"] = "private_github" if args.archive_repo else "local_simulation"
    content = json_bytes(summary)
    path = source.parent / f"test-{title}.json"
    publish_bytes(path, content)
    print(f"Kaggle test özeti {path}", flush=True)

    if args.github:
        token = kaggle_secret("BILGE_REPORT_TOKEN") or kaggle_secret("GITHUB_TOKEN")
        if not token:
            print("GitHub raporu bekliyor. Yazma izinli GITHUB_TOKEN veya BILGE_REPORT_TOKEN anahtarını bağla.", flush=True)
            return exit_code
        remote = f"reports/kaggle/{title}.json"
        try:
            GitHub(REPORT_REPO, token).write_file_once(remote, REPORT_BRANCH, content, f"Record Kaggle {args.suite} test")
        except (GitHubError, ValueError, OSError) as error:
            print(f"GitHub raporu gönderilemedi: {error}", flush=True)
            return exit_code or 1
        print(f"GitHub test raporu https://github.com/{REPORT_REPO}/blob/{REPORT_BRANCH}/{remote}", flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
