"""Stage 3 — text cleaning and the graceful LLM degradation ladder."""
from __future__ import annotations

import clean


def test_clean_text_strips_noise_markers():
    assert clean.clean_text("[music] real content [Applause] here") == "real content here"


def test_clean_text_squeezes_whitespace():
    assert clean.clean_text("a \t b\n\n\n\nc") == "a b\n\nc"


def test_enrich_one_empty_transcript_marks_no_content():
    assert clean.enrich_one("", {"title": "t"})["summary"] == "(no text content)"


def test_enrich_one_without_key_truncates_transcript():
    text = "deep work " * 100
    out = clean.enrich_one(text, {"title": "t"})
    assert out["summary"] == text[:500]
    assert out["concepts"] == [] and out["key_points"] == [] and out["tags"] == []


def test_enrich_one_parses_fenced_json(monkeypatch):
    monkeypatch.setattr(clean, "LLM_API_KEY", "fake-key")
    monkeypatch.setattr(clean, "llm_chat", lambda prompt: """```json
{"summary": "s", "concepts": ["c1"], "key_points": ["k1"], "tags": ["t1"]}```""")
    out = clean.enrich_one("some transcript", {"title": "t", "author": "a"})
    assert out == {"summary": "s", "concepts": ["c1"], "key_points": ["k1"], "tags": ["t1"]}


def test_enrich_one_degrades_on_invalid_json(monkeypatch):
    monkeypatch.setattr(clean, "LLM_API_KEY", "fake-key")
    monkeypatch.setattr(clean, "llm_chat", lambda prompt: "not json at all")
    out = clean.enrich_one("transcript text", {"title": "t"})
    assert out["summary"] == "transcript text"
    assert out["concepts"] == []


def test_enrich_one_degrades_when_llm_returns_a_json_list(monkeypatch):
    """Valid JSON but not an object used to raise AttributeError and kill the run."""
    monkeypatch.setattr(clean, "LLM_API_KEY", "fake-key")
    monkeypatch.setattr(clean, "llm_chat", lambda prompt: '["unexpected", "shape"]')
    out = clean.enrich_one("transcript text", {"title": "t"})
    assert out["summary"] == "transcript text"


def test_enrich_one_degrades_on_network_error(monkeypatch):
    import urllib.error

    monkeypatch.setattr(clean, "LLM_API_KEY", "fake-key")

    def boom(prompt):
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(clean, "llm_chat", boom)
    assert clean.enrich_one("transcript text", {"title": "t"})["summary"] == "transcript text"


def test_enrich_all_adds_ai_summary_to_every_item():
    results = [{"video": {"title": "a"}, "video_id": "1", "transcript": "text one"},
               {"video": {"title": "b"}, "video_id": "2", "transcript": ""}]
    out = clean.enrich_all(results, delay=0)
    assert len(out) == 2
    assert all("ai_summary" in r for r in out)
    assert out[1]["ai_summary"]["summary"] == "(no text content)"
