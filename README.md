# Vyapar Sahayak — Telegram bot

**Phase 1 — नए ग्राहक (new buyers)** · **Phase 2 — रोज़ का हिसाब (stock, restock, udhaar by voice/photo/text)** · **Phase 2.1 — suppliers, family sharing, weekly profit** · **Phase 3 — पैसे का रास्ता (business passport, loan consent, Plus plan, JECP admin)**

Guides (features, keys, what's tested, user journeys): [Phase 1](docs/PHASE1_GUIDE.md) · [Phase 2](docs/PHASE2_GUIDE.md) · [Phase 2.1 + 3](docs/PHASE3_GUIDE.md) · [Product plan](docs/PRODUCT_PLAN.md) · **[Adoption & testing (survey-based)](docs/ADOPTION_AND_TESTING.md)**

Unit economics at 1,000 / 10,000 businesses: `.venv\Scripts\python tools\unit_economics.py`

120 automated tests: `.venv\Scripts\python -m pytest`

A Hindi Telegram helper for small B2B sellers in Purvanchal (masala, namkeen, bakery, gur, dairy, handicraft…).
It understands the business in a 2-minute button onboarding, then **every morning shows 5 nearby businesses
likely to buy**, writes a polite Hindi WhatsApp pitch the owner sends **from their own phone**, and tracks what
happened (called → interested → order ₹).

Product plan and phases: [docs/PRODUCT_PLAN.md](docs/PRODUCT_PLAN.md)

## What it does (Phase 1)

| Menu button | What happens |
| --- | --- |
| `/start` | Consent notice in Hindi → name → business type → products → location (📍 or town) → who buys → delivery radius → spare capacity → AI business profile + first leads |
| 🔍 नए ग्राहक | Up to 5 new leads a day from the shared local directory, OpenStreetMap and (optional) Google Places, ranked by fit, distance and reachability |
| ✍️ मैसेज बनाओ (on a lead) | Hindi pitch for that buyer type + "📲 WhatsApp पर खुद भेजें" click-to-chat link (nothing is auto-sent) |
| 📞 / 👍 / 🎉 / 👎 / 🚫 | Follow-up tracker; 🎉 asks the order value; 🚫 is permanent do-not-contact |
| 📸 दुकान जोड़ें | Photo of any shop signboard or visiting card → AI reads name, number, type → joins the **shared local buyer directory** and the owner's leads. Or type `name, number, place` |
| ✍️ पोस्ट / लिस्टिंग | Drafts for WhatsApp/Facebook groups, Google Business Profile, IndiaMART, festival offers — the owner posts |
| 📈 मेरी प्रगति | Leads shown → talked → interested → orders (₹), last 7 days and all time |
| 🌐 ऑनलाइन दिखें | Free listing links: Google Business Profile, IndiaMART, GeM, Udyam |
| ⚙️ प्रोफ़ाइल | View, redo onboarding, delete all data (`/delete`) |
| Any question | AI growth advice in Hindi |
| Daily jobs | 09:00 morning leads · 19:00 follow-up reminders (no reply in 2 days) · Sunday 18:00 weekly result |

## Phase 2 in short

| Menu button | What happens |
| --- | --- |
| 📒 हिसाब लिखें | Say, type or photograph today's hisaab ("रमेश को 2000 उधार 30 दिन", "20 पैकेट हल्दी बेचा 1200 रुपये"); the bot reads it back; ✅ saves |
| 📦 स्टॉक / उधार | My stock (with "runs out in ~N days"), who owes me (age buckets, WhatsApp reminder in the owner's name, paid/part/snooze), what I owe, opening stock, UPI ID |
| Daily jobs | 09:00 morning report (restock + money due) before new buyers · 20:00 "आज का हिसाब बताइए" |

Try it without Telegram: `.venv\Scripts\python simulate_hisaab.py`

## Setup (Windows, 10 minutes)

**Two bots, one OpenAI key.** Step-by-step with screenshots-in-words: [docs/SETUP_KEYS.md](docs/SETUP_KEYS.md)

1. On Telegram, open **@BotFather** → `/newbot` **twice** → copy both tokens (one for Phase 1, one for Phase 2).
2. In this folder (skip `copy` if `.env` already exists):
   ```powershell
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   copy .env.example .env
   ```
3. Open `D:\VyaparSahayak\.env` and fill in:
   - `TELEGRAM_BOT_TOKEN_PHASE1=` Phase 1 bot token (नए ग्राहक)
   - `TELEGRAM_BOT_TOKEN_PHASE2=` Phase 2 bot token (हिसाब + 💼 खाता)
   - `OPENAI_API_KEY=` used for all AI text, photo reading **and** voice notes
4. Run both bots with one command (`--phase 1` or `--phase 2` runs just one):
   ```powershell
   .venv\Scripts\python run_bot.py
   ```
5. Open each bot in Telegram and send `/start`. Registering once in either bot is enough — both share the same data.

Try it without Telegram: `.venv\Scripts\python simulate.py --btype namkeen --town Gorakhpur`
Run tests: `.venv\Scripts\python -m pytest`

## How it's built

```
vyapar/
  catalog.py   13 business types → 14 buyer types (Hindi labels, map tags, search phrase, pitch angle)
  leads.py     OpenStreetMap (3 mirrors) + Google Places + shared directory → dedupe → score
  ai.py        OpenAI (default) or Claude: business profile, pitch, posts, signboard/register photos, hisaab reading,
               advice — every one has a Hindi template / rule-based fallback
  services.py  onboarding, daily leads with cap, shop saving, funnel
  db.py        SQLite: businesses, leads, shared directory, do-not-contact, events (metrics for the 60-day test)
  bot.py       Telegram handlers and daily jobs
```

## Responsible by design

- Only **business** listings (public map data, official APIs, signboards displayed for trade). No scraping of Google Maps pages, no private individuals.
- The bot **never messages buyers**. The owner sends every message personally; max 5 new leads a day.
- Every pitch ends with an opt-out line; 🚫 numbers are never shown again.
- No auto-posting to Facebook/WhatsApp groups — drafts only.
- Hindi consent at start; `/delete` erases the owner's data (DPDP readiness). Phone numbers are never sent to the AI.

## Known limits (honest)

- **OpenStreetMap is thin in Purvanchal.** Live test on 1 Dec 2026: 5 businesses within 10 km of Deoria, 1 with a phone; the public server often returns 502. That is why the shared signboard directory exists, and why Google Places is supported.
- Voice notes are Phase 2.
- Owners' WhatsApp opt-in rates and reply rates are unknown until the field test.
