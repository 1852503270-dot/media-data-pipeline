"""Offline demo — the smoke path CI runs on the oldest supported Python."""
from __future__ import annotations

import sqlite3

import demo


def run_demo(tmp_path, monkeypatch, capsys):
    out = tmp_path / "demo_output"
    monkeypatch.setattr(demo, "OUT", out)
    demo.main()
    return out, capsys.readouterr().out


def test_demo_builds_full_vault_without_keys(tmp_path, monkeypatch, capsys):
    out, stdout = run_demo(tmp_path, monkeypatch, capsys)

    assert "[1/3] mock feed loaded: 3 items" in stdout
    assert "stats: {'summaries': 3, 'concepts': 9, 'entities': 1}" in stdout

    assert (out / "kb_index.db").is_file()
    assert (out / "wiki" / "index.md").is_file()
    assert (out / "wiki" / "log.md").is_file()
    assert len(list((out / "wiki" / "summaries").glob("*.md"))) == 3
    assert len(list((out / "wiki" / "concepts").glob("*.md"))) == 9
    assert (out / "wiki" / "entities" / "Sample_Creator.md").is_file()


def test_demo_sqlite_mirror_is_queryable(tmp_path, monkeypatch, capsys):
    out, _ = run_demo(tmp_path, monkeypatch, capsys)
    con = sqlite3.connect(out / "kb_index.db")
    try:
        rows = con.execute("SELECT title, author, summary FROM items ORDER BY title").fetchall()
        concepts = con.execute("SELECT COUNT(*) FROM concepts").fetchone()[0]
    finally:
        con.close()

    assert len(rows) == 3
    assert all(r[1] == "Sample Creator" and r[2] for r in rows)
    assert concepts == 9
    assert rows[0][0] == "Reading 52 books a year without burning out"


def test_demo_rerun_keeps_vault_stable(tmp_path, monkeypatch, capsys):
    out, _ = run_demo(tmp_path, monkeypatch, capsys)
    index_md = (out / "wiki" / "index.md").read_text(encoding="utf-8")

    out2, stdout = run_demo(tmp_path, monkeypatch, capsys)
    assert out2 == out
    assert "stats: {'summaries': 3, 'concepts': 0, 'entities': 1}" in stdout
    assert len(list((out / "wiki" / "summaries").glob("*.md"))) == 3
    assert len(list((out / "wiki" / "concepts").glob("*.md"))) == 9
    md = (out / "wiki" / "index.md").read_text(encoding="utf-8")
    assert md.count("| [[deep work]] |") == index_md.count("| [[deep work]] |") == 1
