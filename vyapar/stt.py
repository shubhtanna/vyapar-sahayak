"""Speech-to-text for Hindi voice notes (Telegram sends OGG/Opus audio).

Pluggable — set STT_PROVIDER in .env:
  sarvam  : Sarvam AI speech-to-text (Indian languages). Needs SARVAM_API_KEY.
  openai  : OpenAI transcription API. Needs OPENAI_API_KEY.
  none    : voice disabled.
Default: openai when OPENAI_API_KEY is set, otherwise none.
Both API shapes follow each provider's public docs as we understood them on 1 Dec 2026;
NOT yet run against the live services — test with real voice notes before the pilot.
"""
from __future__ import annotations

import logging
import os

import httpx

from . import config  # noqa: F401  (loads .env before the settings below are read)

log = logging.getLogger(__name__)

# Default: use OpenAI for voice whenever OPENAI_API_KEY is set (same key as the LLM).
PROVIDER = (os.getenv("STT_PROVIDER") or ("openai" if os.getenv("OPENAI_API_KEY") else "none")).lower()
SARVAM_URL = os.getenv("SARVAM_STT_URL", "https://api.sarvam.ai/speech-to-text")
SARVAM_MODEL = os.getenv("SARVAM_STT_MODEL", "saarika:v2.5")
OPENAI_URL = "https://api.openai.com/v1/audio/transcriptions"
OPENAI_MODEL = os.getenv("OPENAI_STT_MODEL", "gpt-4o-mini-transcribe")


def enabled() -> bool:
    return (PROVIDER == "sarvam" and bool(os.getenv("SARVAM_API_KEY"))) or \
           (PROVIDER == "openai" and bool(os.getenv("OPENAI_API_KEY")))


async def transcribe(audio: bytes, filename: str = "voice.ogg", mime: str = "audio/ogg") -> str | None:
    if not enabled():
        return None
    try:
        async with httpx.AsyncClient(timeout=60) as c:
            if PROVIDER == "sarvam":
                r = await c.post(SARVAM_URL, headers={"api-subscription-key": os.environ["SARVAM_API_KEY"]},
                                 files={"file": (filename, audio, mime)},
                                 data={"model": SARVAM_MODEL, "language_code": "hi-IN"})
                r.raise_for_status()
                return (r.json().get("transcript") or "").strip() or None
            r = await c.post(OPENAI_URL, headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
                             files={"file": (filename, audio, mime)},
                             data={"model": OPENAI_MODEL, "language": "hi"})
            r.raise_for_status()
            return (r.json().get("text") or "").strip() or None
    except Exception as e:
        log.warning("transcription failed (%s): %s", PROVIDER, e)
        return None
