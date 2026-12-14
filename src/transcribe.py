"""Stage 2 — audio → text via a generic submit+poll transcript API.

Long media is handled by the API itself; if the API is not configured or a
request fails, we fall back to the item description so the pipeline keeps
moving (every item gets text, even if degraded).

    python src/transcribe.py --in ./data/video_list.json [--out ./data/transcripts.json]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import requests

from config import DATA_DIR, TRANSCRIBE_API_KEY, TRANSCRIBE_BASE_URL

POLL_ROUNDS = 30
POLL_INTERVAL = 2.0


def transcribe_one(video_url: str, video_id: str) -> str:
    if not TRANSCRIBE_API_KEY:
        print(f"    - TRANSCRIBE_API_KEY not set, skipping ({video_id})")
        return ""
    headers = {"Authorization": f"Bearer {TRANSCRIBE_API_KEY}",
               "Content-Type": "application/json"}
    try:
        resp = requests.post(f"{TRANSCRIBE_BASE_URL}/transcribe", headers=headers,
                             json={"url": video_url}, timeout=30)
        if resp.status_code != 200:
            print(f"    - API error {resp.status_code}: {resp.text[:100]}")
            return ""
        data = resp.json()
        task_id = data.get("task_id") or data.get("id")
        if not task_id:                    # synchronous response
            return data.get("text") or data.get("transcript") or ""

        for _ in range(POLL_ROUNDS):       # async: poll until done
            time.sleep(POLL_INTERVAL)
            s = requests.get(f"{TRANSCRIBE_BASE_URL}/transcribe/{task_id}",
                             headers={"Authorization": f"Bearer {TRANSCRIBE_API_KEY}"},
                             timeout=10).json()
            if s.get("status") == "completed":
                return s.get("text") or s.get("transcript") or ""
            if s.get("status") == "failed":
                print(f"    - transcription failed: {s.get('error', 'unknown')}")
                return ""
        print(f"    - transcription timed out: {video_id}")
    except Exception as e:
        print(f"    - transcription error: {e}")
    return ""


def transcribe_batch(videos: list, delay: float = 2.0) -> dict:
    """Return {video_id: transcript}. Falls back to the description field."""
    transcripts: dict = {}
    total = len(videos)
    print(f"[transcribe] {total} items")
    for i, v in enumerate(videos):
        vid = str(v.get("video_id") or v.get("id") or i)
        url = v.get("share_url") or v.get("video_url") or ""
        print(f"  [{i + 1}/{total}] {str(v.get('title') or vid)[:40]}...")
        text = transcribe_one(url, vid) if url else ""
        if not text and v.get("desc"):
            text = v["desc"]
            print("    -> description fallback")
        transcripts[vid] = text
        if delay > 0 and i < total - 1:
            time.sleep(delay)
    ok = sum(1 for t in transcripts.values() if t)
    print(f"[transcribe] got text for {ok}/{total}")
    return transcripts


def main() -> None:
    ap = argparse.ArgumentParser(description="Stage 2: transcripts")
    ap.add_argument("--in", dest="src", default=str(DATA_DIR / "video_list.json"))
    ap.add_argument("--out", default=str(DATA_DIR / "transcripts.json"))
    a = ap.parse_args()
    videos = json.loads(Path(a.src).read_text(encoding="utf-8"))
    transcripts = transcribe_batch(videos)
    Path(a.out).write_text(json.dumps(transcripts, ensure_ascii=False, indent=2),
                           encoding="utf-8")
    print(f"[transcribe] saved -> {a.out}")


if __name__ == "__main__":
    main()
