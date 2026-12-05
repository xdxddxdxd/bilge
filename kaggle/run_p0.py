"""One Kaggle run: build, test, generate self-play, train, evaluate and report."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from archive import json_bytes, require
from bulk_selfplay import BulkOptions, generate
from github_storage import GitHub, kaggle_secret
from run_acceptance import source_commit, verify_source


def run_streamed(command, log):
    """Show output live and keep its tail for a failure report."""
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    for line in process.stdout:
        print(line, end="", flush=True)
        log.append(line)
        del log[:-60]
    require(process.wait() == 0, f"Command failed with exit code {process.returncode}: {Path(command[0]).name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-repo", default="xdxddxdxd/bilge-archive")
    parser.add_argument("--workspace", type=Path, default=Path("/kaggle/working"))
    parser.add_argument("--games", type=int, default=BulkOptions.games)
    parser.add_argument("--base-seed", type=int, default=BulkOptions.base_seed)
    parser.add_argument("--shard-size", type=int, default=BulkOptions.shard_size)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--rate", type=float, default=0.01)
    parser.add_argument("--eval-pairs", type=int, default=200)
    args = parser.parse_args()
    options = BulkOptions(args.games, args.base_seed, args.shard_size)
    options.validate()

    token = kaggle_secret("BILGE_ARCHIVE_TOKEN") or kaggle_secret("GITHUB_TOKEN") or os.environ.get("BILGE_ARCHIVE_TOKEN")
    require(token, "Attach BILGE_ARCHIVE_TOKEN or GITHUB_TOKEN with Contents write access to the archive")
    client = GitHub(args.archive_repo, token)
    details = client.json("")
    require(details.get("visibility") == "private", "The archive repository must be private")
    branch = details["default_branch"]

    source = Path(__file__).resolve().parents[1]
    commit = source_commit(source)
    verify_source(source, commit)
    jobs = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    build = args.workspace / f"engine-build-p0-{commit[:12]}"
    run_id = str(uuid4())
    status = {"type": "p0_run", "schema_version": 1, "run_id": run_id, "engine_commit": commit,
              "status": "failed", "stage": "build"}
    log = []
    try:
        run_streamed(["cmake", "-S", str(source), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release"], log)
        run_streamed(["cmake", "--build", str(build), "--parallel", str(jobs)], log)
        status["stage"] = "tests"
        run_streamed(["ctest", "--test-dir", str(build), "--no-tests=error", "--output-on-failure",
                      "-L", "quick|search|model|self_play"], log)
        cli = build / "chess_cli"
        for tests in ("self_play_archive_tests.py", "phase5_pilot_tests.py", "p0_tests.py"):
            run_streamed([sys.executable, "-B", str(source / "tests" / tests), str(cli)], log)
        status["stage"] = "self_play"
        generation = generate(cli, client, branch, commit, args.workspace / "p0-selfplay", options, jobs)
        status["generation"] = generation
        status["stage"] = "training_and_evaluation"
        output = args.workspace / f"phase5-{run_id[:12]}"
        status["phase5_output"] = output.name
        run_streamed([sys.executable, "-B", str(source / "kaggle" / "run_phase5.py"),
                      "--archive-repo", args.archive_repo, "--archive-commit", generation["archive_commit"],
                      "--series", generation["series"], "--output", str(output), "--cli", str(cli),
                      "--epochs", str(args.epochs), "--rate", str(args.rate),
                      "--eval-pairs", str(args.eval_pairs), "--github"], log)
        status["status"], status["stage"] = "passed", "done"
    except Exception as error:
        status["error"] = str(error)
        status["log_tail"] = "".join(log)[-8000:]
        raise
    finally:
        path = f"reports/kaggle/p0/{run_id}.json"
        client.write_file_once(path, "test-results", json_bytes(status), f"Record P0 run {run_id}")
        print(f"P0 status https://github.com/{client.repository}/blob/test-results/{path}", flush=True)


if __name__ == "__main__":
    main()
