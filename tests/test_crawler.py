"""Stage 1 — dedup, resume, crash-safety and fetcher-output parsing."""
from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

import crawler


# --------------------------------------------------------------- atomic write

def test_atomic_write_json_produces_valid_file(tmp_path):
    path = tmp_path / "state.json"
    crawler.atomic_write_json(path, {"a": 1})
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 1}
    assert list(tmp_path.glob("*.tmp")) == []


def test_atomic_write_json_overwrites_previous_content(tmp_path):
    path = tmp_path / "state.json"
    crawler.atomic_write_json(path, ["old"])
    crawler.atomic_write_json(path, ["new"])
    assert json.loads(path.read_text(encoding="utf-8")) == ["new"]


# --------------------------------------------------------------- shell quoting

def test_quote_for_shell_neutralizes_metacharacters():
    target = "https://feed.test/x?b=1&c=$(touch pwned);rm -rf /"
    quoted = crawler.quote_for_shell(target)
    out = subprocess.run(f"printf %s {quoted}", shell=True,
                         capture_output=True, text=True, check=True)
    assert out.stdout == target


def test_quote_for_shell_uses_double_quotes_on_windows(monkeypatch):
    monkeypatch.setattr(crawler.os, "name", "nt")
    assert crawler.quote_for_shell('a"b&c') == '"a""b&c"'


# --------------------------------------------------------------- fetcher parsing

@pytest.mark.parametrize("payload,expected", [
    ([{"video_id": "1"}], [{"video_id": "1"}]),
    ({"videos": [{"video_id": "1"}, "junk"]}, [{"video_id": "1"}]),
    ({"items": [{"video_id": "2"}]}, [{"video_id": "2"}]),
    ({"other": []}, []),
    ("not json", []),
])
def test_normalize_accepts_common_shapes(payload, expected):
    assert crawler._normalize(payload) == expected


def test_parse_json_stream_reads_whole_json_object():
    assert crawler.parse_json_stream('{"videos": [{"video_id": "1"}]}') == [{"video_id": "1"}]


def test_parse_json_stream_reads_json_lines():
    stdout = 'noise\n{"video_id": "1"}\n{"video_id": "2"}\nnot-json'
    assert crawler.parse_json_stream(stdout) == [{"video_id": "1"}, {"video_id": "2"}]


def test_parse_json_stream_on_garbage_returns_empty():
    assert crawler.parse_json_stream("<<<not json at all>>>") == []


def test_fetch_via_cli_returns_none_when_not_configured(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "FETCHER_CMD", "")
    assert crawler.fetch_via_cli("https://feed.test", tmp_path, 0) is None


def test_fetch_via_cli_prefers_json_file_written_by_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "FETCHER_CMD", "fake-fetcher -u {url}")
    (tmp_path / "fetched.json").write_text(json.dumps(["stale"]), encoding="utf-8")

    def fake_run(cmd, **kwargs):
        (tmp_path / "result_01.json").write_text(
            json.dumps({"videos": [{"video_id": "9"}]}), encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(crawler.subprocess, "run", fake_run)
    assert crawler.fetch_via_cli("https://feed.test", tmp_path, 0) == [{"video_id": "9"}]


def test_fetch_via_cli_ignores_reserved_pipeline_files(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "FETCHER_CMD", "fake-fetcher")
    (tmp_path / "fetched.json").write_text(json.dumps(["old"]), encoding="utf-8")
    monkeypatch.setattr(crawler.subprocess, "run",
                        lambda cmd, **kw: SimpleNamespace(returncode=0, stdout="", stderr=""))
    # only pipeline-owned JSON is present -> nothing to read -> empty list
    assert crawler.fetch_via_cli("https://feed.test", tmp_path, 0) == []


def test_fetch_via_cli_falls_back_to_stdout(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "FETCHER_CMD", "fake-fetcher")
    monkeypatch.setattr(crawler.subprocess, "run",
                        lambda cmd, **kw: SimpleNamespace(
                            returncode=0, stdout='{"video_id": "7"}\n', stderr=""))
    assert crawler.fetch_via_cli("https://feed.test", tmp_path, 0) == [{"video_id": "7"}]


def test_fetch_via_cli_returns_none_on_failure_exit(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "FETCHER_CMD", "fake-fetcher")
    monkeypatch.setattr(crawler.subprocess, "run",
                        lambda cmd, **kw: SimpleNamespace(
                            returncode=2, stdout="", stderr="boom"))
    assert crawler.fetch_via_cli("https://feed.test", tmp_path, 0) is None


def test_fetch_via_cli_returns_none_on_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "FETCHER_CMD", "slow-fetcher")

    def timeout_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(crawler.subprocess, "run", timeout_run)
    assert crawler.fetch_via_cli("https://feed.test", tmp_path, 0) is None


# --------------------------------------------------------------- state file

def test_load_seen_missing_file_is_empty(tmp_path):
    assert crawler.load_seen(tmp_path) == set()


def test_load_seen_reads_ids(tmp_path):
    (tmp_path / "fetched.json").write_text(json.dumps(["1", "2"]), encoding="utf-8")
    assert crawler.load_seen(tmp_path) == {"1", "2"}


def test_load_seen_tolerates_corrupt_file(tmp_path, capsys):
    (tmp_path / "fetched.json").write_text("{not json", encoding="utf-8")
    assert crawler.load_seen(tmp_path) == set()
    assert "corrupt" in capsys.readouterr().out


# --------------------------------------------------------------- crawl / dedup

def test_crawl_dedupes_within_batch_and_against_seen(tmp_path, monkeypatch):
    feed = [{"video_id": "1"}, {"video_id": "1"}, {"video_id": "2"}, {"no_id": True}]
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: feed)
    (tmp_path / "fetched.json").write_text(json.dumps(["2"]), encoding="utf-8")

    assert crawler.crawl("https://feed.test", tmp_path) == [{"video_id": "1"}]


def test_crawl_uses_id_field_as_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: [{"id": "abc"}])
    assert crawler.crawl("https://feed.test", tmp_path) == [{"id": "abc"}]


def test_crawl_second_run_returns_nothing_after_mark_processed(tmp_path, monkeypatch, sample_feed):
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: list(sample_feed))
    first = crawler.crawl("https://feed.test", tmp_path)
    assert len(first) == 3

    crawler.mark_processed(tmp_path, first)
    assert crawler.crawl("https://feed.test", tmp_path) == []


def test_crawl_repeats_batch_when_mark_processed_never_ran(tmp_path, monkeypatch, sample_feed):
    """Crash between stages must not silently drop unprocessed items."""
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: list(sample_feed))
    assert len(crawler.crawl("https://feed.test", tmp_path)) == 3
    # no mark_processed() -> still pending
    assert len(crawler.crawl("https://feed.test", tmp_path)) == 3


def test_crawl_limit_applies_to_fresh_items_not_raw_feed(tmp_path, monkeypatch):
    """--limit must not starve resume: the first N of the feed are already done."""
    feed = [{"video_id": str(i)} for i in range(1, 7)]
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: feed)
    (tmp_path / "fetched.json").write_text(json.dumps(["1", "2"]), encoding="utf-8")

    batch = crawler.crawl("https://feed.test", tmp_path, limit=2)
    assert [v["video_id"] for v in batch] == ["3", "4"]

    crawler.mark_processed(tmp_path, batch)
    assert [v["video_id"] for v in crawler.crawl("https://feed.test", tmp_path, 2)] == ["5", "6"]


def test_crawl_falls_back_to_manual_json(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: None)
    (tmp_path / "video_list_manual.json").write_text(
        json.dumps([{"video_id": "manual-1"}]), encoding="utf-8")
    assert crawler.crawl("https://feed.test", tmp_path) == [{"video_id": "manual-1"}]


def test_crawl_writes_manual_template_when_nothing_is_available(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "fetch_via_cli", lambda t, d, l: None)
    assert crawler.crawl("https://feed.test", tmp_path) == []
    template = json.loads((tmp_path / "video_list_example.json").read_text(encoding="utf-8"))
    assert template[0]["video_id"] == "7380000000000000000"


# --------------------------------------------------------------- mark_processed

def test_mark_processed_preserves_earlier_ids(tmp_path):
    (tmp_path / "fetched.json").write_text(json.dumps(["old"]), encoding="utf-8")
    crawler.mark_processed(tmp_path, [{"video_id": "new"}])
    assert crawler.load_seen(tmp_path) == {"new", "old"}


def test_mark_processed_skips_items_without_id(tmp_path):
    crawler.mark_processed(tmp_path, [{"title": "no id"}, {"video_id": "1"}])
    assert crawler.load_seen(tmp_path) == {"1"}
