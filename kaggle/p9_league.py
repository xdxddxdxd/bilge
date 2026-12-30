"""Play a frozen P8 challenger against the P0 parent on the P8 match openings."""
import argparse
import gzip
import json
import os
from pathlib import Path

from archive import require
from p8_train import PARENT, sha, steps
from p8_evaluate import tournament


def run(cli, parent, folder, previous, out, commit, jobs):
    match = json.loads((previous / "report.json").read_text())
    challenger = json.loads((folder / "report.json").read_text())
    arm = challenger["depth"]
    model = folder / "candidate.bwdl"
    require(arm in (4, 5) and challenger == match["training"][str(arm)], "wrong P8 training report")
    require(sha(parent) == challenger["parent_sha256"] == PARENT and
            sha(model) == challenger["training"]["model_sha256"] and
            steps(model) == challenger["training"]["training_steps"], "wrong model")
    require(sha(previous / "matches.jsonl.gz") == match["matches_sha256"], "wrong P8 games")
    with gzip.open(previous / "matches.jsonl.gz", "rt") as stream:
        records = [(g["opening"], g["white_arm"]) for g in map(json.loads, stream)]
    openings = json.loads((previous / "openings.json").read_text())
    require(records == [(o, w) for o in openings for w in (4, 5)] and
            len({o["position_key"] for o in openings}) == 200, "wrong P8 openings")
    out.mkdir(parents=True, exist_ok=False)
    (out / "openings.json").write_text(json.dumps(openings))
    reports = {0: {"training": {"model_sha256": PARENT, "training_steps": steps(parent)}}, arm: challenger}
    tournament(cli, {0: parent, arm: model}, reports, openings, out, jobs, commit,
               arms=(arm, 0), comparisons=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cli", "parent", "folder", "previous", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("commit")
    parser.add_argument("--jobs", type=int, default=len(os.sched_getaffinity(0)))
    args = parser.parse_args()
    run(args.cli.resolve(), args.parent, args.folder, args.previous, args.out, args.commit, args.jobs)
