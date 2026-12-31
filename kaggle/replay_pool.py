"""P13 deterministic rehearsal from archived self-play, without retaining search traces."""
from collections import Counter, defaultdict, deque
import hashlib
import heapq
import json
import re

from archive import require
from pilot_dataset import Dataset, export_games, game_trajectory


def length_band(plies):
    return "1-79" if plies < 80 else "80-159" if plies < 160 else "160+"


def trajectory_id(game):
    data = json.dumps(game_trajectory(game), separators=(",", ":")).encode()
    return hashlib.sha256(data).digest()


def rank(seed, label):
    return int.from_bytes(hashlib.sha256(f"{seed}:{label}".encode()).digest(), "big")


def alternate(groups, seed):
    """Take one item per nonempty group per pass, redistributing exhausted quotas."""
    order = sorted(groups, key=lambda name: rank(seed, name))
    active = deque(iter(groups[name]) for name in order)
    while active:
        items = active.popleft()
        item = next(items, None)
        if item is not None:
            yield item
            active.append(items)


def select_replay(games, excluded, limit, seed):
    """Return compact TSV rows and an auditable selection in training order."""
    require(limit > 0, "invalid replay budget")
    seen = set(excluded)
    buckets = defaultdict(list)
    scanned = 0
    for game in games:
        scanned += 1
        player = game["players"]["white"]["model_id"]
        require(game["partition"] == "self_play" and game["status"] == "complete"
                and game["players"]["black"]["model_id"] == player
                and re.fullmatch(r"wdl-v1-sha256-[0-9a-f]{64}", player)
                and game["result"] in ("1-0", "0-1", "1/2-1/2"), "invalid replay source")
        key = trajectory_id(game)
        if key in seen:
            continue
        seen.add(key)
        generation = player.removeprefix("wdl-v1-sha256-")
        group = (generation, game["result"], length_band(game["ply_count"]))
        bucket = buckets[group]
        priority = -rank(seed, key.hex())
        # A bucket cannot supply more than the entire budget.
        if len(bucket) == limit and priority <= bucket[0][0]:
            continue
        row = export_games(Dataset([game], [], {})).split(b"\n", 1)[1]
        entry = (priority, key, game["game_id"], group, game["ply_count"], row)
        if len(bucket) < limit:
            heapq.heappush(bucket, entry)
        else:
            heapq.heapreplace(bucket, entry)

    generations = defaultdict(lambda: defaultdict(dict))
    for (generation, result, band), bucket in buckets.items():
        generations[generation][result][band] = sorted(bucket, reverse=True)
    streams = {}
    for generation, outcomes in generations.items():
        streams[generation] = alternate(
            {result: alternate(bands, f"{seed}:{generation}:{result}")
             for result, bands in outcomes.items()}, f"{seed}:{generation}")
    selected = []
    counts = [Counter() for _ in range(3)]
    for _, _, game_id, group, plies, row in alternate(streams, seed):
        selected.append((game_id, plies, row))
        for counter, name in zip(counts, group):
            counter[name] += 1
        if len(selected) == limit:
            break
    require(len(selected) == limit, "insufficient distinct replay games")
    report = dict(seed=seed, scanned=scanned, eligible=len(seen)-len(excluded),
                  generations=dict(counts[0]), results=dict(counts[1]), lengths=dict(counts[2]),
                  game_ids=[item[0] for item in selected])
    return selected, report
