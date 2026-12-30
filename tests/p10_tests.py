"""Offline checks for P10 promotion and two independent worker checkouts."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kaggle"))
from p10 import exchange, owner, promote, save, read


class Continuous(unittest.TestCase):
    def test_gate(self):
        self.assertFalse(promote(dict(pilot=True, pairs=200), 1))
        self.assertFalse(promote(dict(pilot=False, pairs=199), 1))
        self.assertFalse(promote(dict(pilot=False, pairs=200), .595))
        self.assertTrue(promote(dict(pilot=False, pairs=200), .5975))

    def test_partition(self):
        for count in (6, 1000, 200):
            pieces = [{i for i in range(count) if owner(i) == role} for role in ("colab", "kaggle")]
            self.assertFalse(pieces[0] & pieces[1])
            self.assertEqual(pieces[0] | pieces[1], set(range(count)))
            self.assertEqual(len(pieces[0]), count//3)

    def test_merge_and_resume(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args):
                subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

            git("init", "--bare", "-b", "p10", "origin")
            git("clone", "origin", "k")
            save(root / "k/models/test.json", {"seed": 0})
            git("-C", "k", "add", ".")
            git("-C", "k", "-c", "user.name=Test", "-c", "user.email=test@localhost",
                "commit", "-m", "initial")
            git("-C", "k", "push", "origin", "p10")
            git("clone", "origin", "c")
            for role in ("k", "c"):
                save(root / role / "rounds/plan.json", {"n": 1})
                save(root / role / "rounds" / role, {"role": role})
                exchange(root / role)
            exchange(root / "k")
            for role in ("k", "c"):
                self.assertEqual(read(root / role / "rounds/c"), {"role": "c"})
                self.assertEqual(read(root / role / "rounds/k"), {"role": "k"})
                with self.assertRaises(ValueError):
                    save(root / role / "rounds/plan.json", {"n": 2})


if __name__ == "__main__":
    unittest.main()
