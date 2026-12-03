# Phase 2 guide — "रोज़ का हिसाब" (stock, restock and udhaar by voice, photo or text)

*Status on 1 Dec 2026: built and tested offline on branch `feature/phase2-hisaab`; voice and photo reading not yet run against live services.*

## 1. In one line

The owner tells the bot the day's business the way they'd write it in their bahi-khata — by **voice note, photo of the register/bill, or text** — confirms the read-back with one tap, and every morning gets told **what to restock** and **whom to ask for money**.

## 2. Why this is different from Khatabook / OkCredit (say this to judges)

| Ledger apps | Vyapar Sahayak Phase 2 |
| --- | --- |
| Owner opens an app and types each entry into forms | Owner talks or sends a photo **inside a chat they already use**; one line can hold 3 entries |
| Records what happened | **Tells them what to do next**: "हल्दी ~3 दिन में ख़त्म — 48 पैकेट बनाइए", "रमेश से ₹2,000 लेने हैं, 5 दिन ऊपर" |
| Udhaar reminders come from the app's brand | Reminder is written in the **owner's name** and sent **from the owner's own WhatsApp** |
| Starts with bookkeeping (a gap owners don't feel) | Starts after Phase 1 already brought them buyers — the data now has a reason to exist |

## 3. Keys and accounts

All keys go in `D:\VyaparSahayak\.env` — see [SETUP_KEYS.md](SETUP_KEYS.md).

| Key (in `.env`) | Needed for Phase 2? | What it switches on | Status |
| --- | --- | --- | --- |
| `TELEGRAM_BOT_TOKEN_PHASE2` | **Yes** | The Phase 2 bot (हिसाब + 💼 खाता) — a separate bot from Phase 1, same data | ✅ two-bot setup tested |
| none | — | **Text entries** (Hindi, Hinglish, Hindi digits), stock, udhaar, restock maths, reminders, morning/evening messages | ✅ Works with no other key |
| `OPENAI_API_KEY` | Optional | **Photo reading** (register page, bill, stock list), smarter reading of messy sentences and number words ("दो हज़ार") | ⚠️ Request format tested against a fake server, not live |
| same `OPENAI_API_KEY` | Optional | **Voice notes** → text (OpenAI transcription; `STT_PROVIDER=openai`) | ⚠️ Not run live; Sarvam still selectable with `STT_PROVIDER=sarvam` |
| `HISAAB_HOUR` | Optional | Time of the evening "आज का हिसाब बताइए" nudge (default 20 = 8 pm IST) | ✅ |

## 4. Features, one by one

| # | Feature | What the owner does | What the bot does | Key needed | Tested? |
| --- | --- | --- | --- | --- | --- |
| 0 | **Sign-up (Hisaab bot only)** | Taps `/start`, answers 4 button questions: name, type of work, who runs it, village/town/city | Saves the business instantly (no AI profile, no map search), shows what the bot does, then asks for today's stock. Never asks about buyers, delivery radius or capacity. If the same owner later opens the Grahak bot, it asks only the 4 buyer questions (माल, जगह, ख़रीदार, दूरी) | None | ✅ tested (3 Dec 2026) |
| 1 | **Opening stock** (📦 स्टॉक / उधार → ➕ अभी का स्टॉक) | Says or types "हल्दी 40 पैकेट, मिर्च 25 पैकेट" | Reads every item, shows them, saves on ✅ | None | ✅ |
| 2 | **Daily entry** (📒 हिसाब लिखें) | Types / speaks "आज 30 पैकेट हल्दी बनाया, 20 पैकेट बेचा 1200 रुपये" | Splits into entries, reads back in Hindi, saves only on **✅ सब सही** | None (voice/photo need keys) | ✅ text · ⚠️ voice · ⚠️ photo |
| 3 | **Auto-catch** | Just types a hisaab line anywhere, without pressing a button | Recognises it as an entry; ordinary questions still go to advice | None | ✅ |
| 4 | **Udhaar given / paid / taken** | "रमेश को 2000 उधार 30 दिन", "रमेश ने 500 वापस दिए", "शर्मा जी से 5000 उधार लिया" | Due date, oldest-first settlement, separate list of what the owner owes | None | ✅ |
| 5 | **Credit sale** | "Gupta ji ko 10 packet haldi udhaar becha 600 rs" | Two entries: stock goes down **and** udhaar goes up | None | ✅ |
| 6 | **Restock alert** | — | Rate = units sold in last 14 days ÷ days of history; alert when days left ≤ making time (2 days) + 2; suggests enough for 14 days | None | ✅ (maths checked: 10 left at 5/day → 2 days, suggest 60) |
| 7 | **Who owes me** (💰 किससे पैसे लेने हैं) | Taps | Total in the market, age buckets (0–15 / 16–30 / 30+ days), one card per person | None | ✅ |
| 8 | **Reminder** (📲 याद दिलाएँ) | Taps on a person's card | Opens the owner's WhatsApp with a polite reminder in the owner's name + their UPI ID | None | ✅ link built · owner sends |
| 9 | **Money received** (✅ पूरे मिले / ✍️ कुछ मिले / ⏰ 7 दिन बाद) | Taps | Settles fully or partly, or moves the due date 7 days | None | ✅ |
| 10 | **Add phone / UPI** | Types the number or UPI ID | Saves for reminders | None | ✅ |
| 11 | **9 am report** | — | "☀️ सुबह का हिसाब": items running out + money due today/overdue + total udhaar, then Phase 1 buyers | None | ✅ report text · ⚠️ job not seen firing live |
| 12 | **8 pm nudge** | Replies with one voice note | "🌙 आज का बाकी हिसाब बताइए" (only for owners who have used Phase 2) | None | ⚠️ scheduled, not seen live |
| 13 | **Photo: what is it?** | Sends a photo with no context | Asks "दुकान का बोर्ड या मेरा रजिस्टर/बिल?" and routes it | AI key | ✅ routing · ⚠️ reading |
| 14 | **Safety checks** | — | Stock can't go below zero (warns); repayment with no open udhaar is not silently added; nothing saves without ✅ | None | ✅ |

## 5. What was tested

**34 automated tests pass** (`.venv\Scripts\python -m pytest`), 14 of them new for Phase 2:

- Hindi/Hinglish reading: udhaar given/paid/taken, "₹1,500" with a comma, Hindi digits (१०), stock made, sales, two entries in one sentence, credit sale, opening stock list, and non-entries ("kal ka rate kya hai") correctly ignored.
- Ledger maths: stock in/out, below-zero guard, oldest-first settlement (₹2,000 + ₹500 owed, ₹2,200 paid → ₹300 left), age buckets, overdue in the morning report, snooze, what the owner owes.
- Restock alert from a 10-day sales history.
- **The full Telegram flow**: 📦 → ➕ opening stock → ✅ → free-typed "रमेश को 2000 उधार… और 20 पैकेट हल्दी बेचा" → ✅ → add Ramesh's phone → 💰 list shows a WhatsApp reminder button → part payment ₹500 → full payment → a normal question is not mistaken for hisaab.
- Demo run: `simulate_hisaab.py` (output shown in section 8).

## 6. Not yet confirmed

| Item | Risk | How to confirm before the pilot |
| --- | --- | --- |
| Voice notes in real Purvanchal Hindi/Bhojpuri accents | Wrong numbers or names | Record 20 real notes; compare Sarvam vs OpenAI; count exact-amount matches |
| Photo of handwritten bahi-khata | Misread amounts | 20 real register photos; count rows read correctly; the ✅ step catches errors either way |
| Rule reader on unusual phrasing ("do hazaar", "aadha kilo") | Number words aren't understood without AI | With AI on, these go to the model; without AI, owner is asked to rephrase |
| Restock suggestion fits each business | Making time differs per item (default 2 days) | Let owners set making time per item (next step) |
| Owners keep entering daily | The whole of Phase 2 depends on it | Build/kill line: ≥40% of users enter on 4+ days a week |
| Two family members on one shop | Entries split across two Telegram accounts | Shared-shop support (next step) |

## 7. User journeys

### A. First time in Phase 2 (3 minutes, with the Sakhi)

1. Taps **📦 स्टॉक / उधार** → **➕ अभी का स्टॉक बताएँ**.
2. Sends a voice note: "हल्दी चालीस पैकेट, मिर्च पच्चीस पैकेट, धनिया दस किलो" (or a photo of the stock list).
3. Sees the list read back → **✅ सब सही, सेव करें**.
4. Optional: **💳 मेरी UPI ID जोड़ें**.

### B. Every evening (1 minute)

1. **8 pm:** "🌙 आज का बाकी हिसाब बताइए — एक voice note काफ़ी है".
2. Owner holds the mic: "आज बीस पैकेट हल्दी बनाया, पैंतीस पैकेट बेचा, गुप्ता जी को दस पैकेट उधार दिया छह सौ रुपये, रमेश ने पाँच सौ लौटाए".
3. Bot: "🎙️ सुना: …" → "मैंने यह समझा 👇 1… 2… 3… 4…" → **✅**.
4. If something's wrong: **❌** and say it again.

### C. Every morning (30 seconds)

1. **9 am:** "☀️ सुबह का हिसाब" → "हल्दी ~3 दिन में ख़त्म — 48 पैकेट बनाइए" · "रमेश: ₹2,000 (5 दिन ऊपर)".
2. Then Phase 1's "आज के नए ग्राहक".

### D. Collecting money (when needed)

1. **📦 स्टॉक / उधार** → **💰 किससे पैसे लेने हैं** → total and age buckets.
2. On Ramesh's card: **📲 याद दिलाएँ** → WhatsApp opens with the polite message → owner sends.
3. When paid: **✅ पूरे मिले** or **✍️ कुछ मिले** → "500".

## 8. Demo output (`simulate_hisaab.py`, rules only, no keys)

```
🎙️ मालिक: Gupta ji ko 10 packet haldi udhaar becha 600 rs
   🛒 −10 पैकेट हल्दी बिका — Gupta ji को · ₹600
   💸 Gupta ji को ₹600 उधार · 30 दिन में वापस (31/12)

☀️ अगली सुबह 9 बजे का मैसेज:
📦 माल ख़त्म होने वाला है
• हल्दी: 15 पैकेट बचा, रोज़ ~4.5 बिकता है → ~3.3 दिन। 48 पैकेट बनाइए/मँगाइए
💰 आज पैसे माँगने हैं
• रमेश: ₹2,000 (5 दिन ऊपर)
कुल बाज़ार में उधार: ₹2,600
```

## 9. Files added in Phase 2

| File | What it holds |
| --- | --- |
| `vyapar/entries.py` | Rule reader for Hindi/Hinglish hisaab lines (no AI needed) |
| `vyapar/ledger.py` | Stock, parties, udhaar tables; saving; settlement; restock maths; morning report; reminder text |
| `vyapar/bot_hisaab.py` | Telegram screens: 📒 हिसाब लिखें, 📦 स्टॉक / उधार, confirm step, person cards, voice, photo, 8 pm job |
| `vyapar/stt.py` | Voice → text (Sarvam or OpenAI) |
| `vyapar/ai.py` (added) | AI reading of messy sentences and register/bill photos |
| `simulate_hisaab.py` | Demo without Telegram |
| `tests/test_phase2.py` | 14 Phase 2 tests |

## 10. Next steps (Phase 2.1)

- Per-item making time and a "supplier" per item, so the restock alert can open a WhatsApp order to the supplier.
- When a Phase 1 buyer is marked **🎉 ऑर्डर मिला**, add them as a customer automatically.
- Shared shop: two family members writing to the same books.
- Weekly "profit card": sales − purchases, once purchase prices are recorded (Phase 3 bridge to lenders).
