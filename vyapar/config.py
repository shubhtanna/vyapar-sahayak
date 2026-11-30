"""Settings, read from environment variables (or a .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # dotenv is optional
    pass

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class Settings:
    telegram_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    anthropic_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    # Default is Claude Opus 5.5; set LLM_MODEL=claude-haiku-5-5 for the cheapest option.
    llm_model: str = os.getenv("LLM_MODEL", "claude-opus-5-5")
    google_places_key: str = os.getenv("GOOGLE_PLACES_API_KEY", "")
    db_path: str = os.getenv("DB_PATH", str(Path(__file__).resolve().parent.parent / "data" / "vyapar.db"))
    # Outreach guard-rails (responsible by design)
    leads_per_day: int = int(os.getenv("LEADS_PER_DAY", "5"))
    morning_hour: int = int(os.getenv("MORNING_HOUR", "9"))
    evening_hour: int = int(os.getenv("EVENING_HOUR", "19"))
    hisaab_hour: int = int(os.getenv("HISAAB_HOUR", "20"))  # Phase 2: "tell us today's hisaab" nudge
    # Contact for public APIs that ask automated clients to identify themselves
    http_user_agent: str = os.getenv("HTTP_USER_AGENT", "VyaparSahayakBot/0.1 (pilot)")

    @property
    def ai_enabled(self) -> bool:
        return bool(self.anthropic_key)


settings = Settings()
