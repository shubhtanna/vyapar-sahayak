# Deploy to Render + keep it awake with UptimeRobot

Both bots run in one Render **web service** (free plan). The service also serves a tiny health page at `/`; UptimeRobot pings it so Render never puts the service to sleep.

## 1. Create the service (5 minutes)

1. Go to https://dashboard.render.com → **New +** → **Blueprint**.
2. Connect GitHub and pick the repo **shubhtanna/vyapar-sahayak**, branch **main**. Render reads `render.yaml` and proposes the service `vyapar-sahayak`.
3. It asks for the secret values (they are never stored in GitHub). Paste:

| Variable | Value |
| --- | --- |
| `TELEGRAM_BOT_TOKEN_PHASE1` | token of @NayeGrahakBot (from your local `.env`) |
| `TELEGRAM_BOT_TOKEN_PHASE2` | token of @HisaabSahayakBot |
| `OPENAI_API_KEY` | your `sk-…` key |
| `PHASE1_BOT_USERNAME` | `NayeGrahakBot` |
| `PHASE2_BOT_USERNAME` | `HisaabSahayakBot` |
| `ADMIN_IDS` | your Telegram user ID (optional) |

4. Click **Apply**. The first build takes about 3–5 minutes. When the log shows `Bot @NayeGrahakBot running` and `Bot @HisaabSahayakBot running`, it is live.

If you create the service by hand instead: Runtime **Python**, Build `pip install -r requirements-prod.txt`, Start `python run_bot.py`, Health check path `/`, and add the variables from `render.yaml`.

## 2. UptimeRobot

1. Copy the service URL from the top of the Render page: `https://vyapar-sahayak-xxxx.onrender.com`.
2. UptimeRobot → **Add New Monitor** → type **HTTP(s)**, URL = that link, interval **5 minutes**.
3. A healthy page says "Vyapar Sahayak is running" and lists both bots with their uptime.

## 3. Important rules

- **Run each bot in only one place.** Telegram allows one poller per token. Stop `run_bot.py` on any laptop before the Render service starts, or both will fight (error 409 "Conflict").
- **Free Render has no permanent disk.** The database lives in `/tmp` and is **reset on every redeploy or restart**. Fine for judging with fresh sign-ups; for a real pilot use a paid disk (set `DB_PATH` to the disk path) or a managed database.
- **Cost:** the free web service plus UptimeRobot's free plan cost nothing; OpenAI usage is billed to your key (a few rupees per test day).
- **Secrets:** change keys in the Render dashboard (Environment tab), never in GitHub. If a key was ever pasted in chat or a screenshot, rotate it.

## 4. For judges

Send the two bot links and the repo link:

- Phase 1 (new buyers, call list): https://t.me/NayeGrahakBot
- Phase 2 (hisaab, udhaar, account): https://t.me/HisaabSahayakBot
- Code: https://github.com/shubhtanna/vyapar-sahayak

Tell them to send `/start` to either bot, and that data may reset when the service restarts.

## 5. Live deployment (2 Dec 2026)

- Service: https://vyapar-sahayak.onrender.com (health page; UptimeRobot monitor target)
- Phase 1 bot: https://t.me/NayeGrahakBot
- Phase 2 bot: https://t.me/HisaabSahayakBot
