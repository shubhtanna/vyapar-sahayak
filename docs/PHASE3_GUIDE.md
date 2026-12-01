# Phase 2.1 + Phase 3 guide — "पैसे का रास्ता" (the money layer)

*Status on 1 Dec 2026: built and tested offline on branch `feature/phase2-hisaab`. No real lender, payment or Telegram account has been connected.*

## 1. In one line

Phase 2.1 finishes the daily habit (suppliers, family sharing, weekly profit). Phase 3 answers the case's hardest question — **who pays** — by turning the owner's own records into a **व्यापार पासपोर्ट** (business passport) they can, *with consent*, show a lender; adding a small paid **Plus** plan; and giving **JECP** the numbers and export it needs to run and judge the 60-day test.

## 2. Keys and settings

All keys go in `D:\VyaparSahayak\.env` — see [SETUP_KEYS.md](SETUP_KEYS.md).

| Setting (in `.env`) | Needed? | What it switches on | Status |
| --- | --- | --- | --- |
| `TELEGRAM_BOT_TOKEN_PHASE2` | **Yes** | 💼 मेरा खाता lives in the Phase 2 bot; `/admin` works in both bots | ✅ |
| `ADMIN_IDS` | For JECP staff | Comma-separated Telegram user IDs allowed to use `/admin`, `/approve`, exports | ✅ tested |
| `PAYMENT_UPI_ID` | For Plus | The JECP UPI ID owners pay to (e.g. `jecp@okicici`) | ✅ flow tested · ❌ no real money moved |
| none | — | Suppliers, family sharing, weekly card, business passport, loan readiness, consent | ✅ |

To find your Telegram user ID, message @userinfobot on Telegram.

## 3. Phase 2.1 features

| # | Feature | Owner does | Bot does | Tested? |
| --- | --- | --- | --- | --- |
| 1 | **Supplier + making time per item** (📦 → 🏭 सप्लायर / बनाने का समय) | Picks an item, types `शर्मा ट्रेडर्स 9415012345 3 दिन` (or `खुद 2 दिन`) | Saves supplier and lead time; restock alerts now use that item's real lead time | ✅ |
| 2 | **One-tap supplier order** | Taps **📲 शर्मा ट्रेडर्स को ऑर्डर भेजें** on a restock alert (after saving, and in the 9 am report) | Opens the owner's WhatsApp with "कृपया 60 पैकेट हल्दी भेज दीजिए…" | ✅ link built · owner sends |
| 3 | **Won buyer → customer** | Taps 🎉 ऑर्डर मिला on a Phase 1 buyer | Adds them to the books as a customer (name + phone) | ✅ |
| 4 | **Family / staff sharing** (💼 → 👨‍👩‍👧) | Owner shares `/join 4F9A1C`; son/wife types it in their own Telegram | Everything they write goes into the owner's books; they can't start a second business by mistake; `/leave` to stop | ✅ |
| 5 | **Weekly profit card** (💼 → 📊, and Sunday 6 pm) | — | Sales, purchases (as recorded), sales − purchases, udhaar given and collected, top 3 items, and a nudge if sales were entered without amounts | ✅ |

## 4. Phase 3 features

| # | Feature | Who | What happens | Tested? |
| --- | --- | --- | --- | --- |
| 6 | **व्यापार पासपोर्ट** (💼 → 📄) | Owner | Downloads an HTML report (opens in any phone browser, printable): days of records, active days, 30/90-day sales, udhaar given/recovered, overdue, what they owe, buyers won through the bot. Clearly marked "self-declared, not verified by a bank" | ✅ |
| 7 | **Loan readiness** (💼 → 🏦) | Owner | Checklist: 90 days of records · 45 active days · 30 sales · 60%+ udhaar recovery. No promise of a loan | ✅ |
| 8 | **Consent to share** | Owner only | **✅ हाँ, JECP मेरी रिपोर्ट दिखा सकता है** / **🚫 अनुमति वापस लें**. Family members can't give it. Timestamped; revocable | ✅ |
| 9 | **Plus plan** (💼 → ⭐) | Owner | Free forever: 5 buyers/day, full hisaab, reminders, passport. Plus ₹99/month: 10 buyers/day + priority Sakhi help. Pays by UPI, types the 12-digit UTR | ✅ |
| 10 | **Payment approval** | JECP admin | Gets "💳 भुगतान #1 … /approve 1"; `/approve` turns Plus on (extends, never shortens); `/reject` changes nothing; owner is told | ✅ |
| 11 | **Sakhi referral links** | Sakhi | Shares `t.me/<bot>?start=sakhi_ravi`; every business that starts from it is credited to that Sakhi (for paying Sakhis per active shop) | ✅ |
| 12 | **Women-run and village tags** | Owner (2 taps in onboarding) | "काम कौन चलाता है?" and "गाँव / कस्बा / शहर" — so JECP can track the case's women and rural targets | ✅ |
| 13 | **`/admin`** | JECP admin | Businesses, active in last 7 days, women-run, village, owners entering 4 of 7 days, orders from new buyers (₹), udhaar recovered, directory size, Plus users, pending payments, businesses per Sakhi | ✅ |
| 14 | **`/admin_export`** | JECP admin | CSV, one row per business, with every 60-day test metric (opens in Excel with Hindi) | ✅ |
| 15 | **`/admin_reports`** | JECP admin | Passports of **only** the owners who consented (logged) | ✅ |
| 16 | **Delete** | Owner | `/delete` also removes plan, family links and invites; consent records are kept but marked revoked, as proof of what was agreed | ✅ |

## 5. Who pays — and the honest numbers

Run `python tools/unit_economics.py` (every input is an assumption at the top of the file):

| Monthly, ₹ | 1,000 active | 10,000 active |
| --- | --- | --- |
| Plus (8% → 12% of actives × ₹99) | +7,920 | +1.19 L |
| Lender referral fees (1% → 2% of actives/month × ₹50,000 × 1.5%) | +7,500 | +1.50 L |
| **Earned revenue** | **+15,420** | **+2.69 L** |
| Variable cost (AI ₹5 + voice ₹8 + Sakhi support ₹30 → ₹15 per active) | −43,000 | −2.80 L |
| Sakhi onboarding (₹100 per shop active at day 30) | −10,000 | −70,000 |
| Fixed (team, infra) | −1.53 L | −4.15 L |
| **Net before CSR** | **−1.91 L** | **−4.96 L** |
| CSR / government onboarding grants (₹300 per new active) | +30,000 | +2.10 L |
| **Net after CSR** | −1.61 L | −2.86 L |

**What this says (put it on the slide as is):**
- Per business, earned revenue (₹15 → ₹27/month) roughly meets variable cost (₹43 → ₹28) only at around 10,000 businesses. The model is **not self-funding** at either scale; at pilot scale it is a JECP programme funded by CSR or government.
- To break even at 10,000 without CSR you would need about 8–9% of businesses taking a loan **every month** (unrealistic) or about half on Plus. So a **third payer** is required: the most promising is **distributors / FMCG companies** paying for the verified rural shop directory and for orders routed to them (not built; to test in the pilot).
- AI cost is not the problem (about ₹5 per business per month on OpenAI gpt-5-mini, assumed). **Human support (Sakhis) is the main cost** — and also the main reason adoption may work where free apps failed.

AI cost working (assumption): ~30 entries + ~10 pitches/posts a month ≈ 60k input + 12k output tokens, plus about as much again in reasoning tokens. At gpt-5-mini list prices seen on OpenAI's model page ($0.25 input / $2 output per million; recheck before quoting) that is ≈ $0.06 ≈ ₹5. Voice is extra (₹8 assumed in the calculator; OpenAI transcription price not verified).

## 6. What was tested

**43 automated tests pass** (`.venv\Scripts\python -m pytest`), 9 of them new here:

- Plan: 3 months → ₹297, approval adds 90 days, cap goes 5 → 10, can't approve twice, rejection changes nothing.
- Family: can't join your own shop, wrong code refused, join and leave.
- Supplier: lead time saved, restock alert carries supplier name and phone, order text "60 पैकेट हल्दी".
- Weekly card: ₹1,200 sales, ₹900 purchases, ₹300 gap, 1 sale without amount flagged, ₹2,000 given / ₹500 collected.
- Health: 80% recovery, readiness checks, passport HTML contains name, ₹ figures and the "self-declared" note; consent on/off controls what admins can export.
- Admin stats (women-run, village, per-Sakhi) and CSV export.
- **Full Telegram run**: owner invites son → son `/join`s → son enters opening stock into the owner's books → son can't `/start` a second business → supplier set → a sale triggers a restock alert with a WhatsApp order button → weekly card → passport document → son can't give consent, owner can → Plus payment with UTR → a stranger's `/approve` is ignored → admin approves → owner told → `/admin`, CSV and consented passport sent to admin only.
- Onboarding test now also checks the Sakhi referral link and the women/village answers.

## 7. Not yet confirmed

| Item | Why | How to confirm |
| --- | --- | --- |
| A real lender will accept the passport | No lender partner yet | JECP shows 10 consented passports to one NBFC/bank partner; ask what they'd need |
| Owners will pay ₹99 for Plus | No willingness-to-pay data | Offer Plus to pilot users in week 6; count UTRs |
| Distributor payer | Not built or validated | 3 conversations with district distributors using the directory count |
| UPI payments matched to UTRs | Manual check by JECP staff | Fine for a pilot; use a payment gateway beyond ~100 payments/month |
| The HTML passport on cheap phones | Not tried on a real device | Open it on 3 low-end Android phones |
| All unit-economics inputs | Assumptions | Replace with pilot data at day 60 |

## 8. User journeys

### A. Owner adds family and a supplier (2 minutes, once)
1. **💼 मेरा खाता → 👨‍👩‍👧** → sends the `/join` code to their son on WhatsApp → son types it in the bot.
2. **📦 स्टॉक / उधार → 🏭** → **हल्दी** → `शर्मा ट्रेडर्स 9415012345 3 दिन`.

### B. A normal week
- Daily: son or owner sends the evening voice note; 9 am report shows "हल्दी ~3 दिन — 60 पैकेट" with **📲 शर्मा ट्रेडर्स को ऑर्डर भेजें**.
- Sunday 6 pm: buyers won + **📊 पिछले 7 दिन का हिसाब** (sales, purchases, udhaar in and out).

### C. Month 3: towards a loan
1. **💼 → 🏦 लोन की तैयारी** shows the checklist turning green.
2. Owner taps **✅ हाँ, JECP मेरी रिपोर्ट दिखा सकता है**.
3. JECP staff run `/admin_reports` and take the passports to their lender partner. The owner can withdraw consent any time.

### D. Owner upgrades to Plus
**💼 → ⭐ → 1 महीना — ₹99** → pays the JECP UPI ID → types the UTR → JECP staff get **/approve** → owner gets "⭐ प्लस चालू!" and 10 buyers a day.

### E. JECP programme manager, weekly
`/admin` (pilot numbers, women-run, village, per Sakhi) → `/payments` → `/admin_export` (CSV for the 60-day build-or-kill test).

## 9. Files added

| File | What it holds |
| --- | --- |
| `vyapar/money.py` | Plans, payments, family sharing, business health, passport HTML, loan readiness, consent, admin stats, CSV export |
| `vyapar/bot_money.py` | 💼 मेरा खाता screens, `/join`, `/leave`, `/admin`, `/admin_export`, `/admin_reports`, `/payments`, `/approve`, `/reject` |
| `vyapar/ledger.py` (added) | Supplier per item, supplier order text, payment history, weekly card |
| `vyapar/bot_hisaab.py` (added) | 🏭 supplier screen, order buttons on restock alerts |
| `vyapar/bot.py` (changed) | 2 onboarding questions, Sakhi referral, family-aware user IDs, won buyer → customer, weekly card on Sundays |
| `tools/unit_economics.py` | The 1,000 / 10,000 calculator |
| `tests/test_phase3.py` | 9 tests incl. the full Telegram run |
