"""P12 synchronization tests. No external network, cloud tokens or real archive."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kaggle"))
from p10 import folder, save, read
from p10_cloud import checkout
from p12_sync import IdleTimer, Superseded, exchange, progress


class Monitoring(unittest.TestCase):
    def test_interrupted_clone_is_never_used(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "state"
            attempts = []
            def clone(cmd, **kwargs):
                attempts.append(cmd[-1])
                self.assertFalse(target.exists())
                cmd[-1].mkdir()
                if len(attempts) == 1:
                    (cmd[-1] / "partial").touch()
                    raise subprocess.TimeoutExpired(cmd, 1)
                (cmd[-1] / "complete").touch()
            with patch("p10_cloud.subprocess.run", side_effect=clone), patch("p10_cloud.time.sleep"):
                checkout(target, {})
            self.assertEqual(len(attempts), 2)
            self.assertTrue((target / "complete").is_file())
            self.assertFalse((target / "partial").exists())

    def test_progress_and_heartbeat(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            cfg = dict(round=1, games=20, pairs=1)
            status = lambda: progress(d, cfg, 10)
            timer = IdleTimer(30)
            self.assertFalse(timer.stalled(status(), 0))
            save(d / "games/00000.gz", {})
            save(d / "games/00009.gz", {})
            save(d / "games/tmp.gz", {})
            self.assertEqual(status()["games"], 10)
            self.assertFalse(timer.stalled(status(), 35))
            self.assertTrue(timer.stalled(status(), 65))
            save(d / "games/00001.gz", {})
            self.assertEqual(status()["phase"], "training")
            self.assertFalse(timer.stalled(status(), 66))
            self.assertFalse(timer.stalled(status(), 120))
            self.assertTrue(timer.stalled(status(), 156))
            save(d / "training.json", {})
            self.assertEqual(status()["phase"], "evaluation")
            save(d / "pairs/0000.gz", {})
            self.assertEqual(status()["matches"], 2)
            self.assertEqual(status()["phase"], "verification")
            save(d / "decision.json", {})
            self.assertEqual(status()["phase"], "complete")

    def test_disable_automatic_transfer(self):
        timer = IdleTimer(0)
        sample = dict(phase="evaluation", games=60, matches=2)
        self.assertFalse(timer.stalled(sample, 0))
        self.assertFalse(timer.stalled(sample, 99999))


class Replicas(unittest.TestCase):
    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.k = self.root / "k"
        self.c = self.root / "c"
        self.git("init", "--bare", "-b", "p10", "origin")
        self.git("clone", "origin", "k")
        save(self.k / "models/root.json", {})
        self.git("-C","k","add",".")
        self.git("-C","k","-c","user.name=Test","-c","user.email=test@localhost","commit","-m","seed")
        self.git("-C","k","push","origin","p10")
        self.git("clone","origin","c")

    def test_network_failure_resume_and_lost_push_ack(self):
        save(folder(self.k,1)/"k.json", {"i": 1})
        real = subprocess.run
        def offline(cmd, **opts):
            if "fetch" in cmd:
                raise subprocess.TimeoutExpired(cmd, 90)
            return real(cmd, **opts)
        with patch("p12_sync.subprocess.run", side_effect=offline):
            with self.assertRaises(ConnectionError):
                exchange(self.k, retries=1)
        self.assertEqual(read(folder(self.k,1)/"k.json"), {"i": 1})
        lost = []
        def miss_ack(cmd, **opts):
            result = real(cmd, **opts)
            if "push" in cmd:
                lost.append(True)
                raise subprocess.TimeoutExpired(cmd, 90)
            return result
        with patch("p12_sync.subprocess.run", side_effect=miss_ack), patch("p12_sync.time.sleep"):
            exchange(self.k, retries=2)
        self.assertEqual(len(lost), 1)
        exchange(self.c, read_only=True)
        self.assertEqual(read(folder(self.c,1)/"k.json"), {"i": 1})

    def test_first_takeover_wins_even_when_rival_has_local_work(self):
        for repo, role in ((self.k,"kaggle"), (self.c,"colab")):
            save(folder(repo,1)/"takeover.json", dict(role=role))
        exchange(self.c, number=1, role="colab")
        with self.assertRaises(Superseded):
            exchange(self.k, number=1, role="kaggle")
        self.assertEqual(read(folder(self.k,1)/"takeover.json")["role"], "kaggle")
        self.assertEqual(json.loads(self.git("-C","origin","show","p10:rounds/000001/takeover.json"))["role"],"colab")

    def test_existing_model_is_immutable(self):
        (self.k / "models/root.json").write_text('{"changed":true}')
        with self.assertRaisesRegex(ValueError, "overwrite archived models"):
            exchange(self.k, number=3, role="kaggle")
        self.assertEqual(json.loads(self.git("-C","origin","show","p10:models/root.json")), {})

    def test_conflicting_results_abort_rebase(self):
        for repo, role in ((self.k,"kaggle"), (self.c,"colab")):
            save(folder(repo,1)/"plan.json", dict(role=role))
        exchange(self.k)
        with self.assertRaisesRegex(RuntimeError, "conflicting"):
            exchange(self.c)
        self.assertEqual(self.git("-C","c","branch","--show-current").strip(), "p10")
        self.assertEqual(read(folder(self.c,1)/"plan.json")["role"], "colab")
        self.assertEqual(self.git("-C","c","status","--porcelain"), "")

    def test_late_worker_cannot_change_completed_round(self):
        save(folder(self.k,1)/"decision.json", {"final": True})
        exchange(self.k, number=1, role="kaggle")
        save(folder(self.c,1)/"late.json", {"late": True})
        with self.assertRaises(Superseded):
            exchange(self.c, number=1, role="colab")
        self.assertFalse((folder(self.k,1)/"late.json").exists())
        with self.assertRaisesRegex(ValueError, "another round"):
            exchange(self.c, number=2, role="colab")


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]] + [x for x in sys.argv[1:] if not Path(x).is_file()])
