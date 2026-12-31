"""Preview the next round's replay pool without generating games or changing the archive."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kaggle"))
from p10 import active, latest, replay
from p8_train import sha
from pilot_dataset import TRAINING_HEADER
from replay_pool import length_band, select_replay, trajectory_id
from round_integrity import replay_export


def compare(cli, state):
    n = latest(state)
    active(state, n)
    seed = 1000000000 + 100000*n + 25000
    seen = set()
    old = [Counter(), Counter(), Counter()]
    for g in replay(state, n):
        key = trajectory_id(g)
        if key in seen:
            continue
        seen.add(key)
        old[0][g["players"]["white"]["model_id"].removeprefix("wdl-v1-sha256-")] += 1
        old[1][g["result"]] += 1
        old[2][length_band(g["ply_count"])] += 1
        if len(seen) == 1000:
            break

    rows, report = select_replay(replay(state, n), set(), 1000, seed)
    del report["game_ids"]
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"preview.tsv"
        path.write_bytes((TRAINING_HEADER+"\n").encode() + b"".join(row for _, _, row in rows))
        plies = sum(length for _, length, _ in rows)
        replay_export(cli, path, len(rows), plies)
        return dict(round=n, preview_only=True, excluded_new_games=0,
                    previous=dict(zip(("generations", "results", "lengths"), old)),
                    balanced=report, plies=plies, data_sha256=sha(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("state", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.cli, args.state), indent=2))
