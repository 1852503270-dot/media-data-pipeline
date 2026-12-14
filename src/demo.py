"""Offline demo — runs the full pipeline WITHOUT network, LLM or ASR keys.

Builds a mock creator feed (3 sample videos with fake transcripts), then
runs stages 3-4 for real: AI enrichment degrades to truncation (no key),
and the Markdown vault + SQLite index are written exactly as in production.

    python src/demo.py            # output -> ./demo_output/
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from clean import enrich_all      # noqa: E402
from index import write_all       # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "demo_output"

SAMPLE_FEED = [
    {"video_id": "7380000000000000001",
     "title": "Why most side projects die at month 3",
     "desc": "On the three failure modes of side projects and how to survive them.",
     "share_url": "https://example.com/watch/0001", "author": "Sample Creator",
     "author_id": "creator-001", "publish_time": 1767225600, "duration": 245,
     "stats": {"likes": 12400, "comments": 432, "shares": 210, "favorites": 3800}},
    {"video_id": "7380000000000000002",
     "title": "The 2-hour deep work block that changed my week",
     "desc": "A concrete scheduling template for protecting deep work time.",
     "share_url": "https://example.com/watch/0002", "author": "Sample Creator",
     "author_id": "creator-001", "publish_time": 1767484800, "duration": 180,
     "stats": {"likes": 8900, "comments": 210, "shares": 96, "favorites": 2100}},
    {"video_id": "7380000000000000003",
     "title": "Reading 52 books a year without burning out",
     "desc": "A reading system: triage, skimming, and when to quit a book.",
     "share_url": "https://example.com/watch/0003", "author": "Sample Creator",
     "author_id": "creator-001", "publish_time": 1767744000, "duration": 310,
     "stats": {"likes": 15600, "comments": 520, "shares": 340, "favorites": 5200}},
]

SAMPLE_TRANSCRIPTS = {
    "7380000000000000001":
        "[music] Most side projects don't die from lack of skill, they die from "
        "scope creep and missing feedback loops. Failure mode one: building for "
        "months without a single user. Failure mode two: no monetization test by "
        "week four. Failure mode three: treating it as a hobby with no weekly "
        "review cadence. The fix is a 90-day validation window with explicit "
        "kill criteria — if you get zero traction, pivot or stop.",
    "7380000000000000002":
        "Deep work needs protection, not motivation. My template: one two-hour "
        "block before 10am, phone in another room, one task pre-written the night "
        "before. The pre-commitment removes decision fatigue. Measured over eight "
        "weeks, output per week roughly doubled compared to scattered sessions.",
    "7380000000000000003":
        "Reading more isn't about speed. Triage first: read the table of contents "
        "and the intro, then decide full read, skim, or quit. Most books deserve a "
        "skim. Quitting early is a feature, not a failure. I keep one note per "
        "book with three takeaways maximum — that's what actually sticks.",
}

# Mock LLM enrichment output so the demo shows the full three-layer vault
# (summaries / concepts / entities) without needing an API key. In production
# clean.enrich_all fills this in via the configured LLM.
MOCK_AI_SUMMARY = {
    "7380000000000000001": {
        "summary": "Side projects die from scope creep and missing feedback loops, "
                   "not lack of skill. Three failure modes: no users for months, no "
                   "monetization test by week four, no weekly review. Fix: a 90-day "
                   "validation window with explicit kill criteria.",
        "concepts": ["scope creep", "feedback loop", "validation window"],
        "key_points": ["Build with user contact from week one",
                       "Test monetization by week four",
                       "Define kill criteria before starting"],
        "tags": ["startups", "side projects", "productivity"],
    },
    "7380000000000000002": {
        "summary": "Protect deep work structurally: one two-hour block before 10am, "
                   "phone in another room, task pre-written the night before. "
                   "Pre-commitment removes decision fatigue; eight weeks of tracking "
                   "showed roughly doubled weekly output.",
        "concepts": ["deep work", "pre-commitment", "decision fatigue"],
        "key_points": ["Time-block before reactive hours",
                       "Remove the phone from the room",
                       "Pre-write the single task"],
        "tags": ["deep work", "focus", "time management"],
    },
    "7380000000000000003": {
        "summary": "Reading volume comes from triage, not speed: table of contents "
                   "plus intro decides full read, skim, or quit. Most books deserve "
                   "a skim; quitting early is a feature. One note per book with at "
                   "most three takeaways is what sticks.",
        "concepts": ["reading triage", "skim first", "note-taking"],
        "key_points": ["Decide depth before chapter one",
                       "Quitting early is a feature",
                       "Three takeaways max per book"],
        "tags": ["reading", "learning", "knowledge management"],
    },
}


def main() -> None:
    print("=" * 60)
    print("Media Data Pipeline — offline demo (no keys required)")
    print("=" * 60)

    results = [{"video": v, "video_id": v["video_id"],
                "transcript": SAMPLE_TRANSCRIPTS[v["video_id"]],
                "ai_summary": MOCK_AI_SUMMARY[v["video_id"]]}
               for v in SAMPLE_FEED]
    print(f"\n[1/3] mock feed loaded: {len(results)} items")

    # Skip clean.enrich_all here (no network/key) — mock summaries above stand in.
    print("[2/3] enrichment done (mock LLM output, no API key)")

    stats = write_all(results, OUT)                 # real vault + SQLite output
    print("[3/3] outputs written:")
    for p in sorted(OUT.rglob("*")):
        if p.is_file():
            print(f"      {p.relative_to(OUT)}")
    print(f"\nstats: {stats}")
    print(f"\nInspect the vault:  {OUT / 'wiki' / 'index.md'}")
    print(f"Query the index:    sqlite3 {OUT / 'kb_index.db'} "
          f"'SELECT title, summary FROM items'")


if __name__ == "__main__":
    main()
