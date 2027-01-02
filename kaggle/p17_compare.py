"""Paired diagnostics only. No promotion or writes to the archive."""
import argparse
import json
from pathlib import Path
import subprocess
import time

from archive import require, publish_bytes
from p8_train import sha
from pilot_evaluation import candidate_score
from p10 import read


def compare(cli, state, out, candidate=None, pairs=2, depth=3, flags=()):
    info = read(state / "rounds/000003/training.json")
    champion = state / "models" / (info["candidate"] + ".bwdl")
    require(sha(champion) == "80cbb1ba3934c98b2a7e1da5c1b4193b05b6cc777035be043ce73b00832ace68",
            "expected P15 champion")
    require(1 <= pairs <= len(info["openings"]), "invalid pair count")
    require(not out.resolve().is_relative_to(state.resolve()), "use a separate output directory")
    out.mkdir(parents=True, exist_ok=False)
    settings = dict(partition="evaluation_internal", cli=sha(cli), champion=sha(champion),
                    candidate=sha(candidate or champion), depth=depth, pairs=pairs,
                    flags=list(flags), search_comparison=candidate is None)
    publish_bytes(out / "settings.json", json.dumps(settings).encode())
    scores = []
    for i, opening in enumerate(info["openings"][:pairs]):
        for white in (True, False):
            models = [candidate or champion, champion]
            if not white:
                models.reverse()
            options = list(flags)
            if candidate is None:
                options.append("--black-legacy" if white else "--white-legacy")
            cmd = [cli, "self-play", "--model", models[0], "--black-model", models[1],
                   "--seed", opening["seed"], "--seconds", "0", "--max-plies", "20000",
                   "--dead-check", "material", "--exploration-percent", "0", "--depth", str(depth),
                   *options, "--moves", *opening["moves"]]
            start = time.monotonic()
            game = json.loads(subprocess.check_output(cmd))
            game.update(seconds=time.monotonic()-start, opening=opening, candidate_white=white)
            publish_bytes(out / f"{i:04d}-{int(white)}.json", json.dumps(game).encode())
            require(game["status"] == "complete", "unfinished game")
            scores.append(candidate_score(game["result"], "white" if white else "black"))
    summary = dict(games=len(scores), points=sum(scores), white=sum(scores[::2]), black=sum(scores[1::2]))
    publish_bytes(out / "summary.json", json.dumps(summary).encode())
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cli", "state", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--pairs", type=int, default=2)
    parser.add_argument("--depth", type=int, default=3, choices=(3, 4, 5))
    parser.add_argument("--tt", action="store_true")
    parser.add_argument("--iterative", action="store_true")
    parser.add_argument("--qdepth", type=int, choices=range(5), default=0)
    args = parser.parse_args()
    flags = ["--qdepth", str(args.qdepth)]
    if args.tt:
        flags.append("--tt")
    if args.iterative:
        flags.append("--iterative")
    print(compare(args.cli, args.state, args.out, args.candidate, args.pairs, args.depth, flags))
