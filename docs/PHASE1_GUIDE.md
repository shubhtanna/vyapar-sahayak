# Phase 1 guide — "नए ग्राहक" (find new buyers)

*Status on 1 Dec 2026: built and tested offline; not yet tried with a real owner or a real Telegram bot token.*

## 1. In one line

A Hindi Telegram bot that learns a small seller's business in 2 minutes, then every morning shows **5 nearby businesses likely to buy from them**, writes the message to send, and tracks whether it turned into an order.

## 2. Keys and accounts you need

All keys go in `D:\VyaparSahayak\.env` — see [SETUP_KEYS.md](SETUP_KEYS.md).

| Key (in `.env`) | Needed? | What it switches on | Where to get it | Cost |
| --- | --- | --- | --- | --- |
| `TELEGRAM_BOT_TOKEN_PHASE1` | **Yes** | The Phase 1 bot (नए ग्राहक) | Telegram → @BotFather → `/newbot` | Free |
| `OPENAI_API_KEY` | Optional | AI business profile, AI-written pitches and posts, **signboard photo reading**, answers to questions, voice questions | platform.openai.com | Pay per use (`OPENAI_MODEL=gpt-5-mini` by default) |
| `GOOGLE_PLACES_API_KEY` | Optional | Many more shops, with phone numbers | Google Cloud console → Places API (New) | Paid per search (check Google's current price list) |
| none | — | OpenStreetMap shop search, shared directory, templates, tracker | — | Free |

**Without any optional key** the bot still works: Hindi templates replace AI text, shops are added by typing instead of photo, and leads come from OpenStreetMap + the shared directory.

## 3. Features, one by one

| # | Feature | What the owner does | What the bot does | Key needed | Tested? |
| --- | --- | --- | --- | --- | --- |
| 1 | **Consent + onboarding** | Taps `/start`, answers 6 questions, mostly by buttons | Saves the business, builds a profile ("आपका व्यापार…" + 3 actions for this week) | None (AI makes the profile richer) | ✅ Full flow tested with a fake Telegram server |
| 2 | **Location** | Taps 📍 or types the town | Finds the place on the map (8 Purvanchal district towns built in; others looked up online) | None | ✅ Built-in towns · ⚠️ online lookup tested once |
| 3 | **Daily new buyers** (🔍 नए ग्राहक) | Taps the button, or waits for 9 am | Shows up to 5 shops/dhabas/hotels per day, ranked by how likely they buy, distance, and whether a phone is listed. Never repeats one | None | ✅ Ranking, duplicates, distance, daily cap |
| 4 | **Ready message** (✍️ मैसेज बनाओ) | Taps it on a buyer card | Writes a polite Hindi pitch with an opt-out line; the "📲 WhatsApp पर खुद भेजें" button opens the owner's WhatsApp with the text filled | None (AI writes a better one) | ✅ Template and WhatsApp link · ❌ AI version not run (no key) |
| 5 | **Follow-up tracker** | Taps 📞 बात हुई / 👍 रुचि है / 🎉 ऑर्डर मिला / 👎 / 🚫 | Saves the status; 🎉 asks the order amount; 🚫 hides that number forever | None | ✅ |
| 6 | **Evening reminder** (7 pm) | — | Re-shows buyers marked "बात हुई" or "रुचि है" with no update for 2 days | None | ⚠️ Scheduled, logic tested, not seen firing live |
| 7 | **Weekly result** (Sunday 6 pm) and 📈 मेरी प्रगति | Taps the button | Shown → talked → interested → orders and ₹, last 7 days and all time | None | ✅ |
| 8 | **Add a shop** (📸 दुकान जोड़ें) | Sends a signboard/visiting-card photo, or types "name, number, place" | Reads name, number, shop type; owner confirms; shop joins the owner's leads **and the shared district directory** that other sellers also see | AI key for photos | ✅ Typed entry and sharing · ❌ Photo reading not run (no key) |
| 9 | **Posts and listings** (✍️ पोस्ट / लिस्टिंग) | Picks group post / Google / IndiaMART / festival | Writes the text; owner copies and posts personally | None (AI better) | ✅ Templates · ❌ AI version not run |
| 10 | **Go online** (🌐 ऑनलाइन दिखें) | Taps | Links to Google Business Profile, IndiaMART, GeM, Udyam + 3 ideas | None | ✅ |
| 11 | **Ask anything** | Types a question in Hindi/Hinglish | Short, practical Hindi advice; sends tax/legal/loan questions to JECP | AI key | ❌ Not run (fallback message tested) |
| 12 | **Profile and delete** (⚙️, `/delete`) | Views profile, redoes onboarding, or deletes | Erases the owner's data; shops they scanned stay as public listings without their name | None | ✅ |

## 4. What was tested

- **20 automated tests pass** (`.venv\Scripts\python -m pytest`):
  - phone clean-up (+91, landlines vs mobiles), map query building, reading map results, ranking, duplicates, distance limit
  - database: saving, daily cap of 5, do-not-contact, order value, delete
  - typed shop entry, photo-result handling, shared directory reaching a second owner
  - AI fallbacks (templates) for profile, pitch and all 4 post types
  - **the whole Telegram conversation**: /start → 6 answers → profile → buyer cards → pitch with WhatsApp link → order ₹2,500 → 📈 shows ₹2,500 → add shop → delete
- **Live map test (real internet):** OpenStreetMap found 5 businesses within 10 km of Deoria, 1 with a phone. The public map server failed with 502 errors on several tries, so 3 backup servers were added.

## 5. Not yet confirmed (be honest about these in the deck)

| Item | Why not confirmed | How to confirm |
| --- | --- | --- |
| Bot on a real phone | No bot token yet | Get a token, run `run_bot.py`, do the journey below |
| AI text quality in Hindi | No API key in this setup | Add key, run `simulate.py`, read 10 pitches with a Hindi speaker |
| Signboard photo reading accuracy | Needs AI key + real photos | Photograph 20 Deoria signboards; count correct name and number |
| Google Places coverage in Purvanchal | Needs paid key | Run one search per district town; compare counts with OpenStreetMap |
| 9 am / 7 pm / Sunday jobs | Bot must run for a day | Leave it running on a laptop or a small server |
| Owners will actually send the messages and get orders | Needs the field test | The 60-day test in PRODUCT_PLAN.md |
| Many owners at once | Tested with 1–2 owners | Fine for a pilot of tens; move SQLite to Postgres beyond a few hundred |

## 6. User journeys

### A. The owner, day 1 (about 5 minutes)

1. A JECP worker or Vyapar Sakhi helps the owner open the bot link and tap **Start**.
2. Reads the Hindi consent note → **✅ हाँ, शुरू करें**.
3. Types the business name → taps **मसाला बनाना / पैकिंग** → types "हल्दी, मिर्च" → taps **📍 लोकेशन** → keeps the ticked buyers (किराना, थोक, ढाबा…) → **10 किमी** → **हाँ, दुगना तक**.
4. Sees "📒 आपका व्यापार…" with 3 things to do this week.
5. Gets the first 5 buyer cards straight away.

### B. The owner, every day (2–10 minutes)

1. **9 am:** "☀️ सुप्रभात! आज के नए ग्राहक" → 5 cards.
2. Taps **✍️ मैसेज बनाओ** → **📲 WhatsApp पर खुद भेजें** → reads and sends from own WhatsApp. If no mobile is listed, visits the shop or calls.
3. After talking, taps **📞 बात हुई** or **👍 रुचि है**; on an order, **🎉 ऑर्डर मिला** → types "2500".
4. When passing a shop in the market: **📸 दुकान जोड़ें** → photo of its board → **✅ सही है, जोड़ें**.
5. **7 pm:** "🌙 इनसे दोबारा बात करने का समय है" for buyers left hanging.

### C. The owner, every week

- **Sunday 6 pm:** weekly result (buyers shown, talked, orders, ₹).
- Uses **✍️ पोस्ट / लिस्टिंग** once to set up a Google Business Profile and a group post.

### D. The Vyapar Sakhi / JECP field worker

1. Helps 5–10 owners onboard in a market day.
2. Walks the market photographing signboards with **📸 दुकान जोड़ें** — every shop added helps all sellers nearby.
3. Checks each owner's **📈 मेरी प्रगति** weekly; the events table records everything the 60-day test needs.

## 7. Files

| File | What it holds |
| --- | --- |
| `vyapar/bot.py` | Telegram screens, buttons and daily jobs |
| `vyapar/services.py` | Business logic (onboarding, daily leads, saving shops, results) |
| `vyapar/leads.py` | Map search (OpenStreetMap + Google), ranking |
| `vyapar/ai.py` | AI prompts and Hindi template fallbacks |
| `vyapar/catalog.py` | 13 business types → 14 buyer types |
| `vyapar/db.py` | SQLite tables |
| `simulate.py` | Run the flow without Telegram |
| `tests/` | Automated tests |
