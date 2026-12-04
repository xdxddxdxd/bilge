"""Exercise self-play production and checkpoint recovery without remote writes."""

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kaggle"))

from github_storage import GitHubError
from archive import read_shard_records
from run_reported import collect_metrics
from self_play_pilot import RULE_TIMING_FIELDS, TIMING_FIELDS
from self_play_session import BatchProfile, run_batch


COMMIT = "a" * 40
MATE = ("f2f3", "e7e5", "g2g4", "d8h4")
TIMING = dict.fromkeys(TIMING_FIELDS + RULE_TIMING_FIELDS, 0)


class MemoryArchive:
    repository = "bilge/self-play-test"

    def __init__(self):
        self.files = {}
        self.releases = {}
        self.assets = {}
        self.data = {}
        self.interrupt_suffix = None

    def json(self, path, payload=None, *, method="GET", missing_ok=False):
        if method == "POST" and path == "/releases":
            identifier = len(self.releases) + 1
            release = {**payload, "id": identifier, "upload_url": str(identifier)}
            self.releases[payload["tag_name"]] = release
            return release
        if path.startswith("/releases/tags/"):
            return self.releases.get(path.removeprefix("/releases/tags/"))
        if path.startswith("/contents/"):
            prefix = path.removeprefix("/contents/").split("?", 1)[0] + "/"
            return [{"name": key.removeprefix(prefix)} for key in self.files if key.startswith(prefix)] or None
        raise AssertionError(path)

    def read_file(self, path, branch):
        return self.files.get(path)

    def write_file_once(self, path, branch, content, message):
        if self.interrupt_suffix and path.endswith(self.interrupt_suffix):
            self.interrupt_suffix = None
            raise GitHubError(503)
        if self.files.setdefault(path, content) != content:
            raise ValueError("immutable file differs")

    def release_assets(self, release_id):
        return self.assets.get(release_id, ())

    def upload_asset(self, upload_url, name, content, **kwargs):
        release = int(upload_url)
        asset = {"id": len(self.data) + 1, "name": name, "size": len(content), "state": "uploaded"}
        self.assets.setdefault(release, []).append(asset)
        self.data[asset["id"]] = content
        return asset

    def download_asset(self, asset_id):
        if asset_id not in self.data:
            raise GitHubError(404)
        return self.data[asset_id]


def scripted_segment(cli, model_file, pilot, history, **kwargs):
    move = MATE[len(history)]
    complete = len(history) + 1 == len(MATE)
    return {"status": "complete" if complete else "aborted", "result": "0-1" if complete else None,
            "termination": "checkmate" if complete else "ply_limit", "final_turn_timing": TIMING,
            "moves": [{"uci": move, "timing": TIMING}]}


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.archive = MemoryArchive()
        self.profile = BatchProfile(games=1, segment_plies=1, segment_seconds=5)
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.play = patch("self_play_session.play_segment", side_effect=scripted_segment).start()
        self.addCleanup(patch.stopall)

    def run_pilot(self, segments=1, *, repair=None):
        report = io.StringIO()
        with patch("sys.stdout", io.StringIO()):
            run_batch(report, self.archive, "main", CLI, COMMIT, Path(self.root.name), self.profile, segments,
                      repair=repair)
        return collect_metrics(report.getvalue())

    def test_independent_jobs_and_idempotent_completion(self):
        self.profile = BatchProfile(games=2, segment_plies=1, segment_seconds=5)
        first = self.run_pilot()
        result = self.run_pilot(segments=None)
        batch = result["self_play_batch"]
        rows = result["self_play_games"]
        self.assertEqual(batch["run_id"], first["self_play_batch"]["run_id"])
        self.assertEqual(batch["completion_rate"], 1.0)
        self.assertEqual([row["seed"] for row in rows], ["43", "44"])
        self.assertEqual([row["added_plies"] for row in rows], [3, 3])
        self.assertEqual([row["checkpoint"] for row in rows], [4, 4])
        self.assertEqual([row["result"] for row in rows], ["0-1", "0-1"])
        finals = [json.loads(content) for key, content in self.archive.files.items() if key.endswith("/game.json")]
        self.assertEqual({item["first_ordinal"] for item in finals}, {1, 2})
        self.assertEqual({item["run_id"] for item in finals}, {batch["run_id"]})
        files = self.archive.files.copy()
        self.play.reset_mock()
        repeated = self.run_pilot()
        self.play.assert_not_called()
        self.assertEqual([row["added_plies"] for row in repeated["self_play_games"]], [0, 0])
        self.assertEqual(self.archive.files, files)

    def test_automatic_mode_retries_timeouts_and_resets_budget_after_progress(self):
        def segment(cli, model_file, pilot, history, **kwargs):
            if not history and pilot.time_limit < 20:
                return {"status": "interrupted", "result": None, "termination": "time_limit",
                        "moves": [], "final_turn_timing": TIMING}
            return scripted_segment(cli, model_file, pilot, history, **kwargs)

        self.play.side_effect = segment
        row = self.run_pilot(segments=None)["self_play_games"][0]
        self.assertEqual([call.args[2].time_limit for call in self.play.call_args_list], [5, 10, 20, 5, 5, 5])
        self.assertEqual((row["checkpoint"], row["result"]), (6, "0-1"))

    def test_automatic_mode_leaves_stalled_game_resultless_and_continues_other_jobs(self):
        self.profile = BatchProfile(games=2, segment_plies=1, segment_seconds=5)

        def segment(cli, model_file, pilot, history, **kwargs):
            if kwargs["seed"] == 43:
                return {"status": "interrupted", "result": None, "termination": "time_limit",
                        "moves": [], "final_turn_timing": TIMING}
            return scripted_segment(cli, model_file, pilot, history, **kwargs)

        self.play.side_effect = segment
        stalled, completed = self.run_pilot(segments=None)["self_play_games"]
        self.assertEqual((stalled["stop"], stalled["result"], stalled["checkpoint"]), ("no_progress", None, 3))
        self.assertEqual((completed["stop"], completed["result"]), ("complete", "0-1"))

    def test_repair_resumes_checkpoint_in_same_series_and_records_new_engine(self):
        self.profile = BatchProfile(games=2, segment_plies=1, segment_seconds=5)
        first = self.run_pilot()
        self.play.side_effect = lambda *args, **kwargs: {
            "status": "aborted", "result": None, "termination": "rule_undetermined",
            "moves": [], "final_turn_timing": TIMING,
        }
        self.run_pilot()
        path = next(key for key in self.archive.files if key.endswith("/000002/checkpoints/000002.json"))
        old_manifest = self.archive.files[path]
        self.play.reset_mock()
        self.run_pilot()
        self.play.assert_not_called()

        self.play.side_effect = scripted_segment
        repair_commit = "b" * 40
        repaired = self.run_pilot(segments=None, repair=(2, repair_commit))
        self.assertEqual(repaired["self_play_batch"]["run_id"], first["self_play_batch"]["run_id"])
        self.assertEqual(len(repaired["self_play_games"]), 1)
        result = repaired["self_play_games"][0]
        self.assertEqual((result["game"], result["checkpoint"], result["result"]), (2, 5, "0-1"))
        self.assertEqual(self.archive.files[path], old_manifest)
        final = json.loads(next(value for key, value in self.archive.files.items() if key.endswith("/game.json")))
        record, = read_shard_records(self.archive.download_asset(final["asset_id"]))
        self.assertEqual(record["engine_commit"], COMMIT)
        self.assertEqual([segment["engine_commit"] for segment in record["segments"]],
                         [COMMIT, COMMIT, repair_commit, repair_commit, repair_commit])

    def test_recovers_uploaded_checkpoint_without_replaying_segment(self):
        self.archive.interrupt_suffix = "/checkpoints/000001.json"
        with self.assertRaises(GitHubError):
            self.run_pilot()
        assets = self.archive.data.copy()
        self.play.reset_mock()
        row = self.run_pilot()["self_play_games"][0]
        self.play.assert_not_called()
        self.assertEqual(row["recovered_uploads"], 1)
        self.assertEqual(row["checkpoint"], 1)
        self.assertEqual(self.archive.data, assets)

    def test_longer_deadline_resumes_same_series(self):
        first = self.run_pilot()
        self.profile = BatchProfile(games=1, segment_plies=1, segment_seconds=10)
        second = self.run_pilot()
        self.assertEqual(first["self_play_batch"]["run_id"], second["self_play_batch"]["run_id"])
        self.assertEqual(second["self_play_games"][0]["plies"], 2)

    def test_falls_back_to_valid_checkpoint_without_overwriting_corruption(self):
        self.run_pilot(segments=2)
        path = next(key for key in self.archive.files if key.endswith("/checkpoints/000002.json"))
        existing = self.archive.files[path]
        asset_id = json.loads(existing)["shard"]["asset_id"]
        self.archive.data[asset_id] = b"corrupt"

        self.play.reset_mock()
        row = self.run_pilot()["self_play_games"][0]
        self.assertEqual(len(self.play.call_args.args[3]), 1)
        self.assertEqual(row["checkpoint"], 3)
        self.assertEqual(row["plies"], 2)
        self.assertEqual(self.archive.files[path], existing)
        self.assertEqual(self.run_pilot(segments=2)["self_play_games"][0]["status"], "complete")

    def test_transient_download_failure_does_not_regenerate_progress(self):
        self.run_pilot(segments=2)
        path = next(key for key in self.archive.files if key.endswith("/checkpoints/000002.json"))
        asset_id = json.loads(self.archive.files[path])["shard"]["asset_id"]
        original_download = self.archive.download_asset

        def fail_latest(identifier):
            if identifier == asset_id:
                raise GitHubError(503)
            return original_download(identifier)

        self.play.reset_mock()
        with patch.object(self.archive, "download_asset", side_effect=fail_latest):
            with self.assertRaises(GitHubError):
                self.run_pilot()
        self.play.assert_not_called()


if __name__ == "__main__":
    CLI = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main()
