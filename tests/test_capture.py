import os
import threading
from pathlib import Path

import pytest

from scripts.capture import CaptureError, capture_line, drop_lines, inbox_lock, repo_view
from scripts.model import inbox_items

VALID = """# Inbox

## Triage Rules

- Action: a concrete next step.

## Brain Dump

- old fact (from demo, 2026-10-20)
"""

BROKEN = """# Inbox

keep this sentence

- orphan line (from demo, 2026-10-21)

## Triage Rules

For each captured item, decide whether it is:

- Action: a concrete next step.
"""


def test_capture_appends_without_rewriting_a_valid_file(tmp_path):
    (tmp_path / "INBOX.md").write_text(VALID, encoding="utf-8")
    bullet = capture_line(tmp_path, "robot-ai-geek", "left the sitemap", "2026-10-21")
    text = (tmp_path / "INBOX.md").read_text(encoding="utf-8")
    assert text.startswith(VALID)
    assert text[len(VALID):] == "- left the sitemap (from robot-ai-geek, 2026-10-21)\n"
    assert bullet == "- left the sitemap (from robot-ai-geek, 2026-10-21)"
    assert inbox_items(text)[-1] == "left the sitemap (from robot-ai-geek, 2026-10-21)"


def test_capture_repairs_a_missing_heading_without_dropping_lines(tmp_path):
    (tmp_path / "INBOX.md").write_text(BROKEN, encoding="utf-8")
    capture_line(tmp_path, "demo", "new fact", "2026-10-21")
    text = (tmp_path / "INBOX.md").read_text(encoding="utf-8")
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings[-1] == "## Brain Dump"
    assert "keep this sentence" in text
    assert "For each captured item, decide whether it is:" in text
    assert "orphan line (from demo, 2026-10-21)" in text
    assert inbox_items(text)[0] == "orphan line (from demo, 2026-10-21)"
    assert inbox_items(text)[-1] == "new fact (from demo, 2026-10-21)"


def test_repair_keeps_the_owners_sections_and_brain_dump_details_in_place(tmp_path):
    text = """# Inbox

## Triage Rules

- Action: a concrete next step.

## Brain Dump

- call the bank (from demo, 2026-10-20)
  - ask about the card fee
  note: they close at 4

## Waiting on others

- Sam sends the contract
- Lee confirms the venue
"""
    (tmp_path / "INBOX.md").write_text(text, encoding="utf-8")
    capture_line(tmp_path, "demo", "new fact", "2026-10-21")
    result = (tmp_path / "INBOX.md").read_text(encoding="utf-8")
    assert [line for line in result.splitlines() if line.startswith("## ")][-1] == "## Brain Dump"
    waiting = result.split("## Waiting on others\n", 1)[1].split("## Brain Dump", 1)[0]
    assert "- Sam sends the contract\n- Lee confirms the venue" in waiting
    brain = result.split("## Brain Dump\n", 1)[1]
    assert "- call the bank (from demo, 2026-10-20)\n  - ask about the card fee\n  note: they close at 4" in brain
    assert inbox_items(result) == ["call the bank (from demo, 2026-10-20)", "new fact (from demo, 2026-10-21)"]


def test_capture_creates_a_missing_file(tmp_path):
    (tmp_path / "REGISTRY.md").write_text("# Registry\n\nfocus:\n", encoding="utf-8")
    capture_line(tmp_path, "demo", "first line", "2026-10-21")
    text = (tmp_path / "INBOX.md").read_text(encoding="utf-8")
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings[-1] == "## Brain Dump"
    assert inbox_items(text) == ["first line (from demo, 2026-10-21)"]


def test_capture_rejects_empty_multiline_and_a_bad_repo():
    with pytest.raises(CaptureError):
        capture_line(Path("."), "demo", "  ", "2026-10-21")
    with pytest.raises(CaptureError):
        capture_line(Path("."), "demo", "one\ntwo", "2026-10-21")
    with pytest.raises(CaptureError):
        capture_line(Path("."), "bad,repo", "fact", "2026-10-21")
    with pytest.raises(CaptureError):
        capture_line(Path("."), "demo", "fact", "21-10-2026")


def test_shrink_guard_rejects_a_dropped_bullet():
    from scripts.capture import assert_keeps
    with pytest.raises(CaptureError, match="shrink"):
        assert_keeps("- one\n- two\n", "- one\n")


def test_repo_view_names_open_work_newest_line_and_now(tmp_path):
    (tmp_path / "REGISTRY.md").write_text(
        """# Registry

focus:

## demo-task
title: Demo
area: Work
kind: task
status: active
next: Ship the demo.
blocked_on:
follow_up:
pointer: C:\\Projects\\demo-repo
opened: 2026-10-20
updated: 2026-10-20
outcome:
notes:

## other-task
title: Other
area: Work
kind: task
status: active
next: Ignore this.
blocked_on:
follow_up:
pointer: C:\\Projects\\other
opened: 2026-10-20
updated: 2026-10-20
outcome:
notes:

## demo-done
title: Done demo
area: Work
kind: task
status: done
next: Nothing.
blocked_on:
follow_up:
pointer: C:\\Projects\\demo-repo
opened: 2026-10-20
updated: 2026-10-20
outcome:
notes:
""",
        encoding="utf-8",
    )
    (tmp_path / "INBOX.md").write_text(
        "# Inbox\n\n## Brain Dump\n\n"
        "- older (from demo-repo, 2026-10-20)\n"
        "- newest left (from demo-repo, 2026-10-21)\n"
        "- other repo (from other, 2026-10-21)\n",
        encoding="utf-8",
    )
    card = tmp_path / "knowledge" / "projects"
    card.mkdir(parents=True)
    (card / "demo-repo.md").write_text(
        "---\nrepo: 'C:\\Missing\\demo-repo'\n---\n\n# demo-repo\n\n## Now\nLive on v2.\n\n## Limits\nNone.\n",
        encoding="utf-8",
    )
    text = repo_view(tmp_path, "demo-repo", "2026-10-21")
    assert "demo-task" in text
    assert "Ship the demo." in text
    assert "other-task" not in text
    assert "demo-done" not in text
    assert "newest left (from demo-repo, 2026-10-21)" in text
    assert "older (from demo-repo, 2026-10-20)" not in text
    assert "Live on v2." in text
    assert "No checkout" in text


















def test_drop_removes_only_the_named_lines(tmp_path):
    text = VALID + "- second fact (from demo, 2026-10-21)\n- third fact (from other, 2026-10-21)\n"
    (tmp_path / "INBOX.md").write_text(text, encoding="utf-8")
    removed = drop_lines(tmp_path, exact=["- old fact (from demo, 2026-10-20)"], contains=["third fact"])
    assert removed == ["old fact (from demo, 2026-10-20)", "third fact (from other, 2026-10-21)"]
    after = (tmp_path / "INBOX.md").read_text(encoding="utf-8")
    assert inbox_items(after) == ["second fact (from demo, 2026-10-21)"]
    assert "- Action: a concrete next step." in after


def test_drop_writes_nothing_when_a_line_is_missing_or_ambiguous(tmp_path):
    text = VALID + "- second fact (from demo, 2026-10-21)\n"
    (tmp_path / "INBOX.md").write_text(text, encoding="utf-8")
    with pytest.raises(CaptureError):
        drop_lines(tmp_path, exact=["old fact (from demo, 2026-10-20)", "not there"])
    with pytest.raises(CaptureError):
        drop_lines(tmp_path, contains=["fact"])
    with pytest.raises(CaptureError):
        drop_lines(tmp_path, contains=["Action: a concrete"])
    assert (tmp_path / "INBOX.md").read_text(encoding="utf-8") == text


def test_concurrent_captures_keep_every_line(tmp_path):
    (tmp_path / "INBOX.md").write_text(VALID, encoding="utf-8")
    errors = []

    def write(n):
        try:
            capture_line(tmp_path, "demo", f"fact {n}", "2026-10-21")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=write, args=(n,)) for n in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    items = inbox_items((tmp_path / "INBOX.md").read_text(encoding="utf-8"))
    assert sorted(items[1:]) == sorted(f"fact {n} (from demo, 2026-10-21)" for n in range(12))


def test_a_held_lock_blocks_and_a_leftover_lock_file_does_not(tmp_path, monkeypatch):
    import scripts.capture as capture
    (tmp_path / "INBOX.md").write_text(VALID, encoding="utf-8")
    monkeypatch.setattr(capture, "LOCK_WAIT_SECONDS", 0.2)
    with inbox_lock(tmp_path):
        with pytest.raises(CaptureError):
            capture_line(tmp_path, "demo", "blocked", "2026-10-21")
    # A lock file with nobody holding it, such as one left by the old O_EXCL lock, is not a held lock.
    (tmp_path / "INBOX.md.lock").write_text("1", encoding="utf-8")
    capture_line(tmp_path, "demo", "after leftover", "2026-10-21")
    assert "after leftover (from demo, 2026-10-21)" in inbox_items((tmp_path / "INBOX.md").read_text(encoding="utf-8"))


def test_a_crashed_holder_releases_the_lock(tmp_path, monkeypatch):
    """The operating system drops the lock when the holder dies, so nobody has to judge a lock stale."""
    import subprocess
    import sys

    import scripts.capture as capture
    (tmp_path / "INBOX.md").write_text(VALID, encoding="utf-8")
    holder = (
        "import os, sys; from pathlib import Path; from scripts.filelock import hold\n"
        "with hold(Path(sys.argv[1]) / 'INBOX.md.lock', 1.0, RuntimeError('busy')):\n"
        "    os._exit(0)\n"
    )
    repo = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-c", holder, str(tmp_path)], cwd=repo, check=True, timeout=30)
    monkeypatch.setattr(capture, "LOCK_WAIT_SECONDS", 0.5)
    capture_line(tmp_path, "demo", "after crash", "2026-10-21")
    assert "after crash (from demo, 2026-10-21)" in inbox_items((tmp_path / "INBOX.md").read_text(encoding="utf-8"))


def test_capture_refuses_a_root_that_is_not_plainbrain(tmp_path):
    missing = tmp_path / "Plainbrain"
    with pytest.raises(CaptureError):
        capture_line(missing, "demo", "lost line", "2026-10-21")
    assert not missing.exists()
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(CaptureError):
        capture_line(empty, "demo", "lost line", "2026-10-21")
    assert not (empty / "INBOX.md").exists()
    # Only Windows has drive-relative paths; elsewhere "C:Plainbrain" is a plain relative folder that is refused too.
    with pytest.raises(CaptureError, match="drive-relative" if os.name == "nt" else "not a"):
        capture_line(Path("C:Plainbrain"), "demo", "lost line", "2026-10-21")
    with pytest.raises(CaptureError):
        drop_lines(missing, contains=["x"])




@pytest.mark.parametrize("separator", ["\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"])
def test_capture_rejects_every_embedded_line_separator(tmp_path, separator):
    with pytest.raises(CaptureError, match="one non-empty line"):
        capture_line(tmp_path, "demo", f"first{separator}- second", "2026-10-21")


@pytest.mark.parametrize("operation", ["capture", "drop"])
def test_failed_replace_keeps_original_and_cleans_up(tmp_path, monkeypatch, operation):
    inbox = tmp_path.resolve() / "INBOX.md"
    inbox.write_bytes(VALID.encode())

    def refuse(temp, destination):
        assert destination == inbox and temp.parent == inbox.parent
        assert (inbox.parent / "INBOX.md.lock").exists()
        assert temp.name.endswith(".tmp.lock")
        assert temp.read_bytes() != inbox.read_bytes()
        raise PermissionError("replacement blocked")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(CaptureError, match="replacement blocked"):
        if operation == "capture":
            capture_line(tmp_path, "demo", "new fact", "2026-10-21")
        else:
            drop_lines(tmp_path, contains=["old fact"])
    assert inbox.read_bytes() == VALID.encode()
    assert set(inbox.parent.iterdir()) == {inbox, inbox.with_name("INBOX.md.lock")}
    with inbox_lock(tmp_path):  # Plainbrain keeps the lock file, but releases the OS lock.
        pass


@pytest.mark.parametrize("name", [
    "", ".", "..", "../other", r"..\other", "/root", "C:repo", r"C:\repo", "repo:stream",
    "nul", "CON.field", "aux", "PrN", "com1", "lpt9.txt", "name.",
])
def test_repo_view_rejects_non_folder_names_before_io(tmp_path, monkeypatch, name):
    monkeypatch.setattr(Path, "resolve", lambda *args, **kwargs: pytest.fail("unexpected filesystem lookup"))
    with pytest.raises(CaptureError, match="folder name"):
        repo_view(tmp_path, name, "2026-10-21")


@pytest.mark.parametrize("name", [".config", "_tools", "demo-1.2", "console"])
def test_repo_view_accepts_safe_project_names(tmp_path, name):
    assert repo_view(tmp_path, name, "2026-10-21").startswith(f"# {name}\n")


def test_repo_view_rejects_card_resolving_outside_projects(tmp_path, monkeypatch):
    # Simulate symlink resolution even on Windows machines without symlink privileges.
    original = Path.resolve

    def resolve(path, *args, **kwargs):
        if path.name == "linked.md":
            return tmp_path / "outside.md"
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve)
    with pytest.raises(CaptureError, match="knowledge/projects"):
        repo_view(tmp_path, "linked", "2026-10-21")


def test_compact_repo_view_excerpts_the_card_and_skips_git(tmp_path, monkeypatch):
    from plainbrain import capture

    cards = tmp_path / "knowledge" / "projects"
    cards.mkdir(parents=True)
    checkout = tmp_path / "demo"
    (checkout / ".git").mkdir(parents=True)
    old = "Archived progress. " * 100
    card = f"repo: '{checkout.as_posix()}'\n## Now\n{old}\n\nNext action.\n## History\nOther details."
    (cards / "demo.md").write_text(card, encoding="utf-8")
    calls = []

    def scan(repo, folder):
        calls.append((repo, folder))
        return {"branches": [], "trees": [], "stashes": []}

    monkeypatch.setattr(capture, "scan_repo", scan)
    compact = repo_view(tmp_path, "demo", "2026-12-18", compact=True)
    assert not calls and "Git scan skipped" in compact
    assert "Excerpt" in compact and "Next action." in compact and len(compact) < 950
    full = repo_view(tmp_path, "demo", "2026-12-18")
    assert calls == [("demo", checkout)]
    assert "Nothing unpushed" in full and old in full and "Other details" not in full
