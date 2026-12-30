"""Opt-in, isolated two-worker pilot. No changes to the supplied archive."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kaggle"))
import p10


class SimulatedDisconnect(Exception):
    pass


def pilot(cli, source, root):
    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    git("init", "--bare", "-b", "p10", "origin")
    git("clone", "origin", "kaggle")
    k = root / "kaggle"
    c = root / "colab"
    p10.setup(k, p10.model(source, p10.A))
    for name in ("initial-positions.gz", "replay.gz"):
        p10.publish_bytes(k / name, (source / name).read_bytes())
    git("-C", "kaggle", "add", ".")
    git("-C", "kaggle", "-c", "user.name=Test", "-c", "user.email=test@localhost",
        "commit", "-m", "pilot parent")
    git("-C", "kaggle", "push", "origin", "p10")
    git("clone", "origin", "colab")
    original = p10.evaluate

    def interrupted(cli, state, cfg, role, pool, sync):
        def disconnect():
            sync(True)
            raise SimulatedDisconnect()
        original(cli, state, cfg, role, pool, disconnect if role == "colab" else sync)

    def run(role):
        p10.cycle(cli, root / role, 1, True, role, 2, True, 900, poll=2, interval=4,
                  takeover_after=20 if role == "kaggle" else 300)

    with patch.object(p10, "evaluate", interrupted), ThreadPoolExecutor(2) as workers:
        first, second = (workers.submit(run, "kaggle"), workers.submit(run, "colab"))
        try:
            second.result()
        except SimulatedDisconnect:
            print("Colab disconnected after one published evaluation pair", flush=True)
        else:
            raise AssertionError("expected an interrupted evaluation")
        first.result()

    git("clone", "origin", "restored")
    restored = root / "restored"
    d = p10.folder(restored, 1)
    assert p10.read(d / "takeover.json")["role"] == "kaggle"
    assert p10.sha(p10.pair_path(d, 2)) == p10.sha(p10.pair_path(p10.folder(c, 1), 2))
    assert p10.verify_history(cli, restored).stem == p10.A
    print("P12 evaluation takeover verified", flush=True)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        pilot(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve(strict=True), Path(tmp))
