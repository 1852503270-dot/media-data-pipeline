"""End-to-end pipeline run: stage hand-off, checkpoints and resume."""
from __future__ import annotations

import json
import sqlite3
import sys

import pytest

import clean
import crawler
import ingest
import transcribe


def run_pipeline(monkeypatch, out, *extra_args):
    argv = ["ingest.py", "--target", "https://feed.test", "--out", str(out), *extra_args]
    monkeypatch.setattr(sys, "argv", argv)
    ingest.main()


@pytest.fixture
def offline_stages(monkeypatch, sample_feed):
    """Route stage 1 to a fake fetcher and drop the per-item sleeps."""
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: list(sample_feed))
    monkeypatch.setattr(ingest, "transcribe_batch",
                        lambda videos: transcribe.transcribe_batch(videos, delay=0))
    monkeypatch.setattr(ingest, "enrich_all",
                        lambda results: clean.enrich_all(results, delay=0))


def test_pipeline_end_to_end_writes_all_stages(tmp_path, monkeypatch, offline_stages):
    out = tmp_path / "data"
    run_pipeline(monkeypatch, out)

    assert len(json.loads((out / "video_list.json").read_text(encoding="utf-8"))) == 3

    transcripts = json.loads((out / "transcripts.json").read_text(encoding="utf-8"))
    assert list(transcripts) == ["7380000000000000001", "7380000000000000002",
                                 "7380000000000000003"]
    assert transcripts["7380000000000000001"].startswith("On the three failure modes")

    results = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert len(results) == 3 and all("ai_summary" in r for r in results)

    kb = tmp_path / "kb_vault"
    assert (kb / "wiki" / "index.md").is_file()
    assert len(list((kb / "wiki" / "summaries").glob("*.md"))) == 3

    con = sqlite3.connect(kb / "kb_index.db")
    try:
        assert con.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 3
    finally:
        con.close()

    assert json.loads((out / "fetched.json").read_text(encoding="utf-8")) == [
        "7380000000000000001", "7380000000000000002", "7380000000000000003"]


def test_pipeline_checkpoints_are_valid_json_without_temp_files(tmp_path, monkeypatch,
                                                                offline_stages):
    out = tmp_path / "data"
    run_pipeline(monkeypatch, out)
    for name in ("video_list.json", "transcripts.json", "results.json", "fetched.json"):
        assert json.loads((out / name).read_text(encoding="utf-8")) is not None
    assert list(out.glob("*.tmp")) == []


def test_pipeline_second_run_processes_nothing_new(tmp_path, monkeypatch, offline_stages):
    out = tmp_path / "data"
    run_pipeline(monkeypatch, out)
    first = (out / "results.json").read_text(encoding="utf-8")

    run_pipeline(monkeypatch, out)                    # same feed, all ids committed
    assert (out / "results.json").read_text(encoding="utf-8") == first
    assert len(list((tmp_path / "kb_vault" / "wiki" / "summaries").glob("*.md"))) == 3

    con = sqlite3.connect(tmp_path / "kb_vault" / "kb_index.db")
    try:
        assert con.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 3
    finally:
        con.close()


def test_pipeline_skip_fetch_reuses_previous_video_list(tmp_path, monkeypatch,
                                                        offline_stages, sample_feed):
    out = tmp_path / "data"
    out.mkdir()
    (out / "video_list.json").write_text(json.dumps(sample_feed[:2]), encoding="utf-8")
    monkeypatch.setattr(crawler, "fetch_via_cli",
                        lambda *a, **k: pytest.fail("fetch must be skipped"))

    run_pipeline(monkeypatch, out, "--skip-fetch")

    assert len(json.loads((out / "transcripts.json").read_text(encoding="utf-8"))) == 2
    assert json.loads((out / "fetched.json").read_text(encoding="utf-8")) == [
        "7380000000000000001", "7380000000000000002"]


def test_pipeline_with_empty_feed_stops_after_fetch(tmp_path, monkeypatch, offline_stages):
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: [])
    out = tmp_path / "data"
    run_pipeline(monkeypatch, out)

    assert (out / "video_list_example.json").is_file()
    assert not (out / "results.json").exists()
    assert not (tmp_path / "kb_vault").exists()


def test_pipeline_failure_before_mark_processed_allows_full_retry(tmp_path, monkeypatch,
                                                                  sample_feed):
    """A crash mid-run must leave the dedup checkpoint untouched."""
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: list(sample_feed))
    monkeypatch.setattr(ingest, "transcribe_batch",
                        lambda videos: transcribe.transcribe_batch(videos, delay=0))

    def boom(results):
        raise RuntimeError("LLM quota exhausted")

    monkeypatch.setattr(ingest, "enrich_all", boom)
    out = tmp_path / "data"
    with pytest.raises(RuntimeError):
        run_pipeline(monkeypatch, out)

    assert (out / "transcripts.json").is_file()      # checkpoint kept
    assert not (out / "fetched.json").exists()       # ids not committed

    monkeypatch.setattr(ingest, "enrich_all",
                        lambda results: clean.enrich_all(results, delay=0))
    run_pipeline(monkeypatch, out)

    assert len(json.loads((out / "results.json").read_text(encoding="utf-8"))) == 3
    assert len(json.loads((out / "fetched.json").read_text(encoding="utf-8"))) == 3


def test_pipeline_survives_items_without_id(tmp_path, monkeypatch):
    feed = [{"title": "no id here", "desc": "caption", "author": "A"},
            {"video_id": "77", "title": "has id", "desc": "caption", "author": "A"}]
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: feed)
    monkeypatch.setattr(ingest, "transcribe_batch",
                        lambda videos: transcribe.transcribe_batch(videos, delay=0))
    monkeypatch.setattr(ingest, "enrich_all",
                        lambda results: clean.enrich_all(results, delay=0))
    out = tmp_path / "data"
    run_pipeline(monkeypatch, out)

    # the id-less item carries no dedup key, so only "77" is committed
    assert json.loads((out / "fetched.json").read_text(encoding="utf-8")) == ["77"]
