"""Build a cleanly separated Aşama 1 test run and retain its full output."""

import os
from pathlib import Path
import re
import shlex
import subprocess


EXPECTED_FIXTURES = {
    "Knight endgames": 242,
    "Mixed knight/bishop endgames": 32,
    "Dead pawn walls": 24,
    "Mating positions with blocked pawns": 16,
    "Mates after pawn moves and promotions": 16,
    "Dead pawn walls with a bishop": 4,
    "Dead pawn walls with bishops on both sides": 12,
}

TEST_COUNT = 11


def write_line(report, line):
    print(line, end="", flush=True)
    report.write(line)
    report.flush()


def run_logged(report, command, *, env=None):
    write_line(report, f"\n$ {shlex.join(command)}\n")
    lines = []
    with subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", env=env,
    ) as process:
        for line in process.stdout:
            write_line(report, line)
            lines.append(line)
        result = process.wait()
    if result != 0:
        raise subprocess.CalledProcessError(result, command, output="".join(lines))
    return "".join(lines)


def verify_results(output):
    passed = set(re.findall(
        rf"(?m)^[ \t]*\d+/{TEST_COUNT} Test[ \t]+#\d+: (\S+)[^\n]*[ \t]Passed[ \t]",
        output,
    ))
    if len(passed) != TEST_COUNT:
        raise ValueError(f"{len(passed)}/{TEST_COUNT} CTest hedefi Passed. Rapordaki hedef durumlarını kontrol et.")

    fixtures = {
        name: (int(total), int(resolved), int(undetermined))
        for name, total, resolved, undetermined in re.findall(
            r"(?m)^\d+:[ \t]+(.+?): (\d+) validated fixtures, (\d+) resolved, (\d+) undetermined",
            output,
        )
    }
    for name, expected in EXPECTED_FIXTURES.items():
        result = fixtures.get(name)
        if result != (expected, expected, 0):
            raise ValueError(f"{name}: beklenen {expected} çözülen konum ve 0 belirsiz sonuç. Çıktı: {result}")


def main():
    source = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"],
        text=True,
    ).strip()
    workspace = source.parent
    build = workspace / f"engine-build-{commit[:12]}"
    report_path = workspace / f"phase1-{commit[:12]}.log"
    jobs = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1

    print(f"Aşama 1 raporu: {report_path}", flush=True)
    with report_path.open("w", encoding="utf-8") as report:
        write_line(report, f"Doğrulanan Git kaynağı {commit}\n")
        try:
            run_logged(report, [
                "cmake", "-S", str(source), "-B", str(build),
                "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=ON",
                "-DCHESS_EXTENDED_TESTS=ON",
            ])
            run_logged(report, ["cmake", "--build", str(build), "--parallel", str(jobs)])
            output = run_logged(report, [
                "ctest", "--test-dir", str(build), "--no-tests=error", "--verbose",
                "-L", "^(quick|extended)$",
            ])
            verify_results(output)
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            write_line(report, f"\nAşama 1 test paketi tamamlanmadı: {error}\n")
            return 1
        write_line(report, "\nAşama 1 test paketi: 11/11 Passed, 242 at ve 104 ölü konum örneği, 0 belirsiz.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
