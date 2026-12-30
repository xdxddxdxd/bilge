"""Offline P5/P6 throughput and P0/P5/P6 decision parity on the P0 seeds."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import resource
import subprocess
import sys
import time


def check(ok, message):
    if not ok:
        raise ValueError(message)


def generate(source, cli, baseline, jobs, output):
    sys.path[:0] = [str(source / "tests"), str(source / "kaggle")]
    import bulk_selfplay as bulk
    from p0_tests import BulkArchive, SOURCE_COMMIT
    archive = BulkArchive()
    archive.put_baseline(baseline.read_bytes())
    path = next(p for p in archive.manifests if p.endswith("config.json"))
    archive.manifests[f"self-play/{bulk.MODEL_SERIES}/config.json"] = archive.manifests.pop(path)
    raw = {}
    original = subprocess.check_output

    def capture(cmd, **kwargs):
        data = original(cmd, **kwargs)
        raw[int(cmd[cmd.index("--seed") + 1])] = data
        return data

    def cpu():
        return sum(r.ru_utime + r.ru_stime for r in
                   (resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)))

    settings = bulk.BulkOptions()
    output.mkdir()
    start_cpu = cpu()
    started = time.perf_counter()
    subprocess.check_output = capture
    try:
        result = bulk.generate(cli, archive, "main", SOURCE_COMMIT, output, settings, jobs)
    finally:
        subprocess.check_output = original
    elapsed = time.perf_counter() - started
    used = cpu() - start_cpu
    seeds = range(settings.base_seed, settings.base_seed + settings.games)
    check(set(raw) == set(seeds) and result["games"] == 1000 and archive.uploads == 20, "incomplete run")
    summary = {k: result[k] for k in ("games", "plies", "results", "terminations", "jobs")}
    summary.update(wall_seconds=elapsed, cpu_seconds=used, cpu_cores=used / elapsed,
                   games_per_second=settings.games / elapsed, shards=archive.uploads,
                   compressed_bytes=sum(len(archive.assets[i]) for i in archive.names))
    with gzip.open(output / "games.jsonl.gz", "wt") as stream:
        for seed in seeds:
            stream.write(raw[seed].strip() + "\n")
    (output / "summary.json").write_text(json.dumps(summary))


def compare(output, engines, candidate, jobs):
    summaries = [json.loads((output / label / "summary.json").read_text()) for label in ("p5", "p6")]
    positions = []
    seen = set()
    nodes = 0
    with gzip.open(output / "p5/games.jsonl.gz") as old, gzip.open(output / "p6/games.jsonl.gz") as new:
        for index, (left, right) in enumerate(zip(old, new, strict=True)):
            game = json.loads(left)
            check(game == json.loads(right) and game["status"] == "complete", f"game mismatch {index}")
            moves = game["moves"]
            nodes += sum(m.get("search", {}).get("nodes", 0) for m in moves)
            # Select one reproducible pre-move position per game, keeping full history.
            for offset in range(len(moves)):
                ply = (index * 7919 + 17 + offset) % len(moves)
                prefix = tuple(m["uci"] for m in moves[:ply])
                if prefix not in seen:
                    seen.add(prefix)
                    positions.append(prefix)
                    break
    check(len(positions) == 1000, "missing games")

    def probe(prefix):
        rows = []
        for engine in engines:
            cmd = [str(engine), "search", "--model", str(candidate), "--dead-check", "material"]
            if prefix:
                cmd.extend(["--moves", *prefix])
            text = subprocess.check_output(cmd, text=True)
            rows.append(dict(line.split("=", 1) for line in text.splitlines()))
        counts = [int(row.pop("nodes")) for row in rows]
        check(rows[0] == rows[1] == rows[2] and "score" in rows[0] and counts[1] == counts[2],
              f"analysis mismatch {prefix}: {rows}")
        return {"analysis": rows[0], "nodes": counts, "ply": len(prefix)}

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        probes = list(pool.map(probe, positions))
    (output / "analysis.json").write_text(json.dumps(probes))
    report = {"p5": summaries[0], "p6": summaries[1], "base_seed": 1000000,
              "p6_over_p5": summaries[0]["wall_seconds"] / summaries[1]["wall_seconds"],
              "identical_games": len(positions), "nodes_per_version": nodes,
              "candidate_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
              "identical_analyses": len(probes), "unique_prefixes": len(set(map(tuple, positions))),
              "analysis_nodes_p0_p5_p6": [sum(p["nodes"][i] for p in probes) for i in range(3)]}
    (output / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("jobs", type=int)
    parser.add_argument("model", type=Path)
    parser.add_argument("engines", nargs="+", type=Path)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    if args.source and len(args.engines) == 1:
        generate(args.source, args.engines[0], args.model, args.jobs, args.output)
    elif not args.source and len(args.engines) == 3:
        compare(args.output, args.engines, args.model, args.jobs)
    else:
        parser.error("use --source and one CLI for generation, or P0 P5 P6 CLIs for comparison")
