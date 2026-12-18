"""Stage 1 — feed crawl with incremental dedup.

Fetches the item list of a creator feed via an external downloader CLI
(FETCHER_CMD), dedupes against previously fetched records, and always keeps a
manual-JSON escape hatch so the pipeline never hard-fails on scraper breakage.

    python src/crawler.py --target <feed-url> --out ./data [--limit 50]
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
from pathlib import Path

from config import DATA_DIR, FETCHER_CMD, FETCHER_TIMEOUT

# Files owned by the pipeline itself; never treat them as fetcher output.
RESERVED_JSON_FILES = {
    "fetched.json", "video_list.json", "video_list_manual.json",
    "video_list_example.json", "transcripts.json", "results.json",
}


def atomic_write_json(path: Path, data) -> None:
    """Write JSON so a crash can never leave a truncated file behind."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def quote_for_shell(target: str) -> str:
    """Quote a target so shell metacharacters cannot break out of the
    FETCHER_CMD template when it is run with shell=True.

    POSIX shells: shlex.quote() wraps the value in single quotes.
    Windows cmd.exe ignores single quotes and still honors & | < > ( )
    as command separators, so the value is wrapped in double quotes
    instead (metacharacters inside double quotes stay literal); inner
    double quotes are doubled, which cmd.exe keeps inside the quoted
    region. Residual risk: %VAR% expansion still applies inside quotes.
    """
    if os.name == "nt":
        return '"{}"'.format(target.replace('"', '""'))
    return shlex.quote(target)


def fetch_via_cli(target: str, out_dir: Path, limit: int) -> list | None:
    """Run the external downloader and read back its JSON output."""
    if not FETCHER_CMD:
        return None
    # quote the target so shell metacharacters in the URL (--target input)
    # cannot be executed by the FETCHER_CMD shell invocation
    cmd = FETCHER_CMD.replace("{url}", quote_for_shell(target))
    if limit > 0:
        cmd += f" --limit {limit}"
    print(f"[fetch] running: {cmd}")
    try:
        # snapshot before the run: only files created/updated by THIS run count
        before = {p.name: p.stat().st_mtime for p in out_dir.glob("*.json")}
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           timeout=FETCHER_TIMEOUT)
        if r.returncode != 0:
            print(f"[fetch] CLI failed: {(r.stderr or '')[:200]}")
            return None
        # 1) prefer a JSON file the tool wrote into out_dir during this run
        fresh_files = [p for p in out_dir.glob("*.json")
                       if p.name not in RESERVED_JSON_FILES
                       and (p.name not in before
                            or p.stat().st_mtime > before[p.name])]
        for p in sorted(fresh_files, key=lambda x: x.stat().st_mtime,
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


def load_seen(out_dir: Path) -> set:
    """Load committed video ids; a corrupt file is tolerated (never blocks a run)."""
    state_path = out_dir / "fetched.json"
    if not state_path.is_file():
        return set()
    try:
        return set(json.loads(state_path.read_text(encoding="utf-8")))
    except json.JSONDecodeError:
        print(f"[fetch] WARNING: {state_path.name} is corrupt — treating as empty, "
              "previously processed items may be re-processed")
        return set()


def crawl(target: str, out_dir: Path, limit: int = 0) -> list:
    """Fetch + dedupe. Returns only items not present in fetched.json.

    Does NOT commit ids to fetched.json — the caller must call
    mark_processed() only after the batch has been processed successfully,
    otherwise a crash between stages would make re-runs silently skip the
    never-processed items.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    items = fetch_via_cli(target, out_dir, limit)
    if not items:
        items = load_manual(out_dir)

    seen = load_seen(out_dir)                     # incremental: skip processed

    fresh = []
    batch_seen: set = set()                       # dedupe within one fetch result
    for it in items:
        vid = str(it.get("video_id") or it.get("id") or "")
        if vid and vid not in seen and vid not in batch_seen:
            fresh.append(it)
            batch_seen.add(vid)
    # cap AFTER dedup: capping the raw feed would keep returning the same
    # already-processed head of the list and re-runs would never advance
    if limit > 0:
        fresh = fresh[:limit]
    print(f"[fetch] total={len(items)} fresh={len(fresh)} (deduped by id)")
    return fresh


def mark_processed(out_dir: Path, videos: list) -> None:
    """Commit processed video ids to fetched.json (atomic)."""
    state_path = out_dir / "fetched.json"
    seen = load_seen(out_dir)
    for v in videos:
        vid = str(v.get("video_id") or v.get("id") or "")
        if vid:
            seen.add(vid)
    atomic_write_json(state_path, sorted(seen))


def main() -> None:
    ap = argparse.ArgumentParser(description="Stage 1: feed crawl + incremental dedup")
    ap.add_argument("--target", required=True, help="creator feed URL")
    ap.add_argument("--out", default=str(DATA_DIR), help="data directory")
    ap.add_argument("--limit", type=int, default=0, help="max items (0 = all)")
    a = ap.parse_args()
    fresh = crawl(a.target, Path(a.out), a.limit)
    atomic_write_json(Path(a.out) / "video_list.json", fresh)
    print(f"[fetch] saved {len(fresh)} items -> video_list.json")


if __name__ == "__main__":
    main()
