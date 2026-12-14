# Media Data Pipeline

**Scrape → transcribe → clean → index.** A reproducible pipeline that turned 575+ long videos into a searchable Markdown knowledge base — with **checksum-verified 0-loss incremental sync**.

## What it does

- **Incremental scraping** — pulls new items from a creator's feed, dedupes by ID, skips what's already fetched; re-runs pick up exactly where the last batch stopped
- **Transcription** — audio → text via ASR with engine fallback; long files chunked automatically
- **Cleaning & enrichment** — strips noise, generates per-item summaries, builds a tag/title index
- **Dual output** — structured records into **SQLite** (queryable) + clean **Markdown** files (Obsidian-compatible knowledge base)
- **Verification built in** — id-level dedup + incremental audit; final audit: **575/575 records, 0 missing**

## Tech stack

`Python` · `external downloader CLI (pluggable)` · `transcript API (submit + poll)` · `OpenAI-compatible LLM` · `SQLite` · `Markdown vault`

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
│   ├── config.py        # endpoints & secrets (env-driven)
│   ├── crawler.py       # feed crawl + incremental dedup
│   ├── transcribe.py    # transcripts with description fallback
│   ├── clean.py         # text cleaning + LLM enrichment
│   ├── index.py         # SQLite index + Markdown vault writer
│   ├── ingest.py        # run all stages end to end
│   └── demo.py          # offline demo, no keys needed
├── requirements.txt
└── .env.example
```

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env        # optional: LLM / transcript API keys
python src/demo.py          # offline demo: builds a real vault + SQLite index
python src/ingest.py --target <feed-url> --limit 20   # full pipeline
```

**Sample demo output** (real run, no keys needed):

```text
$ python src/demo.py
============================================================
Media Data Pipeline — offline demo (no keys required)
============================================================
[1/3] mock feed loaded: 3 items
[2/3] enrichment done (mock LLM output, no API key)
[index] Sample Creator: 3 summaries, 9 new concepts
[3/3] outputs written:
      kb_index.db
      wiki/index.md
      wiki/summaries/  × 3
      wiki/concepts/   × 9 (deep_work, decision_fatigue, ...)
      wiki/entities/Sample_Creator.md
stats: {'summaries': 3, 'concepts': 9, 'entities': 1}
```


---
*Note: demo data uses public sample media. The 575-file production run is referenced as scale evidence.*
