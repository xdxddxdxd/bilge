"""Validate Bilge's planning, rules, search, and model from a single Git revision."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from run_phase1 import run_logged, verify_results, write_line
from run_phase3 import generate_baseline


PLAN_DOCUMENTS = ("DATA_SCHEMA.md", "ARCHITECTURE.md", "TESTING.md", "DECISIONS.md")


def source_commit(source):
    return subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()


def verify_source(source, commit):
    clean = subprocess.run(["git", "-C", str(source), "diff", "--quiet", "HEAD", "--"], check=False)
    if clean.returncode != 0 or source_commit(source) != commit:
        raise ValueError("Toplu doğrulama için aynı, değiştirilmemiş Git sürümü gerekir.")


def compare_legal_moves(report, source, build, report_path, commit):
    with tempfile.TemporaryDirectory(dir=report_path.parent) as dependencies:
        run_logged(report, [
            sys.executable, "-m", "pip", "--disable-pip-version-check", "install", "--no-deps",
            "--target", dependencies, "chess==1.11.2",
        ])
        run_logged(report, [
            sys.executable, "-B", str(source / "tests" / "compare_legal_moves.py"),
            "--probe", str(build / "chess_legal_probe"), "--source-commit", commit,
            "--report", str(report_path),
        ], env={**os.environ, "PYTHONPATH": dependencies})


def main():
    source = Path(__file__).resolve().parents[1]
    commit = source_commit(source)
    workspace = source.parent
    build = workspace / f"engine-build-acceptance-{commit[:12]}"
    report_path = workspace / f"acceptance-{commit[:12]}.log"
    legal_report = workspace / f"legal-moves-{commit[:12]}.json"
    checkpoint = workspace / f"phase3-{commit[:12]}-seed-1.bwdl"
    jobs = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    ctest = ["ctest", "--test-dir", str(build), "--no-tests=error", "--verbose", "-L"]
    started = time.perf_counter()

    print(f"Aşama 0–3 raporu: {report_path}", flush=True)
    with report_path.open("w", encoding="utf-8") as report:
        write_line(report, f"Doğrulanan Git kaynağı {commit}\n")
        try:
            verify_source(source, commit)
            for document in PLAN_DOCUMENTS:
                if not (source / document).read_text(encoding="utf-8").strip():
                    raise ValueError(f"Aşama 0 belgesi boş: {document}")
            write_line(report, "Aşama 0 plan belgeleri: 4/4 mevcut.\n")

            run_logged(report, [
                "cmake", "-S", str(source), "-B", str(build),
                "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=ON", "-DCHESS_EXTENDED_TESTS=ON",
            ])
            run_logged(report, [
                "cmake", "--build", str(build), "--parallel", str(jobs), "--target", "all", "chess_legal_probe",
            ])
            verify_results(run_logged(report, [*ctest, "^(quick|extended)$"]))
            compare_legal_moves(report, source, build, legal_report, commit)
            write_line(report, "Aşama 1 kural paketi: 11/11 Passed; bağımsız hamle karşılaştırması geçti.\n")

            run_logged(report, [*ctest, "^search$"])
            write_line(report, "Aşama 2 arama paketi geçti.\n")

            run_logged(report, [*ctest, "^model$"])
            generate_baseline(report, build / "chess_cli", checkpoint)
            write_line(report, "Aşama 3 model paketi ve checkpoint denemesi geçti.\n")
            verify_source(source, commit)
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            write_line(report, f"\nAşama 0–3 toplu doğrulaması tamamlanmadı: {error}\n")
            return 1

        elapsed = time.perf_counter() - started
        write_line(report, f"\nAşama 0–3 toplu doğrulaması geçti. Toplam süre: {elapsed:.2f} saniye.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
