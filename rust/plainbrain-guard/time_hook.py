"""Time your hook: how much of a hook's wait is the language starting up?

Runs three things as brand-new programs, the way an agent runs a command hook:

  1. an empty Python program (``python -c pass``)
  2. the Python inbox guard
  3. the optional Rust guard, if you have built it

and prints the median of each. If the empty program takes most of the guard's
time, startup is the cost, and a native build is what removes it.

The request it sends is a harmless shell command (``echo hello``). The guard
only answers allow or deny; nothing is written.

    python rust/plainbrain-guard/time_hook.py
    python rust/plainbrain-guard/time_hook.py --runs 50
    python rust/plainbrain-guard/time_hook.py --hook "python path/to/your_hook.py"

Downloaded only this file? It still works on your own Python script:

    python time_hook.py --hook "python path/to/your_script.py"

Numbers are for your machine at the moment you run it. Close heavy programs first.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PY_GUARD = REPO / "scripts" / "inbox_guard.py"
RS_GUARD = HERE / "bin" / ("plainbrain_guard.exe" if os.name == "nt" else "plainbrain_guard")
WARMUP = 3
PAYLOAD = json.dumps(
    {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": "echo hello"},
        "cwd": str(REPO),
    }
).encode("utf-8")


def run_once(cmd: list[str], env: dict[str, str]) -> float:
    start = time.perf_counter()
    subprocess.run(cmd, input=PAYLOAD, capture_output=True, env=env, check=False)
    return (time.perf_counter() - start) * 1000


def measure(cases: list[tuple[str, list[str], dict[str, str]]], runs: int) -> dict[str, list[float]]:
    """Time the cases in turn, round by round, so a busy moment hits all of them alike."""
    times: dict[str, list[float]] = {name: [] for name, _, _ in cases}
    for round_no in range(WARMUP + runs):
        for name, cmd, env in cases:
            ms = run_once(cmd, env)
            if round_no >= WARMUP:
                times[name].append(ms)
    return times


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Time an empty program against your hook.")
    parser.add_argument("--runs", type=int, default=30, help="timed runs per case (default 30)")
    parser.add_argument("--hook", help="a command of your own to time, in quotes")
    args = parser.parse_args(argv)
    if args.runs < 5:
        parser.error("--runs must be 5 or more")
    have_guard = PY_GUARD.exists()
    if not have_guard and not args.hook:
        parser.error(
            "this copy is not inside a Plainbrain checkout, so there is no guard to time. "
            'Pass your own command: --hook "python path/to/your_script.py"'
        )

    base_env = dict(os.environ)
    python_only = {**base_env, "PLAINBRAIN_HOOKS_IMPL": "python"}
    cases: list[tuple[str, list[str], dict[str, str]]] = [
        ("empty Python program", [sys.executable, "-c", "pass"], base_env),
    ]
    if have_guard:
        cases.append(("Python guard", [sys.executable, str(PY_GUARD)], python_only))
    if have_guard and RS_GUARD.exists():
        cases.append(("Rust guard", [str(RS_GUARD)], base_env))
    if args.hook:
        cases.append(("your hook", shlex.split(args.hook, posix=os.name != "nt"), base_env))

    times = measure(cases, args.runs)
    median = {name: statistics.median(values) for name, values in times.items()}

    print(f"Each case started {args.runs} times as a new program (after {WARMUP} warm-up runs).")
    print(f"Python {sys.version.split()[0]} on {sys.platform}.")
    print()
    print(f"{'case':<24}{'median ms':>10}{'min':>9}{'p95':>9}")
    for name, values in times.items():
        print(f"{name:<24}{median[name]:>10.1f}{min(values):>9.1f}{percentile(values, 0.95):>9.1f}")
    print()

    empty = median["empty Python program"]
    if "Python guard" in median:
        guard = median["Python guard"]
        print(f"An empty Python program takes {round(100 * empty / guard)}% of the Python guard's time.")
        if median.get("Rust guard"):
            print(f"The Rust guard is {guard / median['Rust guard']:.1f}x faster to start and answer.")
        else:
            print("No Rust guard found in bin/. Build it (see README.md here) to compare.")
    if "your hook" in median:
        yours = median["your hook"]
        print(f"An empty Python program takes {round(100 * empty / yours)}% of your hook's time.")
        print("That comparison only means something if your hook is a Python program.")
    if any(percentile(v, 0.95) > 1.5 * statistics.median(v) for v in times.values()):
        print("Timings were uneven (p95 over 1.5x the median). Close other programs and run it again.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
