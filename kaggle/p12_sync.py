"""P12 checkpoint transport and progress. A dedicated checkout per worker is required."""
import json
import os
from pathlib import Path
import subprocess
import time

from archive import require


class Superseded(RuntimeError):
    """Another worker has taken responsibility. Preserve this checkout offline."""


def exchange(state, git_env=None, *, number=None, role=None, retries=5, read_only=False):
    """Publish immutable checkpoints via fast-forward pushes. Never force a stale tip."""
    state = Path(state)
    env = dict(os.environ if git_env is None else git_env, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true")

    def git(*args, check=True):
        return subprocess.run(["git", "-C", state, "-c", "user.name=Bilge",
                               "-c", "user.email=bilge@localhost", *args], check=check, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)

    require(git("branch", "--show-current").stdout.strip() == "p10" and
            Path(git("rev-parse", "--show-toplevel").stdout.strip()).resolve() == state.resolve(),
            "use a dedicated p10 checkout")
    require(not git("ls-files", "-u").stdout, "resolve existing conflicts before checkpointing")
    if not read_only:
        paths = [x for x in ("rounds", "models") if (state / x).is_dir()]
        if paths:
            git("add", "--", *paths)
        staged = git("diff", "--cached", "--name-only", "-z").stdout.split("\0")
        require(all(not p or p.startswith(("rounds/", "models/")) for p in staged),
                "unrelated staged changes in archive")
        if any(staged):
            git("commit", "-m", "Bilge checkpoint")

    def network(*args):
        try:
            return git(*args, check=False).returncode == 0
        except subprocess.TimeoutExpired:
            return False

    for attempt in range(retries):
        if attempt:
            delay = min(30, 2**(attempt-1))
            print(f"archive retry {attempt}/{retries-1} in {delay}s", flush=True)
            time.sleep(delay)
        if not network("fetch", "--no-tags", "origin", "refs/heads/p10"):
            continue
        remote = git("rev-parse", "FETCH_HEAD").stdout.strip()
        if read_only:
            require(git("merge-base", "--is-ancestor", "HEAD", remote, check=False).returncode == 0,
                    "use a separate, synchronized checkout to monitor the archive")
            git("merge", "--ff-only", remote)
            return
        ahead = git("rev-list", "--count", remote+"..HEAD").stdout.strip() != "0"
        if ahead:
            modified = git("diff", "--name-only", "--no-renames", "--diff-filter=a",
                           remote+"...HEAD", "--", "models").stdout
            require(not modified, "refusing to overwrite archived models")
        if number is not None:
            prefix = f"rounds/{number:06d}/"
            marker = prefix + "takeover.json"
            names = git("ls-tree", "-r", "--name-only", remote, "--", marker,
                        prefix+"decision.json").stdout.splitlines()
            if marker in names:
                winner = json.loads(git("show", remote+":"+marker).stdout)["role"]
                if winner != role and (ahead or prefix+"decision.json" not in names):
                    raise Superseded(f"{winner} took over round {number}; local work preserved")
            if prefix+"decision.json" in names and ahead:
                raise Superseded(f"round {number} already sealed; local work preserved")
            if ahead:
                changed = git("diff", "--name-only", "-z", remote+"...HEAD").stdout.split("\0")
                require(all(not p or p.startswith((prefix, "models/")) for p in changed),
                        "unpublished changes from another round; resume that round first")
                removed = git("diff", "--name-only", "--diff-filter=D", "--no-renames", remote+"...HEAD")
                require(not removed.stdout, "refusing to publish checkpoint deletions")
        if not ahead:
            git("merge", "--ff-only", remote)
            return
        if git("merge-base", "--is-ancestor", remote, "HEAD", check=False).returncode:
            try:
                git("rebase", remote)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                git("rebase", "--abort", check=False)
                raise RuntimeError("conflicting checkpoints; original commits preserved") from error
        if network("push", "origin", "HEAD:refs/heads/p10"):
            return
    raise ConnectionError("archive unavailable; local checkpoints retained")


def progress(directory, cfg, size):
    """Count published files only. Final validity is checked separately by P11."""
    def count(group, width, limit):
        return sum(1 for p in (directory/group).glob("*.gz") if len(p.stem) == width
                   and p.stem.isdecimal() and int(p.stem) < limit and p.is_file())

    games = size * count("games", 5, cfg["games"]//size)
    matches = 2 * count("pairs", 4, cfg["pairs"])
    trained = (directory/"training.json").is_file()
    done = (directory/"decision.json").is_file()
    if done:
        phase = "complete"
    elif games < cfg["games"]:
        phase = "self_play"
    elif not trained:
        phase = "training"
    elif matches < 2*cfg["pairs"]:
        phase = "evaluation"
    else:
        phase = "verification"
    marker = directory/"takeover.json"
    return dict(round=cfg["round"], phase=phase, games=games, games_total=cfg["games"],
                matches=matches, matches_total=2*cfg["pairs"],
                takeover=json.loads(marker.read_bytes())["role"] if marker.exists() else None)


class IdleTimer:
    """Measure unchanged remote work using the waiting worker's monotonic clock."""
    def __init__(self, seconds):
        self.seconds = seconds
        self.last = None

    def stalled(self, status, now):
        key = (status["phase"], status["games"], status["matches"])
        if key != self.last:
            self.last = key
            self.since = now
        # Training and final auditing can run for minutes without producing a file.
        grace = 3 if status["phase"] in ("training", "verification") else 1
        return self.seconds > 0 and now-self.since >= self.seconds * grace
