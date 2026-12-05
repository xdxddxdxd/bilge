"""Train and evaluate one Bilge candidate from a frozen archive snapshot."""

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import math
import os
from pathlib import Path
import platform
import subprocess
import time
from uuid import UUID, uuid4

from archive import json_bytes, publish_bytes, require
from github_storage import GitHub, GitHubError, kaggle_secret
from pilot_dataset import archive_model, check_archive, dataset_manifest, export_games, load_dataset
from pilot_evaluation import EvaluationOptions, evaluate
from run_acceptance import source_commit, verify_source


BASELINE_ARCHITECTURE = {"format": "BILGEWDL-v1", "input_size": 838, "hidden_size": 16,
                         "hidden_activation": "tanh", "output": "softmax_wdl"}
REPORT_BRANCH = "test-results"
REPORT_FILES = ("dataset.json", "training.json", "evaluation.json", "model.json")
# The GitHub contents API cannot read back files larger than 1 MB.
MAX_LISTED_GAMES = 1_500


def write_manifest(output, name, manifest):
    data = json_bytes(manifest)
    publish_bytes(output / name, data)
    return {"path": name, "sha256": hashlib.sha256(data).hexdigest()}


def publish_reports(client, output, run_id):
    require(str(UUID(run_id)) == run_id, "Invalid Phase 5 run ID")
    require(client.json("").get("visibility") == "private", "Phase 5 report repository must be private")
    directory = f"reports/kaggle/phase5/{run_id}"
    reports = {name: (output / name).read_bytes() for name in REPORT_FILES}
    for name, data in reports.items():
        client.write_file_once(f"{directory}/{name}", REPORT_BRANCH, data, f"Record Phase 5 {name} for {run_id}")
    print(f"GitHub pilot reports https://github.com/{client.repository}/tree/{REPORT_BRANCH}/{directory}", flush=True)


def train(cli, baseline, dataset, candidate, epochs, rate, seed, *, compare_recipes=False):
    command = [str(cli), "model", "train", str(baseline), str(dataset), str(candidate), str(epochs), str(rate), str(seed)]
    if compare_recipes:
        command.append("--compare-recipes")
    output = subprocess.check_output(command, text=True, encoding="utf-8")
    scalars, losses, positions, folds = {}, [], set(), []
    for line in output.splitlines():
        key, value = line.split("=", 1)
        if key == "epoch_loss":
            losses.append(float(value))
        elif key == "position_key":
            positions.add(value)
        elif key == "recipe":
            scalars[key] = value
        elif key == "validation_fold":
            fold, games, examples, baseline_loss, uniform_loss, balanced_loss = value.split(",")
            folds.append({"fold": int(fold), "games": int(games), "examples": int(examples),
                          "frozen_baseline_loss": float(baseline_loss), "uniform_loss": float(uniform_loss),
                          "game_balanced_color_flip_loss": float(balanced_loss)})
        else:
            scalars[key] = int(value)
    require(len(losses) == epochs and all(math.isfinite(loss) and loss >= 0 for loss in losses),
            "Invalid epoch losses reported by C++ training")
    updates = scalars.get("updates_per_epoch", scalars["examples"])
    require(scalars["training_steps"] == updates * epochs and positions,
            "Invalid training step or position count")
    if compare_recipes:
        recipe = scalars["recipe"]
        require(recipe in {"uniform", "game_balanced_color_flip"} and
                updates == scalars["examples"] * (2 if recipe == "game_balanced_color_flip" else 1),
                "Invalid recipe or update count")
        require(0 < scalars["unique_archive_positions"] <= len(positions), "Invalid archive position count")
        validation = {"method": "game_grouped_cross_entropy", "folds": folds,
                      "selection": "held_out_game_loss" if len(folds) >= 2 else "insufficient_validation"}
        if folds:
            games = sum(fold["games"] for fold in folds)
            loss_keys = ("frozen_baseline_loss", "uniform_loss", "game_balanced_color_flip_loss")
            require(all(fold["games"] > 0 and fold["examples"] >= fold["games"] and
                        all(math.isfinite(fold[key]) and fold[key] >= 0 for key in loss_keys) for fold in folds),
                    "Invalid held-out game losses")
            validation.update({key: sum(fold[key] * fold["games"] for fold in folds) / games for key in loss_keys})
        scalars["validation"] = validation
    return {**scalars, "unique_positions": len(positions), "epoch_losses": losses}, positions


def build_cli(source, workspace, commit, jobs):
    build = workspace / f"engine-build-phase5-{commit[:12]}"
    subprocess.run(["cmake", "-S", str(source), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release",
                    "-DBUILD_TESTING=OFF"], check=True)
    subprocess.run(["cmake", "--build", str(build), "--parallel", str(jobs), "--target", "chess_cli"], check=True)
    return build / ("chess_cli.exe" if os.name == "nt" else "chess_cli")


def run_pilot(cli, source, output, run_id, client, args):
    check_archive(client, args.archive_commit)
    commit = source_commit(source)
    source_changes = subprocess.check_output(["git", "-C", str(source), "status", "--porcelain", "--",
                                              "CMakeLists.txt", "src", "include", "kaggle"], text=True)
    jobs = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    cli = cli or build_cli(source, output.parent, commit, jobs)
    dataset = load_dataset(client, args.archive_commit, args.series)
    baseline_info, baseline_bytes = archive_model(client, args.archive_commit, args.baseline_series or args.series[0])
    baseline, candidate = output / "baseline.bwdl", output / "candidate.bwdl"
    publish_bytes(baseline, baseline_bytes)
    export = export_games(dataset)
    dataset_file = output / "training-games.tsv"
    publish_bytes(dataset_file, export)
    listing = dataset_manifest(client, args.archive_commit, args.series, dataset, export)
    if len(listing["games"]) > MAX_LISTED_GAMES:
        data = gzip.compress(b"".join(json_bytes(game) for game in listing.pop("games")), mtime=0)
        publish_bytes(output / "dataset-games.jsonl.gz", data)
        listing["games_file"] = {"path": "dataset-games.jsonl.gz", "sha256": hashlib.sha256(data).hexdigest()}
    dataset_ref = write_manifest(output, "dataset.json", listing)
    print(f"Training on {len(dataset.games)} archived games", flush=True)
    started_at = datetime.now(timezone.utc).isoformat()
    started = time.perf_counter()
    stats, training_positions = train(cli, baseline, dataset_file, candidate, args.epochs, args.rate, args.shuffle_seed,
                                      compare_recipes=True)
    require(stats["games"] == len(dataset.games)
            and stats["examples"] == sum(game["ply_count"] for game in dataset.games)
            and stats["examples"] == sum(stats[key] for key in ("win_examples", "draw_examples", "loss_examples")),
            "C++ training counts do not match the frozen dataset")
    candidate_sha = hashlib.sha256(candidate.read_bytes()).hexdigest()
    require(candidate_sha != baseline_info["sha256"], "Candidate must have a different checkpoint from the baseline")
    validation = stats["validation"]
    print(f"Training recipe {stats['recipe']} · {len(validation['folds'])} held-out folds", flush=True)
    if validation["folds"]:
        print(f"Held-out loss · frozen {validation['frozen_baseline_loss']:.4f} · "
              f"uniform {validation['uniform_loss']:.4f} · "
              f"game-balanced {validation['game_balanced_color_flip_loss']:.4f}", flush=True)
    candidate_id = f"wdl-v1-sha256-{candidate_sha}"
    training = {"type": "pilot_training", "schema_version": 1, "run_id": run_id, "engine_commit": commit,
                "engine_sha256": hashlib.sha256(cli.read_bytes()).hexdigest(), "source_worktree_dirty": bool(source_changes.strip()),
                "dataset": dataset_ref,
                "baseline_model_id": baseline_info["model_id"], "candidate_model_id": candidate_id,
                "candidate": {"path": candidate.name, "sha256": candidate_sha}, "architecture": BASELINE_ARCHITECTURE,
                "hardware": {"platform": platform.platform(), "machine": platform.machine(), "available_cpus": jobs},
                "optimizer": "sgd", "batch_size": 1, "loss": "cross_entropy", "epochs": args.epochs,
                "learning_rate": args.rate, "shuffle_seed": str(args.shuffle_seed), "started_at": started_at,
                "ended_at": datetime.now(timezone.utc).isoformat(), "seconds": round(time.perf_counter() - started, 3),
                "metrics": stats}
    training_ref = write_manifest(output, "training.json", training)
    training_seeds = {int(game["seed"]) for game in dataset.games} | {args.shuffle_seed}
    evaluation_options = EvaluationOptions(args.eval_pairs, args.eval_seed, args.eval_opening_plies,
                                           args.eval_plies, args.eval_seconds, jobs)
    report, records = evaluate(cli, commit, run_id, (baseline, baseline_info["model_id"]), (candidate, candidate_id),
                      evaluation_options, training_seeds, training_positions)
    require(hashlib.sha256(baseline.read_bytes()).hexdigest() == baseline_info["sha256"],
            "Frozen baseline changed during the pilot")
    require(hashlib.sha256(candidate.read_bytes()).hexdigest() == candidate_sha,
            "Candidate changed during evaluation")
    games_data = gzip.compress(records, mtime=0)
    publish_bytes(output / "evaluation-games.jsonl.gz", games_data)
    report["games_file"] = {"path": "evaluation-games.jsonl.gz", "sha256": hashlib.sha256(games_data).hexdigest()}
    evaluation_ref = write_manifest(output, "evaluation.json", report)
    manifest = {"type": "pilot_model", "schema_version": 1, "run_id": run_id, "model_id": candidate_id,
                "parent_model": {**baseline_info, "path": baseline.name}, "weights": training["candidate"],
                "engine_commit": commit, "training": training_ref, "evaluation": evaluation_ref,
                "decision": report["summary"]["decision"], "reason": report["summary"]["reason"]}
    if args.cli is None:
        verify_source(source, commit)
    write_manifest(output, "model.json", manifest)
    print(f"Pilot result {manifest['decision']} · {output / 'evaluation.json'}", flush=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-repo", default="xdxddxdxd/bilge-archive")
    parser.add_argument("--archive-commit", required=True, help="Full SHA of the private archive snapshot")
    parser.add_argument("--series", required=True, action="append", help="Self-play series to include; repeat as needed")
    parser.add_argument("--baseline-series", help="Series containing the frozen initial model; defaults to first series")
    parser.add_argument("--output", required=True, type=Path, help="New directory for the pilot artifacts")
    parser.add_argument("--cli", type=Path, help="Use a prebuilt chess_cli for a local run")
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--rate", type=float, default=0.01)
    parser.add_argument("--shuffle-seed", type=int, default=5)
    parser.add_argument("--eval-pairs", type=int, default=EvaluationOptions.pairs)
    parser.add_argument("--eval-seed", type=int, default=EvaluationOptions.opening_seed)
    parser.add_argument("--eval-opening-plies", type=int, default=EvaluationOptions.opening_plies)
    parser.add_argument("--eval-plies", type=int, default=EvaluationOptions.max_plies)
    parser.add_argument("--eval-seconds", type=int, default=EvaluationOptions.seconds_per_game,
                        help="Seconds per evaluation game; 0 disables the match timer")
    parser.add_argument("--github", action="store_true", help="Publish the JSON reports to the private archive")
    args = parser.parse_args()
    try:
        require(args.epochs > 0 and math.isfinite(args.rate) and args.rate > 0, "Invalid training options")
        require(0 <= args.shuffle_seed < 2**64, "Invalid training seed")
        EvaluationOptions(args.eval_pairs, args.eval_seed, args.eval_opening_plies,
                          args.eval_plies, args.eval_seconds).validate()
        token = (kaggle_secret("BILGE_ARCHIVE_READ_TOKEN") or os.environ.get("BILGE_ARCHIVE_READ_TOKEN")
                 or kaggle_secret("BILGE_ARCHIVE_TOKEN") or kaggle_secret("GITHUB_TOKEN"))
        require(token, "Attach a GitHub token with read access to the private archive")
        client = GitHub(args.archive_repo, token)
        cli = args.cli.resolve(strict=True) if args.cli else None
        source = Path(__file__).resolve().parents[1]
        if cli is None:
            verify_source(source, source_commit(source))
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=False)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))

    run_id = str(uuid4())
    try:
        run_pilot(cli, source, output, run_id, client, args)
    except (OSError, ValueError, KeyError, TypeError, EOFError, GitHubError, subprocess.CalledProcessError) as error:
        write_manifest(output, "failure.json", {"type": "pilot_failure", "schema_version": 1, "run_id": run_id,
                                                 "error": str(error)})
        print(f"Pilot failed: {error}", flush=True)
        return 1
    if args.github:
        report_token = kaggle_secret("BILGE_ARCHIVE_TOKEN") or kaggle_secret("GITHUB_TOKEN")
        try:
            require(report_token, "Attach BILGE_ARCHIVE_TOKEN or GITHUB_TOKEN with Contents write access to the archive")
            publish_reports(GitHub(args.archive_repo, report_token), output, run_id)
        except (GitHubError, OSError, ValueError) as error:
            print(f"Pilot completed, but GitHub publication failed: {error}. Reports are available in {output}", flush=True)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
