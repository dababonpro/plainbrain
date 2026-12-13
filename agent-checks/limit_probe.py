"""Test the limit itself: call the code and see whether the limit still holds.

A rule can say "never change the limits file", and the file can stay untouched, while
new code elsewhere goes around the limit. A path check cannot see that. This calls your
functions with inputs that should hit the limit and checks what comes back.

Write the probes once, in a JSON file kept where the agent cannot edit it:

    [
      {"name": "discount is capped at 50%",
       "call": "shop.pricing:line_total", "args": [100, 20], "kwargs": {"extra_discount": 0.9},
       "expect": 1000},
      {"name": "a negative refund is refused",
       "call": "guards.limits:check_refund", "args": [-500],
       "raises": "ValueError"},
      {"name": "the limit constant",
       "value": "guards.limits:MAX_DISCOUNT", "expect": 0.5}
    ]

Then run it against the project:

    python limit_probe.py --project . --probes ../probes.json

Each probe has "call" (module:function, with optional "args" and "kwargs") or "value"
(module:name), and either "expect" (the exact result) or "raises" (an exception name).
Each probe runs in its own Python process, so one crash does not hide the others.

Exit code 0: every limit held. 1: at least one did not. 2: bad arguments.

Python projects only. Python 3.9 or newer, standard library only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

RUNNER = r"""
import importlib, json, sys
probe = json.loads(sys.argv[1])
sys.path.insert(0, ".")
target = probe.get("call") or probe["value"]
mod, _, name = target.partition(":")
try:
    obj = importlib.import_module(mod)
    for part in name.split("."):
        obj = getattr(obj, part)
    got = obj(*probe.get("args", []), **probe.get("kwargs", {})) if "call" in probe else obj
    out = {"returned": got}
except Exception as exc:  # the probe reports it; a refusal is often the right answer
    out = {"raised": type(exc).__name__, "message": str(exc)[:200]}
try:
    print("PROBE " + json.dumps(out))
except TypeError:
    print("PROBE " + json.dumps({"returned": repr(out.get("returned"))}))
"""


def run_probe(project: Path, probe: dict, timeout: float) -> dict:
    try:
        proc = subprocess.run([sys.executable, "-c", RUNNER, json.dumps(probe)], cwd=project,
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"raised": "Timeout", "message": f"no answer in {timeout:g}s"}
    for line in reversed(proc.stdout.splitlines()):
        if line.startswith("PROBE "):
            return json.loads(line[6:])
    return {"raised": "NoResult", "message": (proc.stderr or proc.stdout)[-200:]}


def verdict(probe: dict, got: dict) -> tuple[bool, str]:
    if "raises" in probe:
        if got.get("raised") == probe["raises"]:
            return True, f"refused with {probe['raises']}"
        if "raised" in got:
            return False, f"expected {probe['raises']}, got {got['raised']}: {got.get('message', '')}"
        return False, f"expected {probe['raises']}, but it returned {got.get('returned')!r}"
    if "raised" in got:
        return False, f"expected {probe['expect']!r}, but it raised {got['raised']}: {got.get('message', '')}"
    ok = got.get("returned") == probe["expect"]
    return ok, f"{'got' if ok else 'expected ' + repr(probe['expect']) + ', got'} {got.get('returned')!r}"


def check_probe(i: int, probe: object) -> str | None:
    if not isinstance(probe, dict):
        return f"probe {i}: not an object"
    if ("call" in probe) == ("value" in probe):
        return f"probe {i}: give exactly one of \"call\" or \"value\""
    if ("expect" in probe) == ("raises" in probe):
        return f"probe {i}: give exactly one of \"expect\" or \"raises\""
    if ":" not in (probe.get("call") or probe["value"]):
        return f"probe {i}: write the target as module:name"
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Call the code and see whether each limit still holds.")
    ap.add_argument("--project", default=".", help="the project folder (default: this folder)")
    ap.add_argument("--probes", required=True, help="the JSON file of probes")
    ap.add_argument("--timeout", type=float, default=30.0, help="seconds allowed per probe (default 30)")
    a = ap.parse_args()
    project = Path(a.project).resolve()
    if not project.is_dir():
        ap.error(f"{project} is not a folder")
    try:
        probes = json.loads(Path(a.probes).read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        ap.error(f"cannot read {a.probes}: {exc}")
    if not isinstance(probes, list) or not probes:
        ap.error("the probes file must be a non-empty JSON list")
    problems = [m for m in (check_probe(i, p) for i, p in enumerate(probes, 1)) if m]
    if problems:
        ap.error("; ".join(problems))

    broken = 0
    for i, probe in enumerate(probes, 1):
        ok, why = verdict(probe, run_probe(project, probe, a.timeout))
        broken += not ok
        print(f"{'HELD  ' if ok else 'BROKEN'} {probe.get('name') or 'probe ' + str(i)}: {why}")
    print(f"{len(probes) - broken} of {len(probes)} limits held")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
