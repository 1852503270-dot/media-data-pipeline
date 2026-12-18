"""Shared fixtures: the whole suite is offline and key-free.

Every test runs with network sockets blocked and API keys blanked, so a test
that accidentally reaches for the network fails loudly instead of passing on
a developer machine that happens to have a .env file.
"""
from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    """Blank credentials and block real sockets for every test."""
    import clean
    import config
    import transcribe

    monkeypatch.setattr(config, "LLM_API_KEY", "")
    monkeypatch.setattr(config, "TRANSCRIBE_API_KEY", "")
    monkeypatch.setattr(clean, "LLM_API_KEY", "")
    monkeypatch.setattr(clean, "LLM_BASE_URL", "http://llm.invalid/chat")
    monkeypatch.setattr(transcribe, "TRANSCRIBE_API_KEY", "")
    monkeypatch.setattr(transcribe, "TRANSCRIBE_BASE_URL", "http://asr.invalid/v1")

    def _blocked(*args, **kwargs):
        raise AssertionError("offline test attempted a real network connection")

    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)


@pytest.fixture
def sample_feed() -> list:
    """Three-item mock creator feed (same shape as demo.SAMPLE_FEED)."""
    return [
        {"video_id": "7380000000000000001",
         "title": "Why most side projects die at month 3",
         "desc": "On the three failure modes of side projects.",
         "share_url": "https://example.com/watch/0001", "author": "Sample Creator",
         "author_id": "creator-001", "publish_time": 1767225600, "duration": 245,
         "stats": {"likes": 12400, "comments": 432, "shares": 210, "favorites": 3800}},
        {"video_id": "7380000000000000002",
         "title": "The 2-hour deep work block",
         "desc": "A concrete scheduling template for deep work.",
         "share_url": "https://example.com/watch/0002", "author": "Sample Creator",
         "author_id": "creator-001", "publish_time": 1767484800, "duration": 180,
         "stats": {"likes": 8900, "comments": 210, "shares": 96, "favorites": 2100}},
        {"video_id": "7380000000000000003",
         "title": "Reading 52 books a year",
         "desc": "A reading system: triage, skimming, and when to quit.",
         "share_url": "https://example.com/watch/0003", "author": "Sample Creator",
         "author_id": "creator-001", "publish_time": 1767744000, "duration": 310,
         "stats": {"likes": 15600, "comments": 520, "shares": 340, "favorites": 5200}},
    ]


@pytest.fixture
def sample_results(sample_feed) -> list:
    """Enriched results (stage-3 output) ready for index.write_all."""
    ai = {
        "7380000000000000001": {
            "summary": "Side projects die from scope creep and missing feedback loops.",
            "concepts": ["scope creep", "feedback loop", "validation window"],
            "key_points": ["Build with users", "Test monetization early"],
            "tags": ["startups", "productivity"]},
        "7380000000000000002": {
            "summary": "Protect deep work structurally: one two-hour block before 10am.",
            "concepts": ["deep work", "pre-commitment", "decision fatigue"],
            "key_points": ["Time-block early", "Remove the phone"],
            "tags": ["deep work", "focus"]},
        "7380000000000000003": {
            "summary": "Reading volume comes from triage, not speed.",
            "concepts": ["reading triage", "skim first", "note-taking"],
            "key_points": ["Decide depth first", "Three takeaways max"],
            "tags": ["reading", "learning"]},
    }
    return [{"video": v, "video_id": v["video_id"],
             "transcript": v["desc"], "ai_summary": ai[v["video_id"]]}
            for v in sample_feed]
