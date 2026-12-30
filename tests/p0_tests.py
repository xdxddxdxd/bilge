"""Verify the fast rule mode and bulk self-play archiving through the C++ CLI."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "kaggle"))
sys.path.insert(0, str(SOURCE / "tests"))

from archive import json_bytes
from bulk_selfplay import MODEL_SERIES, BulkOptions, generate, prepared_shards
from pilot_dataset import export_games, load_dataset
from run_phase5 import train
from phase5_pilot_tests import ARCHIVE_COMMIT, SOURCE_COMMIT, PilotArchive


class BulkArchive(PilotArchive):
    """In-memory archive with the write operations used by bulk generation."""

    def __init__(self):
        super().__init__()
        self.releases = {}
        self.uploads = 0

    def read_file(self, path, ref):
        return self.manifests.get(path)

    def write_file_once(self, path, branch, content, message):
        if self.manifests.setdefault(path, content) != content:
            raise ValueError("conflicting file")

    def json(self, path, payload=None, *, method="GET", missing_ok=False):
        if path.startswith("/releases/tags/"):
            return self.releases.get(path.rsplit("/", 1)[1])
        if path == "/releases":
            release = {**payload, "id": 1, "upload_url": "unused"}
            self.releases[payload["tag_name"]] = release
            return release
        if path == "/git/ref/heads/main":
            return {"object": {"sha": ARCHIVE_COMMIT}}
        if path.startswith("/contents/") and "/shards?" in path:
            prefix = path.removeprefix("/contents/").split("?")[0] + "/"
            names = [name.removeprefix(prefix) for name in self.manifests if name.startswith(prefix)]
            return [{"name": name, "type": "file"} for name in names] or None
        return super().json(path, missing_ok=missing_ok)

    def release_assets(self, release_id):
        return [{"id": identifier, "name": name, "state": "uploaded", "size": len(self.assets[identifier])}
                for identifier, name in getattr(self, "names", {}).items()]

    def upload_asset(self, url, name, data, *, content_type):
        self.uploads += 1
        identifier = len(self.assets) + 1
        self.assets[identifier] = data
        self.__dict__.setdefault("names", {})[identifier] = name
        return {"id": identifier, "state": "uploaded", "size": len(data)}


class P0Tests(unittest.TestCase):
    def test_lookahead_skips_stored_shards_and_orders_partial_tail(self):
        archive = BulkArchive()
        archive.manifests["self-play/test/shards/000002.json"] = b"stored"
        options = BulkOptions(games=5, shard_size=2)
        batches = list(prepared_shards(archive, "main", "test", options, 2, lambda n: n))
        self.assertEqual([b[2] for b in batches], [[1, 2], [3, 4], [5]])
        self.assertEqual([[f.result() for f in b[4]] for b in batches], [[1, 2], [], [5]])

    def test_bulk_games_finish_resume_and_train(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            checkpoint = root / "initial.bwdl"
            subprocess.run([str(CLI), "model", "init", "1", str(checkpoint)], check=True, capture_output=True)
            archive = BulkArchive()
            archive.put_baseline(checkpoint.read_bytes())
            config = next(path for path in archive.manifests if path.endswith("config.json"))
            archive.manifests[f"self-play/{MODEL_SERIES}/config.json"] = archive.manifests.pop(config)
            options = BulkOptions(games=4, shard_size=2)
            first = generate(CLI, archive, "main", SOURCE_COMMIT, root / "run", options, 2)
            self.assertEqual((first["games"], first["resumed_games"]), (4, 0))
            self.assertNotIn("ply_limit", first["terminations"])
            uploads = archive.uploads
            again = generate(CLI, archive, "main", SOURCE_COMMIT, root / "run", options, 2)
            self.assertEqual((again["resumed_games"], archive.uploads), (4, uploads))
            self.assertEqual(again["results"], first["results"])
            dataset = load_dataset(archive, ARCHIVE_COMMIT, [first["series"]])
            self.assertEqual(len(dataset.games), 4)
            games = root / "games.tsv"
            games.write_bytes(export_games(dataset))
            stats, _ = train(CLI, checkpoint, games, root / "candidate.bwdl", 1, 0.01, 5)
            self.assertEqual(stats["examples"], first["plies"])

    def test_material_mode_still_applies_material_and_mate_rules(self):
        def status(fen):
            output = subprocess.check_output([str(CLI), "status", "--fen", fen, "--dead-check", "material"], text=True)
            return dict(line.split("=", 1) for line in output.splitlines())["status"]

        self.assertEqual(status("7k/8/8/8/8/8/8/K7 w - - 0 1"), "dead_position")
        self.assertEqual(status("7k/6Q1/5K2/8/8/8/8/8 b - - 0 1"), "checkmate")
        self.assertEqual(status("7k/8/8/8/8/8/Q7/K7 w - - 150 1"), "seventy_five_moves")
        self.assertEqual(status("7k/8/8/8/8/8/Q7/K7 w - - 0 1"), "ongoing")


if __name__ == "__main__":
    CLI = Path(sys.argv.pop(1)).resolve(strict=True)
    import phase5_pilot_tests
    phase5_pilot_tests.CLI = CLI
    unittest.main()
