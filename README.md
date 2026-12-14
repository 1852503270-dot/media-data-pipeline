# Media Data Pipeline

**Scrape → transcribe → clean → index.** A reproducible pipeline that turned 575+ long videos into a searchable Markdown knowledge base — with **checksum-verified 0-loss incremental sync**.

![pipeline](screenshots/pipeline.png)
<!-- 【主人填：流程示意图或终端跑批截图 -->

## What it does

- **Incremental scraping** — pulls new items from a creator's feed, dedupes by ID, skips what's already fetched; re-runs pick up exactly where the last batch stopped
- **Transcription** — audio → text via ASR with engine fallback; long files chunked automatically
- **Cleaning & enrichment** — strips noise, generates per-item summaries, builds a tag/title index
- **Dual output** — structured records into **SQLite** (queryable) + clean **Markdown** files (Obsidian-compatible knowledge base)
- **Verification built in** — per-file checksums; final audit: **575/575 records, 0 missing**

## Tech stack

`Python` · `f2 (video fetching)` · `ASR transcription` · `SQLite` · `Markdown`

<!-- 【主人填：ASR转写引擎的实际名字，比如 faster-whisper / 剪映导出 / 其他，替换上面那行 -->

## Key numbers

| Metric | Value |
|---|---|
| Media files processed | 575+ |
| Sync audit | checksum-verified, 0 missing records |
| Output | SQLite index + Markdown knowledge base (900+ files) |
| Resume capability | incremental, crash-safe re-runs |

## Pipeline stages

```mermaid
flowchart LR
    A[Feed crawl] --> B[Dedup by ID]
    B --> C[Download]
    C --> D[ASR transcribe<br/>chunking + engine fallback]
    D --> E[(SQLite index<br/>query / metrics)]
    D --> F[Markdown notes<br/>searchable KB]
    C -. checksum .-> V[Per-file verification]
```

## Project layout

```
├── src/
│   ├── crawler.py        # feed crawl + incremental dedup
│   ├── transcribe.py     # ASR with chunking & fallback
│   ├── clean.py          # text cleaning + summaries
│   └── index.py          # SQLite + Markdown writer
├── screenshots/
├── requirements.txt
└── .env.example
```

## Quick start

```bash
pip install -r requirements.txt
python src/crawler.py --target <feed-url> --out ./data
python src/transcribe.py --in ./data/audio --out ./data/text
python src/index.py --build
```

---
*Note: demo data uses public sample media. The 575-file production run is referenced as scale evidence.*
