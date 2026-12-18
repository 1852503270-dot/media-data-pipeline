"""Stage 3 — text cleaning + AI enrichment.

Calls an OpenAI-compatible LLM to produce, per item: a compact summary,
extracted concepts, key points and tags. Output is strict JSON; on any
failure we degrade gracefully to a truncated-text summary so the pipeline
never loses an item.

    (used by ingest.py; can also run standalone)
    python src/clean.py --in ./data/results.json
"""
from __future__ import annotations

import json
import re
import time
import urllib.request

from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT

PROMPT = """You are a knowledge-management assistant. Analyze this video content.

Title: {title}
Creator: {author}
Transcript:
---
{transcript}
---

Output STRICT JSON only (no markdown fences):
{{
  "summary": "content summary under 120 words, core points, no filler",
  "concepts": ["concept1", "concept2"],
  "key_points": ["key point 1", "key point 2"],
  "tags": ["tag1", "tag2"]
}}

Rules:
- concepts: professional concepts / theories / methods mentioned (3-8 items)
- key_points: 3-5 main claims or conclusions
- tags: 2-5 topical tags (e.g. investing, psychology, fitness)
- if the content is idle chatter with no substance, concepts and key_points may be empty"""

FALLBACK = {"summary": "", "concepts": [], "key_points": [], "tags": []}


def llm_chat(prompt: str) -> str:
    """Minimal OpenAI-compatible chat call (stdlib only)."""
    body = json.dumps({
        "model": LLM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": 1000,
    }).encode("utf-8")
    req = urllib.request.Request(
        LLM_BASE_URL, data=body, method="POST",
        headers={"Authorization": f"Bearer {LLM_API_KEY}",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))["choices"][0]["message"]["content"]


def clean_text(text: str) -> str:
    """Light cleaning: strip noise markers and squeeze whitespace."""
    text = re.sub(r"\[[^\]]{0,20}(music|applause|laughter)[^\]]{0,20}\]", " ", text, flags=re.I)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def enrich_one(transcript: str, info: dict) -> dict:
    """Return {summary, concepts, key_points, tags} for one item."""
    transcript = clean_text(transcript)
    if not transcript:
        return {**FALLBACK, "summary": "(no text content)"}
    if not LLM_API_KEY:                        # degrade: plain truncation
        return {**FALLBACK, "summary": transcript[:500]}

    prompt = PROMPT.format(title=(info.get("title") or info.get("desc") or "")[:100],
                           author=info.get("author", "unknown"),
                           transcript=transcript[:4000])
    try:
        content = llm_chat(prompt).strip()
        content = re.sub(r"^```json\s*", "", content)
        content = re.sub(r"\s*```$", "", content)
        data = json.loads(content)
        return {"summary": data.get("summary", transcript[:500]),
                "concepts": data.get("concepts", []) or [],
                "key_points": data.get("key_points", []) or [],
                "tags": data.get("tags", []) or []}
    except (json.JSONDecodeError, KeyError, OSError, AttributeError, TypeError) as e:
        print(f"    - enrichment degraded ({type(e).__name__}), using truncation")
        return {**FALLBACK, "summary": transcript[:500]}


def enrich_all(results: list, delay: float = 1.0) -> list:
    """results: [{video, video_id, transcript}] -> adds 'ai_summary' to each."""
    total = len(results)
    print(f"[clean] enriching {total} items")
    for i, r in enumerate(results):
        print(f"  [{i + 1}/{total}] {str(r['video'].get('title') or r['video_id'])[:40]}...")
        r["ai_summary"] = enrich_one(r["transcript"], r["video"])
        if delay > 0 and i < total - 1:
            time.sleep(delay)
    print("[clean] done")
    return results
