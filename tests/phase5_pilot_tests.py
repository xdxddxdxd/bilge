"""Verify archive selection, training and paired evaluation through the C++ CLI."""

from contextlib import redirect_stderr, redirect_stdout
import gzip
import hashlib
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "kaggle"))

from archive import INITIAL_FEN, encode_shard, json_bytes
from pilot_dataset import BASELINE_SHA256, export_games, load_dataset
from pilot_evaluation import EvaluationOptions, candidate_score, choose_openings, paired_summary, play
from run_archive_probe import sample_game
from run_phase5 import REPORT_BRANCH, REPORT_FILES, publish_reports, run_pilot, train


ARCHIVE_COMMIT = "a" * 40
SOURCE_COMMIT = "b" * 40
SERIES = "pilot-series"


class PilotArchive:
    repository = "example/bilge-archive"

    def __init__(self):
        self.manifests = {}
        self.assets = {}

    def put_game(self, series, record, *, legacy=False):
        shard = encode_shard([record])
        identifier = len(self.assets) + 1
        self.assets[identifier] = shard.data
        folder = f"self-play/{series}"
        if not legacy:
            folder += f"/games/{record['ordinal']:06d}"
        self.manifests[f"{folder}/game.json"] = json_bytes({**shard.metadata, "asset_id": identifier})
        return identifier

    def put_baseline(self, data):
        identifier = len(self.assets) + 1
        self.assets[identifier] = data
        model = {"asset_id": identifier, "byte_count": len(data), "model_id": "frozen-1",
                 "sha256": hashlib.sha256(data).hexdigest(), "seed": "1"}
        self.manifests[f"self-play/{SERIES}/config.json"] = json_bytes({"model": model})

    def json(self, path, *, missing_ok=False):
        if not path:
            return {"visibility": "private"}
        if path == f"/git/commits/{ARCHIVE_COMMIT}":
            return {"sha": ARCHIVE_COMMIT}
        prefix, _, ref = path.removeprefix("/contents/").partition("?ref=")
        if prefix.endswith("/shards") and missing_ok:
            return None
        if ref != ARCHIVE_COMMIT or not prefix.endswith("/games"):
            raise AssertionError(path)
        slots = {name.removeprefix(prefix + "/").split("/", 1)[0]
                 for name in self.manifests if name.startswith(prefix + "/")}
        return [{"name": slot, "type": "dir"} for slot in sorted(slots)] if slots else None

    def read_file(self, path, commit):
        if commit != ARCHIVE_COMMIT:
            raise AssertionError(commit)
        return self.manifests.get(path)

    def download_asset(self, identifier):
        return self.assets[identifier]


def fool_mate(ordinal=1):
    return {**sample_game(SOURCE_COMMIT, ordinal, 0, complete=True), "partition": "self_play", "synthetic": False}


def claimed_draw():
    return {**fool_mate(2), "initial_fen": "7k/8/8/8/8/8/Q7/K7 w - - 98 1",
            "moves": [{"uci": "a2b2"}], "ply_count": 1, "result": "1/2-1/2", "termination": "claimed_fifty_moves",
            "draw_claim": {"kind": "fifty_moves", "intended": "h8g8"}}


class PilotTests(unittest.TestCase):
    def test_selects_only_unique_completed_self_play(self):
        archive = PilotArchive()
        game = fool_mate()
        archive.put_game(SERIES, game)
        archive.put_game("legacy-copy", game, legacy=True)
        archive.put_game("legacy-same-moves", fool_mate(2), legacy=True)
        archive.put_game("legacy-incomplete", {**game, "status": "interrupted", "result": None,
                                               "termination": "time_limit"}, legacy=True)
        archive.put_game("legacy-evaluation", {**game, "partition": "evaluation_internal"}, legacy=True)
        result = load_dataset(archive, ARCHIVE_COMMIT, [SERIES, "legacy-same-moves", "legacy-copy",
                                                       "legacy-incomplete", "legacy-evaluation"])
        self.assertEqual(result.games, [game])
        self.assertEqual(result.excluded, {"duplicate_trajectory": 1, "duplicate_game_id": 1,
                                           "incomplete": 1, "not_training_self_play": 1})

    def test_rejects_conflicting_ids_and_corrupt_assets(self):
        archive = PilotArchive()
        game = fool_mate()
        identifier = archive.put_game(SERIES, game)
        archive.put_game("legacy-conflict", {**game, "ended_at": "2026-12-02T08:00:10Z"}, legacy=True)
        with self.assertRaisesRegex(ValueError, "Conflicting archived game ID"):
            load_dataset(archive, ARCHIVE_COMMIT, [SERIES, "legacy-conflict"])
        archive.assets[identifier] = b"corrupt"
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            load_dataset(archive, ARCHIVE_COMMIT, [SERIES])

    def test_filters_training_seeds_and_positions_from_openings(self):
        options = EvaluationOptions(pairs=1, opening_seed=10, opening_plies=1)
        opening = {"termination": "ply_limit", "moves": [{"uci": "e2e4"}]}
        with patch("pilot_evaluation.play", return_value=opening) as play, patch(
                "pilot_evaluation.starting_position", side_effect=[("training", INITIAL_FEN), ("fresh", INITIAL_FEN)]):
            result = choose_openings(CLI, Path("baseline.bwdl"), options, {10}, {"training"})
        self.assertEqual([call.args[3] for call in play.call_args_list], [11, 12])
        self.assertEqual(result[0]["position_key"], "fresh")

    def test_scores_pairs_and_requires_sufficient_complete_results(self):
        self.assertEqual(candidate_score("1-0", "black"), 0.0)
        self.assertEqual(candidate_score("0-1", "black"), 1.0)
        won = {"score": 1.0, "games": [{"candidate_score": 1.0}, {"candidate_score": 1.0}]}
        missing = {"score": None, "games": [{"candidate_score": 1.0}, {"candidate_score": None}]}
        self.assertEqual(paired_summary([won, won])["decision"], "inconclusive")
        self.assertEqual(paired_summary([won] * 20)["decision"], "learning_detected")
        self.assertIsNone(paired_summary([won] * 20 + [missing])["lower_confidence_bound"])

    def test_pilot_from_archive_to_reproducible_candidate_and_report(self):
        archive = PilotArchive()
        archive.put_game(SERIES, fool_mate())
        archive.put_game(SERIES, claimed_draw())
        with TemporaryDirectory() as work:
            root = Path(work)
            checkpoint = root / "frozen.bwdl"
            subprocess.run([str(CLI), "model", "init", "1", str(checkpoint)], check=True, capture_output=True)
            baseline = checkpoint.read_bytes()
            self.assertEqual(hashlib.sha256(baseline).hexdigest(), BASELINE_SHA256)
            archive.put_baseline(baseline)
            output = root / "pilot"
            output.mkdir()
            args = SimpleNamespace(archive_commit=ARCHIVE_COMMIT, series=[SERIES], baseline_series=None,
                                   epochs=2, rate=0.01, shuffle_seed=5, eval_pairs=1, eval_seed=700,
                                   eval_opening_plies=4, eval_plies=1, eval_seconds=0, cli=CLI)
            run_id = str(uuid4())
            with patch("run_phase5.source_commit", return_value=SOURCE_COMMIT):
                manifest = run_pilot(CLI, SOURCE, output, run_id, archive, args)
            stats = json.loads((output / "training.json").read_bytes())["metrics"]
            self.assertEqual((stats["games"], stats["examples"]), (2, 5))
            self.assertEqual(stats["training_steps"], stats["updates_per_epoch"] * args.epochs)
            self.assertEqual([stats[f"{name}_examples"] for name in ("win", "draw", "loss")], [2, 1, 2])
            self.assertEqual(stats["validation"]["selection"], "held_out_game_loss")
            self.assertEqual([fold["examples"] for fold in stats["validation"]["folds"]], [4, 1])
            self.assertEqual(stats["unique_positions"], 2 * stats["unique_archive_positions"])
            validation = stats["validation"]
            expected_recipe = ("game_balanced_color_flip"
                               if validation["game_balanced_color_flip_loss"] < validation["uniform_loss"] else "uniform")
            self.assertEqual(stats["recipe"], expected_recipe)
            evaluation = json.loads((output / "evaluation.json").read_bytes())
            self.assertFalse(evaluation["settings"]["time_limit_enabled"])
            self.assertEqual(evaluation["settings"]["seconds_per_game"], 0)
            pair, = evaluation["pairs"]
            self.assertEqual([game["candidate_color"] for game in pair["games"]], ["white", "black"])
            games = [json.loads(line) for line in
                     gzip.decompress((output / "evaluation-games.jsonl.gz").read_bytes()).splitlines()]
            self.assertEqual([game["players"]["white"]["model_id"] for game in games],
                             [manifest["model_id"], "frozen-1"])
            self.assertEqual([game["players"]["black"]["model_id"] for game in games],
                             ["frozen-1", manifest["model_id"]])
            for game in games:
                self.assertEqual(game["partition"], "evaluation_internal")
                self.assertEqual([move["uci"] for move in game["moves"][:4]], pair["opening"]["moves"])
            self.assertEqual(manifest["decision"], "inconclusive")
            self.assertEqual((output / "baseline.bwdl").read_bytes(), baseline)
            report_client = Mock(repository=archive.repository)
            report_client.json.return_value = {"visibility": "public"}
            with self.assertRaisesRegex(ValueError, "must be private"):
                publish_reports(report_client, output, run_id)
            report_client.write_file_once.assert_not_called()
            report_client.json.return_value = {"visibility": "private"}
            publish_reports(report_client, output, run_id)
            self.assertEqual([call.args[:3] for call in report_client.write_file_once.call_args_list],
                             [(f"reports/kaggle/phase5/{run_id}/{name}", REPORT_BRANCH, (output / name).read_bytes())
                              for name in REPORT_FILES])
            repeat = root / "repeat.bwdl"
            actual, training_positions = train(CLI, checkpoint, output / "training-games.tsv", repeat, 2, 0.01, 5,
                                               compare_recipes=True)
            self.assertEqual(actual, stats)
            self.assertEqual(repeat.read_bytes(), (output / "candidate.bwdl").read_bytes())

            corrupt_export = root / "bad-result.tsv"
            data = export_games(load_dataset(archive, ARCHIVE_COMMIT, [SERIES]))
            corrupt_export.write_bytes(data.replace(b"\t0-1\tcheckmate\t", b"\t1-0\tcheckmate\t", 1))
            rejected = root / "rejected.bwdl"
            bad = subprocess.run([str(CLI), "model", "train", str(checkpoint), str(corrupt_export),
                                  str(rejected), "1", "0.01", "5"], capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("does not match", bad.stderr)
            self.assertFalse(rejected.exists())

    def test_cross_validation_excludes_positions_shared_between_games(self):
        archive = PilotArchive()
        archive.put_game(SERIES, fool_mate())
        reordered = {**fool_mate(2), "moves": [{"uci": move} for move in ("g2g4", "e7e5", "f2f3", "d8h4")]}
        archive.put_game(SERIES, reordered)
        with TemporaryDirectory() as work:
            root = Path(work)
            checkpoint = root / "baseline.bwdl"
            games = root / "games.tsv"
            subprocess.run([str(CLI), "model", "init", "1", str(checkpoint)], check=True, capture_output=True)
            games.write_bytes(export_games(load_dataset(archive, ARCHIVE_COMMIT, [SERIES])))
            stats, _ = train(CLI, checkpoint, games, root / "candidate.bwdl", 1, 0.01, 5, compare_recipes=True)
            self.assertEqual(stats["examples"], 8)
            self.assertEqual(stats["unique_archive_positions"], 6)
            self.assertEqual([fold["examples"] for fold in stats["validation"]["folds"]], [2, 2])

    def test_no_timer_can_play_to_checkmate_with_progress(self):
        with TemporaryDirectory() as work:
            checkpoint = Path(work) / "baseline.bwdl"
            subprocess.run([str(CLI), "model", "init", "1", str(checkpoint)], check=True, capture_output=True)
            match = subprocess.run([str(CLI), "self-play", "--model", str(checkpoint), "--seconds", "0",
                                    "--max-plies", "1", "--progress-every", "1", "--exploration-percent", "0",
                                    "--fen", "7k/5K2/8/6Q1/8/8/8/8 w - - 0 1"],
                                   check=True, capture_output=True, text=True)
            game = json.loads(match.stdout)
            self.assertEqual((game["termination"], game["result"], len(game["moves"])), ("checkmate", "1-0", 1))
            self.assertIn("1/1 new plies", match.stderr)

    def test_kaggle_progress_uses_normal_output_and_preserves_errors(self):
        with TemporaryDirectory() as work:
            checkpoint = Path(work) / "baseline.bwdl"
            subprocess.run([str(CLI), "model", "init", "1", str(checkpoint)], check=True, capture_output=True)
            progress, errors = StringIO(), StringIO()
            with redirect_stdout(progress), redirect_stderr(errors):
                game = play(CLI, checkpoint, None, 1, 1, 0, 100, progress_every=1)
                self.assertEqual(errors.getvalue(), "")
                with self.assertRaises(subprocess.CalledProcessError):
                    play(CLI, checkpoint.with_suffix(".missing"), None, 1, 1, 0, 100, progress_every=1)
            self.assertEqual(game["termination"], "ply_limit")
            self.assertIn("Self-play progress: 1/1 new plies", progress.getvalue())
            self.assertTrue(errors.getvalue())


if __name__ == "__main__":
    CLI = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main()
