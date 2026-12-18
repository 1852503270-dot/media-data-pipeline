"""Stage 4 — Markdown vault, index/log tables and the SQLite mirror."""
from __future__ import annotations

import sqlite3
from datetime import datetime

import index


# --------------------------------------------------------------- helpers

def test_sanitize_filename_replaces_illegal_characters():
    assert index.sanitize_filename('a/b:c*d?"e<f>g|h i') == "a_b_c_d__e_f_g_h_i"


def test_sanitize_filename_truncates_to_80_chars():
    assert len(index.sanitize_filename("x" * 200)) == 80


def test_fmt_time_converts_unix_timestamp():
    ts = 1767225600
    assert index._fmt_time(ts) == datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def test_fmt_time_passes_through_strings_and_empty_values():
    assert index._fmt_time("2026-01-01") == "2026-01-01"
    assert index._fmt_time(None) == ""


def test_summary_page_has_frontmatter_and_sections(sample_results):
    r = sample_results[0]
    page = index.summary_page(r, "Sample Creator")
    assert page.startswith("---\ntitle: Sample Creator·Why most side projects")
    assert "type: summary" in page
    assert "## Summary" in page and "## Key points" in page and "## Transcript" in page
    assert "[[scope creep]]" in page


def test_add_table_row_inserts_before_the_next_section():
    content = "## Concepts\n\n| Concept | Date | Source |\n|---|---|---|\n\n## Entities\n\n"
    row = "| [[x]] | 2026-01-01 | a |"
    lines = index.add_table_row(content, "## Concepts", row).splitlines()
    assert lines.index(row) > lines.index("|---|---|---|")
    assert lines.index(row) < lines.index("## Entities")


def test_add_table_row_is_noop_for_missing_section():
    content = "## Concepts\n\n| Concept | Date | Source |\n|---|---|---|\n"
    assert index.add_table_row(content, "## Entities", "| [[x]] |") == content


# --------------------------------------------------------------- vault output

def test_write_all_creates_three_vault_layers(tmp_path, sample_results):
    stats = index.write_all(sample_results, tmp_path)
    wiki = tmp_path / "wiki"
    assert stats == {"summaries": 3, "concepts": 9, "entities": 1}
    assert len(list((wiki / "summaries").glob("*.md"))) == 3
    assert len(list((wiki / "concepts").glob("*.md"))) == 9
    assert (wiki / "entities" / "Sample_Creator.md").is_file()
    assert (wiki / "index.md").is_file() and (wiki / "log.md").is_file()
    assert (tmp_path / "kb_index.db").is_file()


def test_write_all_summary_filenames_are_distinct(sample_results, tmp_path):
    index.write_all(sample_results, tmp_path)
    names = [p.name for p in (tmp_path / "wiki" / "summaries").glob("*.md")]
    assert len(names) == len(set(names)) == 3


def test_write_all_keeps_same_title_items_in_separate_pages(tmp_path):
    """Numeric ids share their first 8 digits — pages must not overwrite."""
    results = [{"video": {"video_id": f"738000000000000000{i}", "title": "Same title"},
                "video_id": f"738000000000000000{i}", "transcript": "t",
                "ai_summary": {"summary": f"summary {i}", "concepts": [],
                               "key_points": [], "tags": []}} for i in (1, 2)]
    index.write_all(results, tmp_path)
    pages = sorted((tmp_path / "wiki" / "summaries").glob("*.md"))
    assert len(pages) == 2
    bodies = "".join(p.read_text(encoding="utf-8") for p in pages)
    assert "summary 1" in bodies and "summary 2" in bodies


def test_write_all_populates_sqlite_mirror(tmp_path, sample_results):
    index.write_all(sample_results, tmp_path)
    con = sqlite3.connect(tmp_path / "kb_index.db")
    try:
        items = con.execute(
            "SELECT video_id, title, summary, tags FROM items ORDER BY video_id").fetchall()
        concepts = con.execute("SELECT COUNT(*) FROM concepts").fetchone()[0]
    finally:
        con.close()
    assert len(items) == 3
    assert items[0][0] == "7380000000000000001"
    assert '"startups"' in items[0][3]
    assert concepts == 9


def test_write_all_adds_rows_to_index_and_log(tmp_path, sample_results):
    index.write_all(sample_results, tmp_path)
    wiki = tmp_path / "wiki"
    md = (wiki / "index.md").read_text(encoding="utf-8")
    assert "| [[scope creep]] |" in md
    assert "| [[Sample Creator]] | creator |" in md
    assert "| [[Sample Creator·Why most side projects die at month 3]] | video |" in md
    log = (wiki / "log.md").read_text(encoding="utf-8")
    assert "batch ingest: Sample Creator" in log
    assert "3 summaries + 9 concepts + 1 entities" in log


def test_write_all_is_idempotent_on_rerun(tmp_path, sample_results):
    first = index.write_all(sample_results, tmp_path)
    second = index.write_all(sample_results, tmp_path)

    assert first["summaries"] == second["summaries"] == 3
    assert second["concepts"] == 0                    # no concept page rewritten
    assert len(list((tmp_path / "wiki" / "summaries").glob("*.md"))) == 3
    assert len(list((tmp_path / "wiki" / "concepts").glob("*.md"))) == 9

    md = (tmp_path / "wiki" / "index.md").read_text(encoding="utf-8")
    assert md.count("| [[scope creep]] |") == 1
    assert md.count("| [[Sample Creator·Why most side projects die at month 3]] |") == 1

    con = sqlite3.connect(tmp_path / "kb_index.db")
    try:
        assert con.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 3
        assert con.execute("SELECT COUNT(*) FROM concepts").fetchone()[0] == 9
    finally:
        con.close()


def test_write_all_log_keeps_history_across_runs(tmp_path, sample_results):
    index.write_all(sample_results, tmp_path)
    index.write_all(sample_results, tmp_path)
    log = (tmp_path / "wiki" / "log.md").read_text(encoding="utf-8")
    assert log.count("batch ingest: Sample Creator") == 2


def test_write_all_on_empty_results_writes_nothing(tmp_path):
    assert index.write_all([], tmp_path) == {"summaries": 0, "concepts": 0, "entities": 0}
    assert not (tmp_path / "wiki").exists()
    assert not (tmp_path / "kb_index.db").exists()


def test_write_all_falls_back_to_unknown_creator(tmp_path):
    results = [{"video": {"video_id": "1", "title": "t"}, "video_id": "1",
                "transcript": "x",
                "ai_summary": {"summary": "s", "concepts": [], "key_points": [], "tags": []}}]
    index.write_all(results, tmp_path)
    assert (tmp_path / "wiki" / "entities" / "unknown-creator.md").is_file()
