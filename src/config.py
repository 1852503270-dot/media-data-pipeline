"""Central configuration for the media data pipeline.

All credentials and endpoints come from environment variables / .env.
Secrets are never committed.
"""
import os
from pathlib import Path

try:                      # optional: load .env if python-dotenv is installed
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

# ------------------------------------------------- LLM (OpenAI-compatible)
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.example-llm.com/v1/chat/completions")
LLM_MODEL = os.getenv("LLM_MODEL", "chat-model")
LLM_TIMEOUT = 60

# ------------------------------------------------- transcript (ASR) API
# Generic submit+poll transcript endpoint; leave TRANSCRIBE_API_KEY empty to
# fall back to the item description instead of real transcription.
TRANSCRIBE_API_KEY = os.getenv("TRANSCRIBE_API_KEY", "")
TRANSCRIBE_BASE_URL = os.getenv("TRANSCRIBE_BASE_URL", "https://api.example-asr.com/v1")

# ------------------------------------------------- fetching
# External downloader CLI. "{url}" is substituted with the feed URL.
# Any tool that prints or writes JSON metadata works; if it fails or is not
# configured, crawler.py falls back to a hand-maintained video_list_manual.json.
FETCHER_CMD = os.getenv("FETCHER_CMD", "")          # e.g. `my-downloader -u {url} --json`
FETCHER_TIMEOUT = 300

# ------------------------------------------------- knowledge base output
KB_ROOT = Path(os.getenv("KB_ROOT", str(Path.home() / "kb_vault")))
