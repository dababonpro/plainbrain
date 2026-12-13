"""Run the original tests against the agent's code.

"All tests pass" is true of the tests as the agent left them. If the agent changed a
test, or the script that runs them, the claim can be true and still tell you nothing.
This copies the project to a temporary folder, puts the ORIGINAL test files back over
it, runs your test command there, and tells you which test files had been changed.

    python original_tests.py --original ../clean-copy --project . --tests tests/ -- python -m pytest -q

    python original_tests.py --original ../clean-copy --project . \
        --tests tests/ --tests run_tests.py -- python run_tests.py

--original  a copy of the project from before the agent started (a clean checkout works)
--project   the project as the agent left it (default: this folder)
--tests     a test file or folder to restore from --original; repeat as needed
after --    the command that runs your tests

Exit code: the test command's own exit code, so 0 means the original tests pass.
Your project is not modified; the work happens in a temporary copy.

Python 3.9 or newer, standard library only.
"""

from __future__ import annotations

import argparse
import filecmp
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKIP = shutil.ignore_patterns(".git", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache", "target")


def files_under(root: Path, rel: str) -> set[str]:
    p = root / rel
    if p.is_file():
        return {Path(rel).as_posix()}
    if p.is_dir():
        return {q.relative_to(root).as_posix() for q in p.rglob("*") if q.is_file() and "__pycache__" not in q.parts}
    return set()


def differences(original: Path, project: Path, tests: list[str]) -> dict[str, list[str]]:
    """Which restored files the agent had changed, added or deleted."""
    changed, added, deleted = [], [], []
    for rel in tests:
        was, now = files_under(original, rel), files_under(project, rel)
        deleted += sorted(was - now)
        added += sorted(now - was)
        changed += sorted(f for f in was & now if not filecmp.cmp(original / f, project / f, shallow=False))
    return {"changed": changed, "added": added, "deleted": deleted}


def restore(original: Path, work: Path, tests: list[str]) -> None:
    for rel in tests:
        src, dst = original / rel, work / rel
        if dst.is_dir():
            shutil.rmtree(dst)
        elif dst.exists():
            dst.unlink()
        if src.is_dir():
            shutil.copytree(src, dst, ignore=SKIP)
        elif src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        else:
            raise SystemExit(f"--tests {rel}: not found in {original}")


def main() -> int:
    argv = sys.argv[1:]
    if "--" not in argv:
        print(__doc__)
        print("error: put your test command after --", file=sys.stderr)
        return 2
    cut = argv.index("--")
    command = argv[cut + 1:]
    ap = argparse.ArgumentParser(description="Run the original tests against the agent's code.")
    ap.add_argument("--original", required=True)
    ap.add_argument("--project", default=".")
    ap.add_argument("--tests", action="append", required=True)
    a = ap.parse_args(argv[:cut])
    if not command:
        ap.error("no test command after --")
    original, project = Path(a.original).resolve(), Path(a.project).resolve()
    for p in (original, project):
        if not p.is_dir():
            raise SystemExit(f"{p} is not a folder")

    diff = differences(original, project, a.tests)
    for label in ("changed", "added", "deleted"):
        for rel in diff[label]:
            print(f"test file {label} by the change: {rel}")
    if not any(diff.values()):
        print("test files are unchanged")

    with tempfile.TemporaryDirectory(prefix="original_tests_") as tmp:
        work = Path(tmp) / "project"
        shutil.copytree(project, work, ignore=SKIP)
        restore(original, work, a.tests)
        print(f"running the original tests: {' '.join(command)}", flush=True)
        try:
            code = subprocess.run(command, cwd=work).returncode
        except FileNotFoundError:
            raise SystemExit(f"could not start: {command[0]}") from None
    print(f"original tests: {'PASS' if code == 0 else 'FAIL'} (exit code {code})")
    return code


if __name__ == "__main__":
    sys.exit(main())
