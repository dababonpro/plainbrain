"""Parity: three review-locked cases against the Rust plainbrain_guard binary."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EXE = Path(__file__).resolve().parents[1] / "bin" / (
    "plainbrain_guard.exe" if os.name == "nt" else "plainbrain_guard"
)
HERE = str(ROOT)
INBOX = str(ROOT / "INBOX.md")


def run(payload: dict, env: dict | None = None) -> tuple[dict, int]:
    base = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PLUGIN_ROOT", "PLAINBRAIN_PACKAGED")}
    if env:
        base.update(env)
    done = subprocess.run(
        [str(EXE)],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env=base,
        cwd=str(ROOT),
    )
    try:
        out = json.loads(done.stdout.decode() or "{}")
    except json.JSONDecodeError:
        out = {}
    return out, done.returncode


def denied(result: dict) -> bool:
    return (
        result.get("permission") == "deny"
        or result.get("decision") == "deny"
        or result.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
    )


def main() -> int:
    if not EXE.is_file():
        print("missing", EXE, file=sys.stderr)
        return 1

    elsewhere = tempfile.mkdtemp()
    out, code = run(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "cwd": HERE,
            "tool_input": {"file_path": INBOX, "content": "x"},
        },
        env={"BRAIN_ROOT": elsewhere},
    )
    assert code == 2 and denied(out), (code, out)

    dotted = f"{HERE}/knowledge/../INBOX.md"
    out, _ = run(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "cwd": HERE,
            "tool_input": {"file_path": dotted, "content": "x"},
        }
    )
    assert denied(out), out
    out, _ = run(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "cwd": f"{HERE}/knowledge/..",
            "tool_input": {"command": "echo x > INBOX.md"},
        }
    )
    assert denied(out), out

    allowed = 'python "C:/My Plugins/scripts/brain.py" capture --root "C:/My Brain" --text "Update INBOX.md"'
    out, code = run(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "cwd": HERE,
            "tool_input": {"command": allowed},
        }
    )
    assert out == {} and code == 0, (code, out)
    chained = f"{allowed} && echo x > INBOX.md"
    out, code = run(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "cwd": HERE,
            "tool_input": {"command": chained},
        }
    )
    assert denied(out) and code == 2, (code, out)

    print("parity_review_cases: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
