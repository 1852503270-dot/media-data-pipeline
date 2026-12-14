"""Stage 1 — feed crawl with incremental dedup.

Fetches the item list of a creator feed via an external downloader CLI
(FETCHER_CMD), dedupes against previously fetched records, and always keeps a
manual-JSON escape hatch so the pipeline never hard-fails on scraper breakage.

    python src/crawler.py --target <feed-url> --out ./data [--limit 50]
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from config import DATA_DIR, FETCHER_CMD, FETCHER_TIMEOUT


def fetch_via_cli(target: str, out_dir: Path, limit: int) -> list | None:
    """Run the external downloader and read back its JSON output."""
    if not FETCHER_CMD:
        return None
    cmd = FETCHER_CMD.replace("{url}", target)
    if limit > 0:
        cmd += f" --limit {limit}"
    print(f"[fetch] running: {cmd}")
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           timeout=FETCHER_TIMEOUT)
        if r.returncode != 0:
            print(f"[fetch] CLI failed: {(r.stderr or '')[:200]}")
            return None
        # 1) prefer a JSON file the tool wrote into out_dir
        for p in sorted(out_dir.glob("*.json"), key=lambda x: x.stat().st_mtime,
                        reverse=True):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                items = _normalize(data)
                if items:
                    return items
            except json.JSONDecodeError:
                continue
        # 2) try to parse stdout (whole-buffer JSON or JSON lines)
        return parse_json_stream(r.stdout)
    except subprocess.TimeoutExpired:
        print("[fetch] CLI timed out")
    except Exception as e:
        print(f"[fetch] CLI error: {e}")
    return None


def _normalize(data) -> list:
    """Accept the common output shapes: list, {"videos": [...]}, {"items": [...]}."""
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("videos", "items"):
            if isinstance(data.get(key), list):
                return [x for x in data[key] if isinstance(x, dict)]
    return []


def parse_json_stream(stdout: str) -> list:
    try:
        items = _normalize(json.loads(stdout))
        if items:
            return items
    except json.JSONDecodeError:
        pass
    items = []
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return items


def create_manual_template(out_dir: Path) -> Path:
    """Write video_list_example.json so the run can be completed manually."""
    example = [{
        "video_id": "7380000000000000000",
        "title": "Video title",
        "desc": "Video description / caption summary",
        "share_url": "https://example.com/watch/0000",
        "author": "creator name",
        "author_id": "creator id",
        "publish_time": "2026-01-01",
        "duration": 60,
        "stats": {"likes": 1000, "comments": 100, "shares": 50, "favorites": 200},
    }]
    path = out_dir / "video_list_example.json"
    path.write_text(json.dumps(example, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[fetch] manual template written: {path}")
    return path


def load_manual(out_dir: Path) -> list:
    manual = out_dir / "video_list_manual.json"
    if manual.is_file():
        items = _normalize(json.loads(manual.read_text(encoding="utf-8")))
        print(f"[fetch] loaded {len(items)} items from manual JSON")
        return items
    create_manual_template(out_dir)
    print("[fetch] no manual JSON found — fill video_list_manual.json and re-run")
    return []


def crawl(target: str, out_dir: Path, limit: int = 0) -> list:
    """Fetch + dedupe. Returns only items not present in fetched.json."""
    out_dir.mkdir(parents=True, exist_ok=True)
    items = fetch_via_cli(target, out_dir, limit)
    if not items:
        items = load_manual(out_dir)
    if limit > 0:
        items = items[:limit]

    state_path = out_dir / "fetched.json"
    seen: set = set()
    if state_path.is_file():                      # incremental: skip already fetched
        seen = set(json.loads(state_path.read_text(encoding="utf-8")))

    fresh = []
    for it in items:
        vid = str(it.get("video_id") or it.get("id") or "")
        if vid and vid not in seen:
            fresh.append(it)
            seen.add(vid)
    state_path.write_text(json.dumps(sorted(seen), ensure_ascii=False), encoding="utf-8")
    print(f"[fetch] total={len(items)} fresh={len(fresh)} (deduped by id)")
    return fresh


def main() -> None:
    ap = argparse.ArgumentParser(description="Stage 1: feed crawl + incremental dedup")
    ap.add_argument("--target", required=True, help="creator feed URL")
    ap.add_argument("--out", default=str(DATA_DIR), help="data directory")
    ap.add_argument("--limit", type=int, default=0, help="max items (0 = all)")
    a = ap.parse_args()
    fresh = crawl(a.target, Path(a.out), a.limit)
    (Path(a.out) / "video_list.json").write_text(
        json.dumps(fresh, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[fetch] saved {len(fresh)} items -> video_list.json")


if __name__ == "__main__":
    main()
