# Media Data Pipeline

[![CI](https://github.com/1852503270-dot/media-data-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/1852503270-dot/media-data-pipeline/actions/workflows/ci.yml)

**Scrape → transcribe → clean → index.** A reproducible, resumable pipeline that turns long-form video feeds into a searchable Markdown knowledge base with an SQLite mirror — with **id-level dedup and crash-safe incremental sync**.

## What it does

- **Incremental scraping** — pulls new items from a creator's feed, dedupes by ID, skips what's already fetched; re-runs pick up exactly where the last batch stopped
- **Transcription** — audio → text via ASR (submit + poll), with description fallback so no item is ever left without text
- **Cleaning & enrichment** — strips noise markers, generates per-item summaries, concepts, key points and tags via any OpenAI-compatible LLM; degrades to plain truncation when no key is configured
- **Dual output** — structured records into **SQLite** (queryable) + clean **Markdown** files (Obsidian-compatible knowledge base)
- **Verification built in** — id-level dedup, atomic checkpoints between stages, and an offline test suite that pins the resume/dedup semantics

## Tech stack

`Python 3.11+` · `external downloader CLI (pluggable)` · `transcript API (submit + poll)` · `OpenAI-compatible LLM` · `SQLite` · `Markdown vault` · `pytest` · `GitHub Actions`

## Key numbers

| Metric | Value |
|---|---|
| Media files processed (production run) | 575 |
| Sync audit (production run) | id-level dedup, 0 missing records |
| Output | SQLite index + Markdown knowledge base (900+ files) |
| Resume capability | incremental, crash-safe re-runs |
| Test suite | **76 offline tests** — no keys, no network, ~0.6 s |
| CI | Python 3.12 full suite · Python 3.11 `py_compile` + demo smoke |

## Pipeline stages

```mermaid
flowchart LR
    A[Feed crawl] --> B[Dedup by ID]
    B --> C[Download]
    C --> D[ASR transcribe<br/>description fallback]
    D --> E[(SQLite index<br/>query / metrics)]
    D --> F[Markdown notes<br/>searchable KB]
    B -. atomic checkpoint<br/>after success .-> S[(fetched.json)]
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
├── tests/
│   ├── conftest.py          # offline guard: sockets blocked, keys blanked
│   ├── test_crawler.py      # dedup, resume, fetcher parsing, shell quoting
│   ├── test_transcribe.py   # submit/poll, failure + description fallback
│   ├── test_clean.py        # noise stripping, LLM degradation ladder
│   ├── test_index.py        # vault layers, index/log tables, SQLite mirror
│   ├── test_ingest.py       # end-to-end stage hand-off + checkpoints
│   └── test_demo.py         # offline demo smoke path
├── .github/workflows/ci.yml
├── requirements.txt
├── requirements-dev.txt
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
[index] Sample Creator: 3 summaries, 9 new concepts, vault=demo_output
[3/3] outputs written:
      kb_index.db
      wiki/concepts/decision_fatigue.md
      wiki/concepts/deep_work.md
      ... (9 concept pages)
      wiki/entities/Sample_Creator.md
      wiki/index.md
      wiki/log.md
      wiki/summaries/Sample Creator·Why_most_side_projects_die_at_month_3_00000001.md
      ... (3 summary pages)

stats: {'summaries': 3, 'concepts': 9, 'entities': 1}
```

## Tests & CI

The suite is fully offline and key-free: `tests/conftest.py` blocks socket
connections, blanks `LLM_API_KEY` / `TRANSCRIBE_API_KEY`, and every HTTP call is
stubbed. A `.env` file is not required (and is never read for real).

```bash
pip install -r requirements-dev.txt
python -m pytest tests -v        # 76 tests
```

| Stage | What is pinned by the tests |
|---|---|
| `crawler` | id dedup (within a batch and against `fetched.json`), resume after `mark_processed`, re-processing when a run crashed before commit, `--limit` capped after dedup, corrupt state file tolerated, fetcher JSON/JSON-lines parsing, shell-injection-safe URL quoting, atomic writes |
| `transcribe` | synchronous and submit+poll responses, failed/timeout tasks, API errors and network exceptions, description fallback, key derivation when an item has no id |
| `clean` | noise-marker stripping, whitespace squeezing, fenced-JSON parsing, and the degradation ladder for missing key / bad JSON / non-object JSON / network error |
| `index` | three vault layers, summary page front-matter, unique filenames for same-title items, `index.md` / `log.md` table rows, SQLite mirror, idempotent re-runs |
| `ingest` | full offline run, checkpoint files are valid JSON, second run finds nothing new, `--skip-fetch`, empty feed, retry after a mid-run failure |
| `demo` | the offline demo builds a complete vault + queryable `kb_index.db` and is stable on re-run |

CI (`.github/workflows/ci.yml`) runs on every push and pull request:

| Job | Python | Steps |
|---|---|---|
| `tests` | 3.12 | install `requirements-dev.txt` → `pytest tests -v` |
| `smoke` | 3.11 | install `requirements.txt` → `py_compile src/*.py` → `python src/demo.py` → verify demo artifacts (3 items, 9 concept links) |

---
*Note: demo data uses public sample media. The 575-file production run is referenced as scale evidence.*
