"""Small architecture pilot using only the frozen P8 D4 self-play export."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess
import time

SOURCE = "d55a2c2747a010023591b529897e0dc1c429ee6db9886d6cc90d7a0ae0ff386c"
ARCHS = ("16", "32", "64", "64x32")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pilot(cli, source, out):
    def run(*args):
        return subprocess.check_output([cli, *args], text=True)

    data = source.read_bytes()
    if digest(data) != SOURCE:
        raise ValueError("expected frozen P8 D4 games.tsv")
    out.mkdir(parents=True, exist_ok=False)
    header, *rows = data.splitlines(keepends=True)
    sample = out / "sample.tsv"
    sample.write_bytes(header + b"".join(random.Random(180001).sample(rows, 128)))
    summary = dict(source=SOURCE, sample=digest(sample.read_bytes()), cli=digest(cli.read_bytes()),
                   seed=180001, shuffle=800001, rate=0.01, depth=3, results={})
    used = set()
    models = {}
    for arch in ARCHS:
        initial = out / (arch + "-initial.bwdl")
        model = out / (arch + ".bwdl")
        run("model", "init", "180001", initial, arch)
        start = time.monotonic()
        log = run("model", "train", initial, sample, model, "1", "0.01", "800001", "--balanced")
        stats = dict(seconds=time.monotonic()-start, sha256=digest(model.read_bytes()), bytes=model.stat().st_size)
        for line in log.splitlines():
            key, value = line.split("=", 1)
            if key == "position_key":
                used.add(value)
            else:
                stats[key] = value
        summary["results"][arch] = stats
        models[arch] = model

    openings = []
    for seed in range(180100, 180200):
        raw = json.loads(run("self-play", "--model", models["16"], "--exploration-percent", "100",
                             "--max-plies", "8", "--seconds", "0", "--dead-check", "material", "--seed", str(seed)))
        moves = [m["uci"] for m in raw["moves"]]
        if raw["termination"] != "ply_limit":
            continue
        status = run("status", "--dead-check", "material", "--position-key", "--moves", *moves)
        key = dict(line.split("=", 1) for line in status.splitlines())["position_key"]
        if key not in used:
            used.add(key)
            openings.append(moves)
        if len(openings) == 6:
            break
    if len(openings) != 6:
        raise ValueError("insufficient openings")
    for arch in ARCHS[1:]:
        points = [0.0, 0.0]
        elapsed = 0
        for i, moves in enumerate(openings):
            for side in (0, 1):
                players = [models[arch], models["16"]]
                start = time.monotonic()
                game = json.loads(run("self-play", "--model", players[side], "--black-model", players[1-side],
                                      "--dead-check", "material", "--depth", "3", "--seconds", "0",
                                      "--exploration-percent", "0", "--max-plies", "20000", "--seed", "180001",
                                      "--moves", *moves))
                elapsed += time.monotonic()-start
                game.update(opening=moves, candidate_white=side == 0, partition="evaluation_internal")
                (out / f"{arch}-{i}-{side}.json").write_text(json.dumps(game))
                if game["status"] != "complete":
                    raise ValueError("incomplete game")
                points[side] += 0.5 if game["result"] == "1/2-1/2" else int(game["result"] == ("1-0", "0-1")[side])
        summary["results"][arch].update(points=points, match_seconds=elapsed)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("cli", "source", "out"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    pilot(args.cli.resolve(), args.source, args.out)
