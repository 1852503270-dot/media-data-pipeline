"""Pipeline entry — run all stages end to end.

    python src/ingest.py --target <feed-url> [--limit 20] [--skip-fetch]

Stages: crawl (dedup) -> transcribe -> clean/enrich -> index (SQLite + vault).
results.json in the data dir is the checkpoint between stages, so any stage
can be re-run independently.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from config import DATA_DIR
from crawler import atomic_write_json, crawl, mark_processed
from transcribe import transcribe_batch
from clean import enrich_all
from index import write_all


def main() -> None:
    ap = argparse.ArgumentParser(description="Media data pipeline")
    ap.add_argument("--target", default="", help="creator feed URL")
    ap.add_argument("--out", default=str(DATA_DIR))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip-fetch", action="store_true",
                    help="reuse video_list.json from a previous run")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    # stage 1 — fetch + incremental dedup
    if a.skip_fetch and (out / "video_list.json").is_file():
        videos = json.loads((out / "video_list.json").read_text(encoding="utf-8"))
        print(f"[fetch] skipped, reused {len(videos)} items")
    else:
        videos = crawl(a.target, out, a.limit)
        atomic_write_json(out / "video_list.json", videos)
    if not videos:
        print("[pipeline] nothing new to process")
        return

    # stage 2 — transcripts (description fallback keeps 100% coverage)
    transcripts = transcribe_batch(videos)
    (out / "transcripts.json").write_text(
        json.dumps(transcripts, ensure_ascii=False, indent=2), encoding="utf-8")

    # stage 3 — AI enrichment
    results = [{"video": v, "video_id": str(v.get("video_id") or i),
                "transcript": transcripts.get(str(v.get("video_id") or i), "")}
               for i, v in enumerate(videos)]
    results = enrich_all(results)
    (out / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    # stage 4 — SQLite + Markdown vault
    stats = write_all(results, out.parent / "kb_vault")

    # commit dedup ids only now: a crash in stages 1-4 leaves fetched.json
    # untouched, so the next run re-fetches and re-processes the same items
    mark_processed(out, videos)
    print(f"[pipeline] done: {stats}")


if __name__ == "__main__":
    main()
