"""Run the Aşama 2 search comparison and retain the CTest report."""

import os
from pathlib import Path
import subprocess

from run_phase1 import run_logged, write_line


def main():
    source = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True,
    ).strip()
    workspace = source.parent
    build = workspace / f"engine-build-phase2-{commit[:12]}"
    report_path = workspace / f"phase2-{commit[:12]}.log"
    jobs = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1

    print(f"Aşama 2 raporu: {report_path}", flush=True)
    with report_path.open("w", encoding="utf-8") as report:
        write_line(report, f"Doğrulanan Git kaynağı {commit}\n")
        try:
            run_logged(report, [
                "cmake", "-S", str(source), "-B", str(build),
                "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=ON",
                "-DCHESS_EXTENDED_TESTS=OFF",
            ])
            run_logged(report, [
                "cmake", "--build", str(build), "--parallel", str(jobs),
                "--target", "chess_cli", "chess_search_tests",
            ])
            run_logged(report, [
                "ctest", "--test-dir", str(build), "--no-tests=error", "--verbose", "-L", "^search$",
            ])
        except (OSError, subprocess.CalledProcessError) as error:
            write_line(report, f"\nAşama 2 arama testleri tamamlanmadı: {error}\n")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
