"""Copy release MSVC binary into rust/plainbrain-guard/bin."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "bin"
TARGET = (
    ROOT
    / "target"
    / "x86_64-pc-windows-msvc"
    / "release"
    / ("plainbrain_guard.exe" if os.name == "nt" else "plainbrain_guard")
)


def main() -> int:
    BIN.mkdir(exist_ok=True)
    # Prefer release only — never pick up a debug binary via rglob.
    candidates = [
        TARGET,
        ROOT / "target" / "release" / TARGET.name,
    ]
    cargo_target = os.environ.get("CARGO_TARGET_DIR", "").strip()
    if cargo_target:
        candidates.append(
            Path(cargo_target) / "x86_64-pc-windows-msvc" / "release" / TARGET.name
        )
        candidates.append(Path(cargo_target) / "release" / TARGET.name)
    src = next((p for p in candidates if p.is_file()), None)
    if src is None:
        print(f"missing {TARGET.name}")
        return 1
    dest = BIN / src.name
    shutil.copy2(src, dest)
    print(f"copied {dest.name} from {src}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
