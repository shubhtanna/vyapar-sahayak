import os
import pathlib
import sys

# Tests must never use the real keys in .env (no live AI calls, no real bots, no real database).
# python-dotenv does not override variables that already exist, so blank them before vyapar is imported.
for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_PLACES_API_KEY", "SARVAM_API_KEY",
          "TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN_PHASE1", "TELEGRAM_BOT_TOKEN_PHASE2",
          "ADMIN_IDS", "PAYMENT_UPI_ID", "PHASE1_BOT_USERNAME", "PHASE2_BOT_USERNAME"):
    os.environ[k] = ""
os.environ["STT_PROVIDER"] = "none"
os.environ["DB_PATH"] = ":memory:"

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
