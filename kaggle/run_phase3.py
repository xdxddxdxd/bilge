"""Validate the WDL model and produce the seeded baseline checkpoint."""

import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

from run_phase1 import run_logged, write_line


def generate_baseline(report, cli, checkpoint):
    with tempfile.TemporaryDirectory(dir=checkpoint.parent) as directory:
        candidate = Path(directory) / checkpoint.name
        run_logged(report, [str(cli), "model", "init", "1", str(candidate)])
        content = candidate.read_bytes()
        try:
            os.link(candidate, checkpoint)
        except FileExistsError:
            if checkpoint.read_bytes() != content:
                raise ValueError(f"Mevcut başlangıç modeli farklı: {checkpoint}") from None
    write_line(report, f"Başlangıç modeli {checkpoint}\n")
    write_line(report, f"SHA-256 {hashlib.sha256(content).hexdigest()}\n")
    run_logged(report, [str(cli), "model", "predict", str(checkpoint)])


def main():
    source = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    workspace = source.parent
    build = workspace / f"engine-build-phase3-{commit[:12]}"
    report_path = workspace / f"phase3-{commit[:12]}.log"
    checkpoint = workspace / f"phase3-{commit[:12]}-seed-1.bwdl"
    jobs = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1

    print(f"Aşama 3 raporu: {report_path}", flush=True)
    with report_path.open("w", encoding="utf-8") as report:
        write_line(report, f"Doğrulanan Git kaynağı {commit}\n")
        try:
            run_logged(report, [
                "cmake", "-S", str(source), "-B", str(build),
                "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=ON", "-DCHESS_EXTENDED_TESTS=OFF",
            ])
            run_logged(report, [
                "cmake", "--build", str(build), "--parallel", str(jobs),
                "--target", "chess_cli", "chess_model_tests",
            ])
            run_logged(report, [
                "ctest", "--test-dir", str(build), "--no-tests=error", "--verbose", "-L", "^model$",
            ])
            generate_baseline(report, build / "chess_cli", checkpoint)
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            write_line(report, f"\nAşama 3 model doğrulaması tamamlanmadı: {error}\n")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
