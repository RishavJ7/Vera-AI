"""Configuration loaded from environment variables (and optional .env)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
SUBMITTED_AT = os.getenv(
    "SUBMITTED_AT",
    datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
)

# Team metadata (exposed by GET /v1/metadata)
TEAM_NAME = os.getenv("TEAM_NAME", "Vera Team")
TEAM_MEMBERS = [
    m.strip()
    for m in os.getenv("TEAM_MEMBERS", "Owner").split(",")
    if m.strip()
]
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "team@example.com")
APPROACH_SUMMARY = os.getenv(
    "APPROACH_SUMMARY",
    "Deterministic fact-sheet extraction + trigger-specific strategies + LLM wording with strict validation and hand-written fallbacks",
)

# LLM configuration
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-4-hydrogen").strip()
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").strip()
LLM_ENABLED = os.getenv("LLM_ENABLED", "true").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "7.0"))

# Tick budgets and caps
TICK_BUDGET_SECONDS = float(os.getenv("TICK_BUDGET_SECONDS", "12.0"))
MAX_ACTIONS_PER_TICK = 20
MAX_PARALLEL_COMPOSERS = int(os.getenv("MAX_PARALLEL_COMPOSERS", "8"))

VALID_SCOPES = ("category", "merchant", "customer", "trigger")
