"""Offline regression checks for the external benchmark. Requires chess==1.11.2."""
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from p14_report import audit, bounds, rating, summarize
from p14_benchmark import openings


class Ratings(unittest.TestCase):
    def test_scale(self):
        self.assertIsNone(rating(.5,None))
        self.assertEqual(summarize([[1,0]],None)["nominal_interval"],[None,None])
        self.assertEqual(rating(.5,1320),1320)
        self.assertEqual(rating(1/11,1320),920)
        self.assertEqual(rating(10/11,1320),1720)
        self.assertIsNone(rating(0,1320))
        self.assertIsNone(rating(1,1320))

    def test_pairs_not_individual_games(self):
        result = summarize([[1,0],[.5,.5]],1320)
        self.assertEqual(result["score_interval"],bounds(.5,2))
        self.assertEqual(result["white"],.75)
        self.assertEqual(result["black"],.25)
        self.assertAlmostEqual(bounds(0,48)[1],1-math.exp(-math.log(40)/48))
        self.assertLess(bounds(.5,100)[1],bounds(.5,50)[1])

    def test_repeatable_positions(self):
        self.assertEqual(list(openings(32,14000001)), list(openings(32,14000001)))
        self.assertEqual(len(list(openings(32,14000001))),32)

    def test_replay_and_tamper(self):
        prefix="g1f3 g8f6 b1c3 b8c6 c3b1 c6b8 f3g1 f6g8".split()
        with tempfile.TemporaryDirectory() as tmp, patch("p14_report.openings",return_value=[prefix]):
            p=Path(tmp)
            cfg=dict(model="sample",partition="evaluation_external",reference="test",elo=1320,
                     pairs=1,seed=1,depth=5,arbiter="1.11.2")
            (p/"settings.json").write_text(json.dumps(cfg))
            for color in (True,False):
                game=dict(pair=0,white=color,result="0-1",termination="CHECKMATE",
                          moves=prefix+"f2f3 e7e5 g2g4 d8h4".split(),opponent="Stockfish 16")
                (p/f"0000-{int(color)}.json").write_text(json.dumps(game))
            self.assertEqual(audit([p],"sample")["overall"]["score"],.5)
            game["moves"][8:8] = ["0000", "0000"]
            (p/"0000-0.json").write_text(json.dumps(game))
            with self.assertRaisesRegex(ValueError, "illegal move"):
                audit([p],"sample")
            del game["moves"][8:10]
            game["result"]="1-0"
            (p/"0000-0.json").write_text(json.dumps(game))
            with self.assertRaisesRegex(ValueError,"result mismatch"):
                audit([p],"sample")


if __name__ == "__main__":
    unittest.main()
