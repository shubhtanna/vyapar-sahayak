# Where to add your keys

All keys go in **one file**: `D:\VyaparSahayak\.env` (already created for you, empty). It is git-ignored, so it never goes to GitHub. Open it in Notepad or VS Code:

```powershell
notepad D:\VyaparSahayak\.env
```

Paste each value right after the `=`, with no spaces or quotes, then save.

| Line in `.env` | What to paste | Where to get it | Used by |
| --- | --- | --- | --- |
| `TELEGRAM_BOT_TOKEN_PHASE1=` | Token of bot #1, e.g. `7712345678:AAH...` | Telegram → **@BotFather** → `/newbot` → name it e.g. "Vyapar Sahayak – Naye Grahak" | Phase 1 bot: 🔍 नए ग्राहक, 📸 दुकान जोड़ें, posts, progress |
| `TELEGRAM_BOT_TOKEN_PHASE2=` | Token of bot #2 | **@BotFather** → `/newbot` again → e.g. "Vyapar Sahayak – Hisaab" | Phase 2 bot: 📒 हिसाब लिखें, 📦 स्टॉक / उधार, 💼 मेरा खाता (Phases 2, 2.1, 3) |
| `OPENAI_API_KEY=` | `sk-...` | platform.openai.com → API keys (add billing credit first) | **Everything AI in both bots**: business profile, pitches, posts, advice, signboard and register photos, messy hisaab sentences, **Hindi voice notes** |
| `PHASE1_BOT_USERNAME=` | Bot #1 username without `@` (optional) | Shown by BotFather when you create it | Each bot tells owners where the other one is |
| `PHASE2_BOT_USERNAME=` | Bot #2 username without `@` (optional) | Same | Same |
| `ADMIN_IDS=` | Your Telegram user ID (optional) | Message **@userinfobot** | `/admin`, `/approve`, exports (Phase 3) |
| `PAYMENT_UPI_ID=` | JECP's UPI ID (optional) | — | Plus plan payments (Phase 3) |
| `GOOGLE_PLACES_API_KEY=` | (optional, paid) | Google Cloud console → Places API (New) | More shops with phone numbers in Phase 1 |

Already set for you (change only if you want): `LLM_PROVIDER=openai`, `OPENAI_MODEL=gpt-5-mini`, `OPENAI_REASONING_EFFORT=low`, `STT_PROVIDER=openai`, `OPENAI_STT_MODEL=gpt-4o-mini-transcribe`.

## Run

```powershell
cd D:\VyaparSahayak
.venv\Scripts\python run_bot.py
```

The log should show two lines like `Bot @your_phase1_bot running (phase 1)` and `Bot @your_phase2_bot running (phase 2)`, plus `AI: True (openai, gpt-5-mini) · Voice: True`. Stop with **Ctrl+C**.

Run only one bot: `.venv\Scripts\python run_bot.py --phase 1` (or `--phase 2`).

## How the two bots work together

- Both bots use the **same database** (`data\vyapar.db`). An owner registers once, in either bot; the other bot recognises them on `/start`.
- **Phase 1 bot** menu: 🔍 नए ग्राहक · 📋 मेरे ग्राहक · 📸 दुकान जोड़ें · ✍️ पोस्ट / लिस्टिंग · 📈 मेरी प्रगति · 🌐 ऑनलाइन दिखें · ⚙️ प्रोफ़ाइल. Photos = shop signboards. Voice = question → advice. Sends 9 am buyers, 7 pm follow-ups, Sunday results.
- **Phase 2 bot** menu: 📒 हिसाब लिखें · 📦 स्टॉक / उधार · 💼 मेरा खाता · ⚙️ प्रोफ़ाइल. Photos = register/bill pages. Voice = hisaab entry. Sends 9 am restock + money due, 8 pm "आज का हिसाब", Sunday weekly card. New owners who start here are asked for their current stock right after registering.
- `/admin` and `/join` work in both bots.

## Check the OpenAI setup before the demo

1. In the Phase 2 bot, type `रमेश को दो हज़ार उधार तीस दिन` (number words need the AI; the rule reader alone can't read them). You should see "💸 रमेश को ₹2,000 उधार…".
2. Send a voice note: "आज बीस पैकेट हल्दी बेचा". You should see "🎙️ सुना: …".
3. In the Phase 1 bot, send a photo of any shop signboard.

If any step falls back to "सुविधा अभी चालू नहीं है" or a template, check the key, billing credit, and the model name in `.env` (the log prints the exact error).

## Not confirmed yet (be honest in the deck)

- The OpenAI request format is tested against a fake server, not the live API. `gpt-5-mini` and `gpt-4o-mini-transcribe` are the model names we expect; if OpenAI rejects one, change `OPENAI_MODEL` / `OPENAI_STT_MODEL` in `.env` — no code change needed.
- If your chosen model doesn't accept `reasoning_effort`, set `OPENAI_REASONING_EFFORT=` (empty).
