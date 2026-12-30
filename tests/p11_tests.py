"""Regression tests for archive integrity. Pass a release chess_cli as first argument."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kaggle"))
import p10
from archive import INITIAL_FEN
from round_integrity import replay_matches, check_match, replay_export
from pilot_dataset import TRAINING_HEADER


def game():
    return dict(game_id="test", initial_fen=INITIAL_FEN, dead_check="material", termination="checkmate",
                result="0-1", moves=[{"uci": m} for m in "f2f3 e7e5 g2g4 d8h4".split()])


class Integrity(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.state = Path(root.name)
        self.d = p10.folder(self.state, 1)

    def test_tampered_winner(self):
        g = game()
        path = self.state / "games.tsv"
        def verify():
            path.write_bytes(p10.export_games(p10.Dataset([g], [], {})))
            replay_export(CLI, path, 1, 4)
        verify()
        g["result"] = "1-0"
        with self.assertRaisesRegex(ValueError, "result does not match"):
            verify()
        g["result"] = "0-1"
        g["moves"][0]["uci"] = "f2f5"
        with self.assertRaisesRegex(ValueError, "illegal move"):
            verify()

    def test_incorrect_claim(self):
        path = self.state / "claim.tsv"
        path.write_text(f"{TRAINING_HEADER}\n{INITIAL_FEN}\t1/2-1/2\tclaimed_threefold\tmaterial\t0\t-\te2e4\n")
        with self.assertRaisesRegex(ValueError, "invalid draw claim"):
            replay_export(CLI, path, 1, 1)

    def test_opening_and_search_identity(self):
        moves = "g1f3 g8f6 b1c3 b8c6 c3b1 c6b8 f3g1 f6g8".split()
        cfg = dict(id="round", engine="a"*40)
        info = dict(candidate="b"*64)
        opening = dict(seed="1", moves=moves, position_key="wrong", fen="wrong")
        g = game()
        for m in g["moves"]:
            m.update(exploration=dict(explored=False, epsilon=0), search=dict(depth=5))
        g["moves"] = [{"uci": m} for m in moves] + g["moves"]
        g.update(opening=opening, run_id=str(uuid5(NAMESPACE_URL, cfg["id"]+info["candidate"])),
                 attempt=0, seed="1", engine_commit=cfg["engine"], ply_count=12)
        check_match(g, cfg, info, opening)
        with self.assertRaisesRegex(ValueError, "wrong opening"):
            replay_matches(CLI, [g])
        g["moves"][8]["search"]["depth"] = 4
        with self.assertRaises(ValueError):
            check_match(g, cfg, info, opening)
        g["moves"][8]["search"]["depth"] = 5
        g["moves"][0]["uci"] = "a2a3"
        with self.assertRaises(ValueError):
            check_match(g, cfg, info, opening)

    def test_summary_alone_cannot_activate(self):
        p10.save(self.state / "initial.json", p10.ROOT)
        cfg = p10.configuration(1, True, p10.A, p10.LEGACY_ENGINE, 1)
        p10.save(self.d / "plan.json", cfg)
        p10.save(self.d / "decision.json", dict(score=.5, wins=8, draws=0, losses=8, pilot=True,
                 promoted=False, parent=p10.A, champion=p10.A, candidate="a"*64))
        with self.assertRaises(FileNotFoundError):
            p10.active(self.state, 2)
        p10.save(self.d / "training.json", {})
        with self.assertRaisesRegex(ValueError, "incomplete"):
            p10.active(self.state, 2)

    def test_missing_round(self):
        p10.save(p10.folder(self.state, 2) / "decision.json", {})
        with self.assertRaisesRegex(ValueError, "gap"):
            p10.latest(self.state)

    def test_bad_shard_only_quarantined_before_freeze(self):
        path = p10.shard(self.d, 0)
        p10.publish_bytes(path, b"corrupt")
        with self.assertRaises(OSError):
            p10.reusable(path, 10, True)
        self.assertEqual(path.read_bytes(), b"corrupt")
        self.assertFalse(p10.reusable(path, 10, False))
        self.assertFalse(path.exists())
        self.assertEqual(next((self.d/"quarantine").iterdir()).read_bytes(), b"corrupt")

    def test_no_decision_on_failed_replay(self):
        with patch.object(p10, "active", return_value=Path("parent.bwdl")), \
                patch.object(p10, "audit_round", side_effect=ValueError("invalid result")):
            with self.assertRaises(ValueError):
                p10.decide(CLI, self.state, dict(recipe=2, round=1, parent="parent"))
        self.assertFalse((self.d / "decision.json").exists())

    def test_reject_changed_policy(self):
        cfg = p10.configuration(1, False, p10.A, "1"*40, 2)
        p10.verify_plan(cfg, 1, p10.A)
        cfg["pairs"] = 1
        with self.assertRaises(ValueError):
            p10.verify_plan(cfg, 1, p10.A)


if __name__ == "__main__":
    CLI = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main()
