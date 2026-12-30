"""Run in a private notebook with Internet enabled and BILGE_ARCHIVE_TOKEN granted."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ARCHIVE = "https://github.com/xdxddxdxd/bilge-archive.git"


def secret(role):
    if role == "colab":
        from google.colab import userdata
        return userdata.get("BILGE_ARCHIVE_TOKEN")
    from kaggle_secrets import UserSecretsClient
    return UserSecretsClient().get_secret("BILGE_ARCHIVE_TOKEN")


def checkout(state, env):
    """A failed first connection must not leave a partial checkout at the target."""
    if state.exists():
        return
    state.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(5):
        if attempt:
            time.sleep(2**(attempt-1))
        with tempfile.TemporaryDirectory(dir=state.parent) as temp:
            clone = Path(temp) / "checkout"
            try:
                subprocess.run(["git", "clone", "--single-branch", "--branch", "p10",
                                ARCHIVE, clone], check=True, env=env, timeout=300)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                if attempt == 4:
                    raise
                continue
            clone.rename(state)
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("kaggle", "colab"))
    parser.add_argument("cli", type=Path)
    parser.add_argument("state", type=Path)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--takeover-after", type=int, default=300)
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        ask = Path(tmp) / "askpass"
        ask.write_text('#!/bin/sh\ncase "$1" in\n'
                       '  *Username*) echo x-access-token ;;\n'
                       '  *Password*) printf "%s\\n" "$BILGE_ARCHIVE_TOKEN" ;;\n'
                       '  *) exit 1 ;;\nesac\n')
        ask.chmod(0o700)
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS=str(ask), LC_ALL="C",
                   GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="credential.helper",
                   GIT_CONFIG_VALUE_0="", BILGE_ARCHIVE_TOKEN=secret(args.role))
        checkout(args.state, env)
        for option in ("--push", "--fetch"):
            flags = ["--push"] if option == "--push" else []
            url = subprocess.check_output(["git", "-C", args.state, "remote", "get-url",
                                           *flags, "origin"], text=True).strip()
            if url != ARCHIVE:
                raise ValueError("wrong archive")
        jobs = min(len(os.sched_getaffinity(0)), 4 if args.role == "kaggle" else 2)
        if min(args.start, args.rounds, jobs) <= 0:
            parser.error("invalid start, rounds or CPU count")
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            from p10 import SIZE, cycle, exchange, folder, progress, read
            if args.status:
                exchange(args.state, env, read_only=True)
                directory = folder(args.state, args.start)
                print(json.dumps(progress(directory, read(directory / "plan.json"), SIZE)))
                return
            for n in range(args.start, args.start + args.rounds):
                cycle(args.cli, args.state, n, not args.full, args.role, jobs, True, 36000, git_env=env,
                      takeover_after=args.takeover_after)
        finally:
            sys.path.pop(0)


if __name__ == "__main__":
    main()
