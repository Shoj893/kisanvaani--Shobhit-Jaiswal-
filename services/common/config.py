"""Shared configuration and fixed assignment clock for KisanVaani."""
from __future__ import annotations

import os
from datetime import datetime, timezone, timedelta
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
# Fixed assignment clock: 1 December 2026, 21:30 IST
FIXED_NOW_ISO = os.getenv("KISANVAANI_NOW", "2026-12-01T21:30:00+05:30")
FIXED_NOW = datetime.fromisoformat(FIXED_NOW_ISO)
TODAY_STR = FIXED_NOW.strftime("%Y-%m-%d")
TOMORROW_STR = (FIXED_NOW + timedelta(days=1)).strftime("%Y-%m-%d")

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_PACK_DIR = Path(os.getenv("DATA_PACK_DIR", str(ROOT_DIR / "data-pack")))
DB_PATH = Path(os.getenv("KISANVAANI_DB_PATH", str(ROOT_DIR / "kisanvaani.db")))
VECTOR_DIR = Path(os.getenv("KISANVAANI_VECTOR_DIR", str(ROOT_DIR / "vector_index")))

# Optional external LLM / Speech API settings (system works deterministically offline too)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")
