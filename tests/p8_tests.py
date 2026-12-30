"""P8 color pairing, attribution and frozen-parent checks."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kaggle"))
from archive import INITIAL_FEN
from p8_evaluate import summarize
from p8_train import sha, steps, train
from pilot_dataset import TRAINING_HEADER


def pairs(a, b):
    return [dict(opening=i, white_arm=w, result=r, ply_count=8, termination="example")
            for i in range(200) for w, r in ((4, a), (5, b))]


class Comparison(unittest.TestCase):
    def test_color_swap(self):
        for a, b, expected in [("1-0", "0-1", "d4"), ("0-1", "1-0", "d5"),
                               ("1-0", "1-0", "inconclusive"), ("1/2-1/2", "1/2-1/2", "inconclusive")]:
            self.assertEqual(summarize(pairs(a, b))["decision"], expected)

    def test_incomplete_and_mismatched_pairs(self):
        games = pairs("1-0", "0-1")
        with self.assertRaises(ValueError):
            summarize(games[:-1])
        games[1]["opening"] = -1
        with self.assertRaises(ValueError):
            summarize(games)

    def test_continue_balanced(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / "seed.bwdl"
            subprocess.run([CLI, "model", "init", "1", model], check=True)
            for index in range(2):
                original = sha(model)
                out = root / str(index)
                out.mkdir()
                (out / "games.tsv").write_text(
                    f"{TRAINING_HEADER}\n{INITIAL_FEN}\t0-1\tcheckmate\tmaterial\t0\t-\tf2f3 e7e5 g2g4 d8h4\n")
                metrics = train(CLI, model, out, 1, 4)
                self.assertEqual(original, sha(model))
                model = out / "candidate.bwdl"
                self.assertEqual(steps(model), 8 * (index + 1))
                self.assertEqual(metrics["updates_per_epoch"], 8)


if __name__ == "__main__":
    CLI = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main()
