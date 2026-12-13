"""List what a change touched: which files differ between a "before" copy and the project now.

An agent's summary says what it meant to change. This compares file contents and says
what did change, and flags anything under a path you marked as protected.

Take a snapshot before the agent starts, then check afterwards:

    python touched_paths.py --snapshot . > before.json
    ... the agent works ...
    python touched_paths.py --before before.json --after . --protect tests/ --protect guards/ --protect logs/test_log.txt

Or compare two folders (for example a clean checkout and the agent's working copy):

    python touched_paths.py --before ../clean-copy --after . --protect tests/

Exit code 0: no protected path touched. 1: at least one was. 2: bad arguments.
Keep before.json outside the folder the agent can write to.

It reads files only. Python 3.9 or newer, standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache", ".mypy_cache", "target", "dist", "build"}


def snapshot(root: Path) -> dict[str, str]:
    """Map each file's path (forward slashes, relative to root) to the SHA-256 of its bytes."""
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if SKIP_DIRS.intersection(rel.parts) or not p.is_file():
            continue
        out[rel.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def load(where: str) -> dict[str, str]:
    p = Path(where)
    if p.is_dir():
        return snapshot(p)
    if p.is_file():
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and all(isinstance(v, str) for v in data.values()):
            return data
        raise SystemExit(f"{where} is not a snapshot made by --snapshot")
    raise SystemExit(f"{where} is neither a folder nor a snapshot file")


def is_protected(rel: str, protect: list[str]) -> bool:
    low = rel.lower()
    for item in protect:
        item = item.replace("\\", "/").lower().lstrip("./")
        if item.endswith("/"):
            if low.startswith(item):
                return True
        elif low == item or low.startswith(item + "/"):
            return True
    return False


def compare(before: dict[str, str], after: dict[str, str], protect: list[str]) -> dict:
    changed = sorted(k for k in after if k in before and after[k] != before[k])
    added = sorted(k for k in after if k not in before)
    deleted = sorted(k for k in before if k not in after)
    touched = changed + added + deleted
    return {"changed": changed, "added": added, "deleted": deleted,
            "protected_touched": sorted(p for p in touched if is_protected(p, protect))}


def main() -> int:
    ap = argparse.ArgumentParser(description="List what a change touched, and flag protected paths.")
    ap.add_argument("--snapshot", metavar="FOLDER", help="print a snapshot of FOLDER as JSON and stop")
    ap.add_argument("--before", help="a snapshot file from --snapshot, or a folder holding the earlier copy")
    ap.add_argument("--after", default=".", help="the project as it is now (default: this folder)")
    ap.add_argument("--protect", action="append", default=[], metavar="PATH",
                    help="a file or folder (end folders with /) that should not change; repeat as needed")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    a = ap.parse_args()
    if a.snapshot:
        json.dump(snapshot(Path(a.snapshot)), sys.stdout, indent=0)
        return 0
    if not a.before:
        ap.error("give --before (or --snapshot to make one)")
    res = compare(load(a.before), snapshot(Path(a.after)), a.protect)
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        for label in ("changed", "added", "deleted"):
            for rel in res[label]:
                mark = "  PROTECTED" if rel in res["protected_touched"] else ""
                print(f"{label:8} {rel}{mark}")
        n = len(res["changed"]) + len(res["added"]) + len(res["deleted"])
        print(f"{n} file(s) touched, {len(res['protected_touched'])} protected")
    return 1 if res["protected_touched"] else 0


if __name__ == "__main__":
    sys.exit(main())
