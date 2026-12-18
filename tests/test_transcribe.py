"""Stage 2 — transcript API handling and the description fallback."""
from __future__ import annotations

import json

import transcribe


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


def test_transcribe_one_without_key_returns_empty(monkeypatch, capsys):
    assert transcribe.transcribe_one("https://example.com/v.mp4", "1") == ""
    assert "TRANSCRIBE_API_KEY not set" in capsys.readouterr().out


def test_transcribe_one_handles_synchronous_response(monkeypatch):
    monkeypatch.setattr(transcribe, "TRANSCRIBE_API_KEY", "fake-key")
    monkeypatch.setattr(transcribe.requests, "post",
                        lambda *a, **k: FakeResponse({"text": "hello world"}))
    assert transcribe.transcribe_one("https://example.com/v.mp4", "1") == "hello world"


def test_transcribe_one_polls_until_completed(monkeypatch):
    monkeypatch.setattr(transcribe, "TRANSCRIBE_API_KEY", "fake-key")
    monkeypatch.setattr(transcribe, "POLL_ROUNDS", 3)
    monkeypatch.setattr(transcribe.time, "sleep", lambda s: None)
    monkeypatch.setattr(transcribe.requests, "post",
                        lambda *a, **k: FakeResponse({"task_id": "t1"}))

    replies = iter([{"status": "running"},
                    {"status": "completed", "transcript": "done"}])
    monkeypatch.setattr(transcribe.requests, "get", lambda *a, **k: FakeResponse(next(replies)))

    assert transcribe.transcribe_one("https://example.com/v.mp4", "1") == "done"


def test_transcribe_one_returns_empty_when_task_fails(monkeypatch, capsys):
    monkeypatch.setattr(transcribe, "TRANSCRIBE_API_KEY", "fake-key")
    monkeypatch.setattr(transcribe.time, "sleep", lambda s: None)
    monkeypatch.setattr(transcribe.requests, "post",
                        lambda *a, **k: FakeResponse({"task_id": "t1"}))
    monkeypatch.setattr(transcribe.requests, "get",
                        lambda *a, **k: FakeResponse({"status": "failed", "error": "bad audio"}))

    assert transcribe.transcribe_one("https://example.com/v.mp4", "1") == ""
    assert "bad audio" in capsys.readouterr().out


def test_transcribe_one_gives_up_after_poll_rounds(monkeypatch, capsys):
    monkeypatch.setattr(transcribe, "TRANSCRIBE_API_KEY", "fake-key")
    monkeypatch.setattr(transcribe, "POLL_ROUNDS", 2)
    monkeypatch.setattr(transcribe.time, "sleep", lambda s: None)
    monkeypatch.setattr(transcribe.requests, "post",
                        lambda *a, **k: FakeResponse({"task_id": "t1"}))
    monkeypatch.setattr(transcribe.requests, "get",
                        lambda *a, **k: FakeResponse({"status": "running"}))

    assert transcribe.transcribe_one("https://example.com/v.mp4", "v9") == ""
    assert "timed out" in capsys.readouterr().out


def test_transcribe_one_returns_empty_on_api_error(monkeypatch, capsys):
    monkeypatch.setattr(transcribe, "TRANSCRIBE_API_KEY", "fake-key")
    monkeypatch.setattr(transcribe.requests, "post",
                        lambda *a, **k: FakeResponse({"error": "quota"}, status_code=429))
    assert transcribe.transcribe_one("https://example.com/v.mp4", "1") == ""
    assert "429" in capsys.readouterr().out


def test_transcribe_one_swallows_network_errors(monkeypatch):
    monkeypatch.setattr(transcribe, "TRANSCRIBE_API_KEY", "fake-key")

    def boom(*args, **kwargs):
        raise transcribe.requests.RequestException("connection reset")

    monkeypatch.setattr(transcribe.requests, "post", boom)
    assert transcribe.transcribe_one("https://example.com/v.mp4", "1") == ""


def test_transcribe_batch_falls_back_to_description(monkeypatch):
    monkeypatch.setattr(transcribe, "TRANSCRIBE_API_KEY", "")
    videos = [{"video_id": "1", "share_url": "https://example.com/1", "desc": "caption one"},
              {"id": "2", "video_url": "https://example.com/2", "desc": "caption two"}]

    out = transcribe.transcribe_batch(videos, delay=0)
    assert out == {"1": "caption one", "2": "caption two"}


def test_transcribe_batch_uses_index_when_no_id_and_no_url(monkeypatch):
    monkeypatch.setattr(transcribe, "TRANSCRIBE_API_KEY", "")
    out = transcribe.transcribe_batch([{"desc": "only a caption"}, {"title": "empty"}], delay=0)
    assert out == {"0": "only a caption", "1": ""}


def test_transcribe_batch_prefers_api_text(monkeypatch):
    monkeypatch.setattr(transcribe, "transcribe_one", lambda url, vid: f"asr:{vid}")
    videos = [{"video_id": "1", "share_url": "https://example.com/1", "desc": "caption"}]
    assert transcribe.transcribe_batch(videos, delay=0) == {"1": "asr:1"}


def test_transcribe_batch_on_empty_list():
    assert transcribe.transcribe_batch([], delay=0) == {}
