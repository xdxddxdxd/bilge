"""Sampling, partition isolation and backward compatibility for P13."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kaggle"))
import p10
from replay_pool import length_band, select_replay, trajectory_id
from round_integrity import check_training


def fixture(index, generation="a", result="1-0", plies=10):
    player = {"model_id": "wdl-v1-sha256-" + generation*64}
    # Synthetic rows exercise only the sampler. The integration test replays legal games.
    moves = [{"uci": "a2a3" if bit == "1" else "b2b3"} for bit in f"{index:010b}"]
    moves.extend([{"uci": "c2c3"}] * (plies-10))
    return dict(partition="self_play", status="complete", initial_fen=p10.INITIAL_FEN,
                game_id=str(index), players=dict(white=player, black=player), result=result,
                termination="stalemate" if result=="1/2-1/2" else "checkmate",
                moves=moves, ply_count=plies, selected=True)


class PoolTests(unittest.TestCase):
    def test_generation_outcome_and_length(self):
        games = [fixture(i, generation, result, length) for i, (generation, result, length)
                 in enumerate((g, r, n) for g in "ab" for r in ("1-0","0-1","1/2-1/2")
                              for n in (79,80,160) for _ in range(4))]
        rows, report = select_replay(games, set(), 36, 9)
        self.assertEqual(sorted(report["generations"].values()), [18,18])
        self.assertEqual(sorted(report["lengths"].values()), [12]*3)
        self.assertEqual(sorted(report["results"].values()), [12]*3)
        self.assertEqual(length_band(159), "80-159")
        self.assertEqual((rows, report), select_replay(reversed(games), set(), 36, 9))
        self.assertNotEqual(rows, select_replay(games, set(), 36, 10)[0])

    def test_shortages_and_deduplication(self):
        games = [fixture(i) for i in range(10)] + [fixture(10,"b"),fixture(1,"b")]
        rows, report = select_replay(games, {trajectory_id(games[0])}, 10, 5)
        self.assertEqual(sorted(report["generations"].values()), [1,9])
        self.assertNotIn("0", report["game_ids"])
        self.assertEqual(len({row for _,_,row in rows}), 10)
        with self.assertRaisesRegex(ValueError, "insufficient"):
            select_replay(games, set(), 12, 5)

    def test_reject_nonselfplay(self):
        for change in (dict(partition="evaluation_internal"), dict(status="aborted")):
            with self.assertRaises(ValueError):
                select_replay([dict(fixture(1), **change)], set(), 1, 9)

    def test_pilots_skipped(self):
        with TemporaryDirectory() as tmp:
            s = Path(tmp)
            p10.save(p10.folder(s,1)/"plan.json", {"pilot": True})
            with patch.object(p10,"fresh",side_effect=AssertionError), \
                    patch.object(p10,"records",return_value=[fixture(1)]):
                self.assertEqual(len(list(p10.replay(s,2))), 1)

    def test_legacy_and_current_export(self):
        with TemporaryDirectory() as tmp, patch.object(p10,"fresh",side_effect=lambda *_: iter(
                fixture(i) for i in range(60))), patch.object(p10,"replay",side_effect=lambda *_: iter(
                fixture(i) for i in range(58,90))):
            d = Path(tmp)
            cfg = p10.configuration(3,True,p10.A,"1"*40,2)
            self.assertEqual(p10.dataset(d,cfg,d), (60,66,660))
            self.assertFalse((d/"selection.json").exists())
            cfg = p10.configuration(3,True,p10.A,"1"*40,3)
            self.assertEqual(p10.dataset(d,cfg,d), (60,66,660))
            report = p10.read(d/"selection.json")
            self.assertEqual(report["eligible"],30)
            report["game_ids"][0] = report["game_ids"][1]
            with self.assertRaisesRegex(ValueError, "invalid replay report"):
                check_training(d,d,cfg,dict(selection=report,replay=6))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
