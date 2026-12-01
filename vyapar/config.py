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
    # Two bots: Phase 1 (नए ग्राहक) and Phase 2 (हिसाब + 💼 खाता). TELEGRAM_BOT_TOKEN alone = one bot with everything.
    telegram_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_token_phase1: str = os.getenv("TELEGRAM_BOT_TOKEN_PHASE1", "")
    telegram_token_phase2: str = os.getenv("TELEGRAM_BOT_TOKEN_PHASE2", "")
    # AI: OpenAI by default. LLM_PROVIDER=anthropic switches to Claude (needs ANTHROPIC_API_KEY).
    llm_provider: str = os.getenv("LLM_PROVIDER", "openai").lower()
    openai_key: str = os.getenv("OPENAI_API_KEY", "")
    anthropic_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL") or (
        os.getenv("OPENAI_MODEL", "gpt-5-mini") if os.getenv("LLM_PROVIDER", "openai").lower() == "openai"
        else "claude-haiku-5-5")
    # For OpenAI reasoning models: minimal | low | medium | high. Empty = don't send (for non-reasoning models).
    openai_reasoning_effort: str = os.getenv("OPENAI_REASONING_EFFORT", "low")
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
        return bool(self.openai_key if self.llm_provider == "openai" else self.anthropic_key)


settings = Settings()
