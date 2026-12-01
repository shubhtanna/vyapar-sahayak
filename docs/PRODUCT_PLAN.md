# Vyapar Sahayak — Phase-by-phase product plan

*Draft, 1 Dec 2026. Labels: **[Case]** case pack · **[Research]** our earlier research files · **[Assumption]** to be tested · **[Decision]** our product call.*

## 1. The problem we are solving

- Owners in Purvanchal digitise **how they get paid** (UPI), not **how they run** the business. [Case]
- Free ledger apps (Khatabook, OkCredit, Vyapar) exist and are well funded, yet adoption in Jagriti's area is low. [Case]
- The pains owners **feel** are **finding customers** and **getting udhaar back**. Profit visibility is a real gap they don't feel. [Case]
- Why ledger apps fail here [Research + Assumption]: they ask for typing and discipline *first* and give value *later*; they are built for an owner who already wants a ledger; they are in English-first app UIs; and they never bring in a single new rupee.

**Our bet [Decision]:** lead with the pain that *brings money in* — new buyers — through the app owners already open every day (a chat app). Once the bot is trusted, the same chat becomes the place they record stock and udhaar, because by then the data has a reason to exist.

> Ledger apps ask: "write down your business so you can see it."
> Vyapar Sahayak says: "tell us your business once, and we'll find you buyers. Tell us every evening, and we'll tell you what to restock and who owes you."

## 2. Who it is for on day one

**Segment [Decision]:** small B2B sellers in Deoria and nearby districts who make or stock goods that *other businesses* buy — e.g. masala, namkeen, papad/achar, agarbatti, bakery, gur, dairy, terracotta, garments, brooms, and district wholesaler-retailers.

Field-visible screening (what a JECP field worker can see at the counter):

| Check | Join if |
| --- | --- |
| Sells to other shops, dhabas, hotels, schools, caterers | Yes |
| Has spare capacity ("can you make/stock more in 2 weeks?") | Yes |
| Has a smartphone with Telegram or WhatsApp | Yes (or a family member's) |
| Turnover | Under ₹50 lakh [Case] |
| GST status, UPI share, credit given | Recorded, not a filter |

This matches JECP's own portfolio, which is mostly makers and agro-processors, not kirana stores. [Research: JECP focus check]

## 3. Phases

### Phase 1 — "Naye grahak" (find new buyers) — **build now**

| Part | What the owner sees (Telegram, Hindi) | What happens in the back end |
| --- | --- | --- |
| 1. 2-minute onboarding | Buttons, not typing: business type → products → town (or share location) → who buys → how far you deliver → spare capacity | Saves a structured business profile; AI fills gaps from free text |
| 2. Business profile | "Aapka vyapar: Masala maker, Deoria, sells to kirana + dhaba, 15 km" | AI profiler turns answers into buyer categories, search terms and a pitch angle |
| 3. Daily leads | Every morning: **5 nearby businesses** likely to buy, with phone (if public), distance and a "why them" line | Searches public business listings (OpenStreetMap free; Google Places API if a key is set), removes duplicates, scores by fit and distance |
| 4. Ready pitch | One tap → Hindi WhatsApp message pre-written for that buyer; owner taps and sends from their own phone | AI writes a short, polite, buyer-specific pitch; WhatsApp click-to-chat link |
| 5. Group and online posts | Draft posts for WhatsApp/Facebook groups, Google Business Profile, IndiaMART | AI drafts; **owner posts personally** |
| 6. Follow-up tracker | Buttons on each lead: Called · Interested · **Order mila** · Not interested · Don't contact | Pipeline per owner; evening reminder for follow-ups |
| 7. Weekly result | "Is hafte: 20 dukaan dekhi, 6 se baat, 2 order — ₹4,800" | The proof that the bot makes money |
| 8. **Signboard scan** | "📸 दुकान जोड़ें": photo of any shop board or visiting card | AI reads name, number and shop type → **shared local buyer directory** that every seller in the district can draw on |

**What we learned while building (1 Dec 2026) [Research — our live test]:** OpenStreetMap shows only **5 businesses within 10 km of Deoria, 1 with a phone**, and the free public server often fails (502). No ready-made map knows Purvanchal's small shops. That turned into our moat: **the directory is built on the ground**, by owners and Vyapar Sakhis photographing signboards (Indian signboards almost always show a mobile number). Each scan helps every other seller nearby — a network effect free ledger apps don't have — and a verified rural retailer map is itself valuable to distributors and FMCG companies (a later payer). [Assumption]

**Phase 1 north-star metric:** *new paying buyers per active business per month.*

### Phase 2 — "Roz ka hisaab" (stock, restock and udhaar by photo and voice)

Unlocked only for owners who used Phase 1 in at least 3 of the last 4 weeks [Decision].

| Part | How the owner enters data | What the bot gives back |
| --- | --- | --- |
| Stock | Photo of shelf/godown, bill or register (image OCR); Hindi voice note ("aaj 20 packet haldi bana") | Running stock per item |
| Sales/orders | Voice or photo of the bill book, once a day or as it happens | Daily sales, top items |
| Udhaar | "Ramesh ko ₹2,000 udhaar, 30 din" (voice or text) | Due list, ageing, polite reminder the owner forwards; call reminder |
| Restock intelligence | — | Morning: "Haldi 2 din me khatam hogi — 50 packet banaiye / supplier ko order dijiye" |
| Evening digest | — | "Aaj ki bikri, kal ke order, kisse paise lene hain" |

Phase 2 must prove: entries on 4+ days a week by ≥40% of Phase 2 users (the build/kill line from our research).

**Phase 2 build spec [Decision]**

| Piece | Choice | Why |
| --- | --- | --- |
| Voice → text (Hindi/Bhojpuri-accented) | Pluggable: Sarvam AI speech API, or OpenAI Whisper, or Google Speech-to-Text | Test all three on 20 real voice notes from Deoria; pick by accuracy, then cost |
| Photo → data (register page, bill, shelf) | OpenAI vision (default; Claude optional) with a fixed JSON schema (same pattern as the signboard scan already built) | One model for text + images; works on handwritten Hindi |
| Understanding the entry | AI turns "Ramesh ko 2000 udhaar, 30 din" into `{type: udhaar, party: Ramesh, amount: 2000, due_in_days: 30}` and **reads it back for a 1-tap confirm** | Owner trust: nothing is saved without "✅ सही है" |
| New tables | `items`, `stock_moves`, `parties` (customers/suppliers), `udhaar_entries`, `reminders` | Same SQLite file; buyers from Phase 1 become `parties` automatically |
| Restock intelligence | Days-of-stock = current stock ÷ average daily sales (last 14 days); alert below lead time + 2 days | Simple, explainable; ML only once data exists |
| Udhaar | Ageing buckets (0–15, 16–30, 30+ days), due-date reminders, a polite reminder text + UPI link the owner forwards | Recovery is the second-most felt pain [Case] |
| Daily rhythm | 09:00: restock + udhaar due today + new buyers · 20:00: "आज का हिसाब बताइए" (one voice note is enough) | The evening entry is the habit; the morning list is the reward |

### Phase 3 — Money layer (who pays at scale)

- Credit: with the owner's consent, 90 days of clean order/udhaar data → referral to a lender (lender pays a fee). [Research]
- Paid tier for owners who already get orders through the bot (e.g. ₹99/month or a small fee per confirmed new buyer). [Assumption]
- JECP/CSR funds onboarding through "Vyapar Sakhis". [Research]

## 4. What we deliberately leave out of v1

Marketplace / online store (Khatabook MyStore and OkCredit OKShop were shut down [Research]), GST filing, full accounting, loans, mentors, a downloadable app, bulk messaging.

## 5. Responsible by design (built into the code)

| Rule | Why |
| --- | --- |
| Only **business** listings from public sources and official APIs; no scraping of Google Maps pages | Google Maps terms; DPDP Act |
| The **owner** sends every message from their own phone; the bot never auto-sends to strangers | WhatsApp/Facebook spam rules; TRAI commercial-communication rules |
| Max 5 new leads a day per owner | Keeps outreach personal, not bulk |
| "Don't contact" button is permanent | Respect refusals |
| No auto-posting into Facebook/WhatsApp groups — drafts only | Platform rules (Facebook group posting by API is not available) |
| Hindi consent notice at onboarding; data deletable with /delete | DPDP Act readiness |

## 6. Validation (60 days, as the case asks)

Phase 1 is cheap enough to test with real owners: 30 JECP-linked businesses, 15 get the bot (with a Vyapar Sakhi), 15 don't.
**Metric:** new paying buyers in days 31–60. **Build** if bot users gain ≥1 extra paying buyer each on average *and* ≥50% still open the bot weekly; **kill** below half of that. [Assumption — tune with the team]
