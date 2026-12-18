from pathlib import Path

import pytest

from scripts.search import search

mcp = pytest.importorskip("mcp")

from scripts import mcp_server  # noqa: E402

REGISTRY = """# Registry

focus: chat-password

## chat-password
title: Rotate the Google Chat bot password
area: Work
status: active
next: Rotate the password and update the secret.
pointer: C:\\Projects\\my-website
updated: 2026-10-09

## old-thing
title: Old thing
area: Personal
status: done
next:
pointer:
updated: 2026-10-01
"""

INBOX = """# Inbox

## Triage Rules

- Action: a concrete next step.

## Brain Dump

- robots.txt launch is waiting on DNS (from site, 2026-10-20)
- unrelated note about lunch (from site, 2026-10-21)
"""


@pytest.fixture
def root(tmp_path, monkeypatch):
    (tmp_path / "REGISTRY.md").write_text(REGISTRY, encoding="utf-8")
    (tmp_path / "INBOX.md").write_text(INBOX, encoding="utf-8")
    notes = tmp_path / "knowledge"
    notes.mkdir()
    (notes / "seo.md").write_text("# SEO\n\n## Launch\nCopy robots.txt.launch over robots.txt at launch.\n",
                                  encoding="utf-8")
    monkeypatch.setattr(mcp_server, "ROOT", tmp_path)
    return tmp_path


def test_search_ranks_items_lines_and_notes_with_line_numbers(root):
    found = search(root, "robots.txt launch")
    paths = [result["path"] for result in found]
    assert "INBOX.md" in paths and "knowledge/seo.md" in paths
    note = next(result for result in found if result["path"] == "knowledge/seo.md")
    assert note["line"] == 4 and note["title"] == "Launch"
    item = search(root, "chat password")[0]
    assert item["path"] == "REGISTRY.md" and item["title"] == "chat-password"
    assert search(root, "zzzz nothing") == []
    assert search(root, "   ") == []


def test_search_stems_simple_word_forms(root):
    assert search(root, "rotating passwords")[0]["title"] == "chat-password"


def test_tools_read_without_writing(root):
    before = {path: path.read_text(encoding="utf-8") for path in (root / "REGISTRY.md", root / "INBOX.md")}
    assert "next: Rotate the password" in mcp_server.registry_item("chat-password")
    assert mcp_server.registry_item("missing") == "No registry item missing."
    active = mcp_server.open_items()
    assert [item["id"] for item in active] == ["chat-password"] and active[0]["focus"]
    assert mcp_server.open_items(area="Personal", status="") == []
    assert [item["id"] for item in mcp_server.open_items(status="done")] == ["old-thing"]
    assert "chat-password" in mcp_server.for_repo("my-website")
    assert mcp_server.latest_brief() == "No brief yet."
    assert mcp_server.search("lunch")[0]["path"] == "INBOX.md"
    assert {path: path.read_text(encoding="utf-8") for path in before} == before


def test_capture_tool_appends_and_reports_refusals(root):
    line = mcp_server.capture("site", "DNS cut over; left: submit the sitemap")
    assert line.startswith("- DNS cut over; left: submit the sitemap (from site, ")
    text = (root / "INBOX.md").read_text(encoding="utf-8")
    assert text.startswith(INBOX) and text.rstrip().endswith(line)
    assert mcp_server.capture("site", "two\nlines").startswith("Not captured:")
    assert mcp_server.capture("bad repo name", "x").startswith("Not captured:")


def test_index_reuses_only_unchanged_documents(root, monkeypatch):
    import os

    import plainbrain.search as index

    counted = []
    original = index._count

    def count(chunk):
        counted.append(chunk.path)
        return original(chunk)

    monkeypatch.setattr(index, "_count", count)
    first = search(root, "launch")
    counted.clear()
    assert search(root, "launch") == first
    assert not counted
    note = root / "knowledge" / "seo.md"
    stamp = note.stat().st_mtime_ns
    note.write_bytes(note.read_bytes().replace(b"launch", b"rocket"))
    os.utime(note, ns=(stamp, stamp))
    assert search(root, "rocket")[0]["path"] == "knowledge/seo.md"
    assert set(counted) == {"knowledge/seo.md"}
    note.rename(note.with_name("moved.md"))
    assert search(root, "rocket")[0]["path"] == "knowledge/moved.md"
    note.with_name("moved.md").unlink()
    assert not search(root, "rocket")
    assert not search(root / "other", "lunch")


def test_compact_brief_preserves_actions_and_flags_omissions(root):
    daily = root / "reviews" / "daily"
    daily.mkdir(parents=True)
    full = ("# Brief 2026-12-18\nAttention: overdue\n## Blocked\nWait\n## Inbox clashes\n- long note\n"
            "## Deadlines\nDue now\n## Next hour\nAct\n## For the next brief\nsnapshot:\n")
    (daily / "2026-12-18.md").write_text(full, encoding="utf-8")
    assert mcp_server.latest_brief() == full
    compact = mcp_server.latest_brief(compact=True)
    assert all(part in compact for part in ("Attention: overdue", "Wait", "Due now", "Act", "Inbox clashes"))
    assert "long note" not in compact and "snapshot:" not in compact
    assert mcp_server.for_repo("../outside").startswith("Invalid repo:")


def test_compact_repo_keeps_commitments_and_latest_capture(root):
    mcp_server.capture("my-website", "First update")
    mcp_server.capture("my-website", "Last update")
    compact = mcp_server.for_repo("my-website", compact=True)
    assert "chat-password" in compact and "Last update" in compact and "First update" not in compact
    assert "Git scan skipped" in compact and "## Unshipped" not in compact
    assert "## Unshipped" in mcp_server.for_repo("my-website")
    assert mcp_server.for_repo("../outside", compact=True).startswith("Invalid repo:")


@pytest.mark.parametrize("focus", ["chat-password", ""])
def test_compact_brief_preserves_the_rendered_focus_without_snapshot(root, focus):
    from plainbrain.brief import render_brief

    full = render_brief(
        "2026-12-18", ["- No changes"], ["- None"], "Check the next step",
        {"active": 1, "waiting": 0, "someday": 0, "done": 0}, "Two hours", 1234, focus,
    )
    daily = root / "reviews" / "daily"
    daily.mkdir(parents=True)
    (daily / "2026-12-18.md").write_text(full, encoding="utf-8")
    assert mcp_server.latest_brief() == full
    compact = mcp_server.latest_brief(compact=True)
    assert "Check the next step" in compact and "inbox: 1234" not in compact
    assert compact.count("focus:") == int(bool(focus))
    if focus:
        assert f"focus: {focus}" in compact


def test_search_skips_directories_and_outside_sources_even_after_caching(root, monkeypatch):
    archive = root / "archive"
    archive.mkdir()
    (archive / "past.md").write_text("# Former\nlaunch\n", encoding="utf-8")
    (root / "knowledge" / "folder.md").mkdir()
    assert len(search(root, "launch")) == 3
    original = Path.resolve
    outside = root.parent / "outside.md"

    def resolve(path, *args, **kwargs):
        if path.name in {"REGISTRY.md", "INBOX.md", "seo.md", "archive"}:
            return outside
        return original(path, *args, **kwargs)

    real_read = Path.read_text

    def read(path, *args, **kwargs):
        assert path != outside and path.name not in {"REGISTRY.md", "INBOX.md", "seo.md", "past.md"}
        return real_read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve)
    monkeypatch.setattr(Path, "read_text", read)
    assert search(root, "launch password") == []
