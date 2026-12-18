"""Stage 4 — dual output: SQLite index + Obsidian-style Markdown vault.

Writes three vault layers (Obsidian [[wikilink]] style):
  wiki/summaries/  one page per item (metadata front-matter + summary + transcript)
  wiki/concepts/   one page per extracted concept, back-linked to items
  wiki/entities/   one page per creator, listing their concepts and items
plus wiki/index.md (three tables) and wiki/log.md (run log), and an SQLite
database (kb_index.db) mirroring everything for SQL queries.

    python src/index.py --results ./data/results.json [--kb ~/kb_vault]
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from config import DATA_DIR, KB_ROOT

TODAY = datetime.now().strftime("%Y-%m-%d")


def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|]', "_", name)
    name = re.sub(r"\s+", "_", name)
    return name[:80]


def _fmt_time(t) -> str:
    if isinstance(t, (int, float)) and t > 0:
        return datetime.fromtimestamp(t).strftime("%Y-%m-%d")
    return str(t or "")


# ------------------------------------------------------- page templates

def summary_page(result: dict, author: str) -> str:
    v, ai = result["video"], result["ai_summary"]
    title = str(v.get("title") or v.get("desc") or result["video_id"])[:60]
    pub = _fmt_time(v.get("publish_time"))
    dur = int(v.get("duration") or 0)
    st = v.get("stats") or {}
    likes = st.get("likes", 0)
    concepts = "".join(f'\n  - "[[{c}]]"' for c in ai.get("concepts", []))
    md = f"""---
title: {author}·{title}
type: summary
source_type: video
source_url: {v.get("share_url", "")}
author: {author}
published: {pub}
duration: {dur}s
related:{concepts}
tags: {json.dumps(ai.get("tags", []), ensure_ascii=False)}
created: {TODAY}
---

# {author} · {title}

## Video info
- Creator: {author}
- Published: {pub}
- Duration: {dur // 60}m{dur % 60}s
- Stats: {likes} likes, {st.get("comments", 0)} comments

## Summary

{ai.get("summary", "(no summary)")}
"""
    if ai.get("key_points"):
        md += "\n## Key points\n\n"
        md += "".join(f"{i}. {p}\n" for i, p in enumerate(ai["key_points"], 1))
    if result.get("transcript"):
        md += f"\n## Transcript\n\n{result['transcript'][:3000]}\n"
    md += f"\n## Source\n- {v.get('share_url', '')}\n"
    return md


def concept_page(name: str, related: list, author: str) -> str:
    links = "".join(
        f'\n  - "[[{author}·{str(v["video"].get("title") or v["video_id"])[:60]}]]"'
        for v in related)
    snippets = [v["ai_summary"]["summary"][:200] for v in related
                if name in v["ai_summary"].get("summary", "")][:3]
    body = "".join(f"### Source {i}\n{s}\n\n" for i, s in enumerate(snippets, 1))
    return f"""---
title: {name}
type: concept
sources:{links}
related: []
created: {TODAY}
updated: {TODAY}
---

# {name}

## TLDR
A concept appearing in {author}'s video content.

## Core content

{body}## Sources
- {author}'s videos ({len(related)} related items)
"""


def entity_page(author: str, author_id: str, count: int, concepts: list) -> str:
    links = "".join(f'\n  - "[[{c}]]"' for c in concepts)
    # built outside the f-string below: a backslash inside an f-string
    # expression is only legal from Python 3.12 on
    concept_list = "".join(f"- [[{c}]]\n" for c in concepts[:10])
    return f"""---
title: {author}
type: entity
entity_type: creator
author_id: {author_id}
video_count: {count}
related:{links}
created: {TODAY}
updated: {TODAY}
---

# {author}

## Profile
- Items ingested: {count}

## Content areas

{concept_list}
"""


# ------------------------------------------------------- index.md / log.md

def add_table_row(content: str, section: str, row: str) -> str:
    lines, insert, inside = content.split("\n"), -1, False
    for i, line in enumerate(lines):
        s = line.strip()
        if s == section:
            inside = True
            continue
        if inside and s.startswith("## "):
            insert = i
            break
        if inside and s.startswith("|"):
            insert = i + 1
    if insert > 0:
        lines.insert(insert, row)
    return "\n".join(lines)


def update_index_md(wiki: Path, results: list, author: str, concepts: dict):
    index_path = wiki / "index.md"
    content = index_path.read_text(encoding="utf-8") if index_path.is_file() else \
        "# Knowledge Base Index\n\n## Concepts\n\n| Concept | Date | Source |\n|---|---|---|\n\n## Entities\n\n| Entity | Type | Date |\n|---|---|---|\n\n## Summaries\n\n| Note | Type | Date |\n|---|---|---|\n"
    for cname in concepts:
        if f"[[{cname}]]" not in content:
            content = add_table_row(content, "## Concepts",
                                    f"| [[{cname}]] | {TODAY} | {author} |")
    if f"[[{author}]]" not in content:
        content = add_table_row(content, "## Entities",
                                f"| [[{author}]] | creator | {TODAY} |")
    for r in results:
        t = str(r["video"].get("title") or r["video_id"])[:60]
        st = f"{author}·{t}"
        if f"[[{st}]]" not in content:
            content = add_table_row(content, "## Summaries",
                                    f"| [[{st}]] | video | {TODAY} |")
    index_path.write_text(content, encoding="utf-8")


def update_log_md(wiki: Path, author: str, stats: dict, n_items: int):
    log_path = wiki / "log.md"
    entry = (f"\n### {TODAY} — batch ingest: {author}\n"
             f"- items: {n_items}\n"
             f"- generated: {stats['summaries']} summaries + "
             f"{stats['concepts']} concepts + {stats['entities']} entities\n"
             f"- time: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
    content = (log_path.read_text(encoding="utf-8") + entry
               if log_path.is_file() else "# Knowledge Base · Run Log\n" + entry)
    log_path.write_text(content, encoding="utf-8")


# ------------------------------------------------------- SQLite mirror

def write_sqlite(db: Path, results: list, author: str, concepts: dict):
    con = sqlite3.connect(db)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS items(
      video_id TEXT PRIMARY KEY, author TEXT, title TEXT,
      source_url TEXT, publish_time TEXT, duration INTEGER,
      likes INTEGER, summary TEXT, tags TEXT, created TEXT);
    CREATE TABLE IF NOT EXISTS concepts(
      name TEXT, item_id TEXT, PRIMARY KEY(name, item_id));
    """)
    for r in results:
        v, ai = r["video"], r["ai_summary"]
        st = v.get("stats") or {}
        con.execute("INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (str(r["video_id"]), author,
                     str(v.get("title") or v.get("desc") or "")[:200],
                     v.get("share_url", ""), _fmt_time(v.get("publish_time")),
                     int(v.get("duration") or 0),
                     int(st.get("likes", 0) or 0),
                     ai.get("summary", ""),
                     json.dumps(ai.get("tags", []), ensure_ascii=False), TODAY))
        for c in ai.get("concepts", []):
            con.execute("INSERT OR IGNORE INTO concepts VALUES(?,?)", (c, str(r["video_id"])))
    con.commit()
    con.close()


# ------------------------------------------------------- main writer

def write_all(results: list, kb_root: Path) -> dict:
    """Write the full vault + SQLite mirror. Returns stats."""
    if not results:
        return {"summaries": 0, "concepts": 0, "entities": 0}
    wiki = kb_root / "wiki"
    for sub in ("summaries", "concepts", "entities"):
        (wiki / sub).mkdir(parents=True, exist_ok=True)

    first = results[0]["video"]
    author = first.get("author") or first.get("nickname") or "unknown-creator"
    author_id = str(first.get("author_id") or "")
    stats = {"summaries": 0, "concepts": 0, "entities": 0}
    concepts: dict = {}

    for r in results:                                    # 1) summary pages
        title = str(r["video"].get("title") or r["video"].get("desc") or r["video_id"])[:60]
        # deterministic name (title + short id): re-runs overwrite, never duplicate.
        # use the TAIL of the id — long numeric ids (e.g. 7380000000000000001)
        # share their first 8 digits, which made same-title items collide
        fp = wiki / "summaries" / f"{author}·{sanitize_filename(title)}_{str(r['video_id'])[-8:]}.md"
        fp.write_text(summary_page(r, author), encoding="utf-8")
        stats["summaries"] += 1
        for c in r["ai_summary"].get("concepts", []):
            concepts.setdefault(c, []).append(r)

    existing = wiki / "index.md"                         # 2) concept pages (new only)
    have = set(re.findall(r"\[\[(.+?)\]\]", existing.read_text(encoding="utf-8"))) \
        if existing.is_file() else set()
    for cname, related in concepts.items():
        if cname in have:
            continue
        cf = wiki / "concepts" / f"{sanitize_filename(cname)}.md"
        if not cf.exists():
            cf.write_text(concept_page(cname, related, author), encoding="utf-8")
            stats["concepts"] += 1

    (wiki / "entities" / f"{sanitize_filename(author)}.md").write_text(   # 3) entity page
        entity_page(author, author_id, len(results), list(concepts)), encoding="utf-8")
    stats["entities"] = 1

    update_index_md(wiki, results, author, concepts)     # 4) index + log
    update_log_md(wiki, author, stats, len(results))
    write_sqlite(kb_root / "kb_index.db", results, author, concepts)  # 5) SQLite

    print(f"[index] {author}: {stats['summaries']} summaries, "
          f"{stats['concepts']} new concepts, vault={kb_root}")
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description="Stage 4: SQLite + Markdown vault")
    ap.add_argument("--results", default=str(DATA_DIR / "results.json"))
    ap.add_argument("--kb", default=str(KB_ROOT))
    a = ap.parse_args()
    results = json.loads(Path(a.results).read_text(encoding="utf-8"))
    write_all(results, Path(a.kb))


if __name__ == "__main__":
    main()
