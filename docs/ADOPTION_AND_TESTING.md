# Will owners adopt it? — Survey-based assessment and test report

*1 Dec 2026. Source: Jagriti's `Entrepreneur_Market_Research__Pre-Survey.xlsx` (105 valid responses; the case pack mentions 62 — check with Jagriti which is final). Labels: **[Survey]** counted from the file · **[Test]** our tests · **[Judgement]** our assessment.*

## 1. Who answered — and who didn't

| | Share | What it means |
| --- | --- | --- |
| Deoria / Kushinagar | 86% / 12% | Good for a Deoria pilot |
| Men | **96%** (4 women) | Says almost nothing about women-run businesses [Survey] |
| Graduates | 89% | The *most* digitally ready owners; rural and less-educated owners will find it harder [Judgement] |
| 3+ years in business | 58% | Established businesses with settled habits |
| Trading / retail / manufacturing / services | 40% / 30% / 19% / 3% | Hardware, electrical, paint, tiles, clothes, shoes, medicine, furniture, flour, mattresses, salons, printing |
| Monthly revenue ₹30k–1 lakh | 67% | Small but steady |

**Use it as an upper bound**: if these owners don't adopt, rural women-run shops won't either.

## 2. What the survey says about each bot

| Finding [Survey] | For Phase 1 (नए ग्राहक) | For Phase 2 (हिसाब) |
| --- | --- | --- |
| 98% keep written records; 59% daily; **90% in a diary** | — | We compete with a habit that already works. **The bot must be faster than the diary**, so it reads a photo of the diary page they already write (no double entry) |
| 92% say they know their monthly profit | — | Profit view is not a pull; don't lead with it |
| **68% give udhaar**; all track it "manually", follow up by phone/visit; "customers don't pay on time" | — | Udhaar list + reminders in the owner's name is the strongest Phase 2 hook |
| Only 23% record stock, but "inventory problem", "wood of many sizes", "unsold stock", "seasonal" come up | — | Restock alerts help a minority now; units like boxes, feet, sets, quintals were missing and are now added |
| Problems named most: **new customers / market linkage**, seasonal and unsold stock, loans, online competition (retail) | Directly addresses the #1 named problem for traders and makers | — |
| **87% use WhatsApp, 90% Instagram, 81% YouTube — Telegram is not listed** | Biggest adoption risk for both bots | Same |
| 70% never tried an accounting app; those who did use Tally/Marg/Vyapar/Khatabook (paid up to ₹26,000) | — | Owners who use Tally won't switch; target the 70% who use only a diary |
| Why no better records: "no awareness" (most common answer) | Needs a human introducer (Sakhi/JECP) | Same |
| **Pay: 61% "only if free trial first"**, 10% yes, 10% expect free | Free 30-day Plus trial now automatic | Same |
| **75% use a CA**, mostly ₹1,000 per filing | — | "CA के लिए महीने का हिसाब" export now one tap (saves the owner work → reason to keep entering) |
| Advice from family (95%); phone help: self 81%, family 50% | Family members can `/join` the shop | Same |
| Language: Hindi + English comfortable | Hindi with common English words works | Same |
| 98% open to a trial | Recruiting a pilot will be easy | Same |

## 3. Likely adoption, per segment [Judgement — to be tested in the 60-day pilot]

| Segment (share of survey) | Phase 1 fit | Phase 2 fit | Expected weekly use after 1 month |
| --- | --- | --- | --- |
| Manufacturers selling to shops (19%) — flour, furniture, mattress, paper plates, cleaning products | **High**: B2B buyers are exactly what we find | Medium: stock + udhaar to shops | 40–60% |
| Traders / wholesalers (40%) — hardware, electrical, paint, tiles, batteries, cattle feed | **High**: contractors, electricians, shops, offices | **High**: udhaar to contractors/shops is large | 40–60% |
| Retailers (30%) — clothes, shoes, medicine, mobile | Low–medium: buyers are the public; useful only for bulk buyers (schools, offices) + Google/WhatsApp posts | Medium: udhaar to regular customers | 20–35% |
| Services (3%) — salon, printing, repair | Low–medium | Low | 10–20% |

**Overall honest view:** strong fit for traders and makers (~59% of the survey) on the problem they name most (new customers) and on udhaar. Weak fit for walk-in retail. **Telegram itself is the biggest risk**: nobody in the survey listed it. Mitigation: Sakhi-assisted install for the pilot, and WhatsApp as the production channel once the 60-day test passes (see section 6).

## 4. What we changed because of the survey

| Change | Why (survey) | Status |
| --- | --- | --- |
| 11 new business types (hardware/electrical/paint, building material, furniture, clothes & shoes, electronics, medicine, printing, cattle feed & agri, paper plates/plastic, salon/services, cafe) and 10 new buyer types (contractors, electricians, carpenters, offices, clinics, vets/dairy farms, electronics shops, paint/building shops, salons, stationery) | The real mix is hardware, retail and furniture, not only food makers | ✅ built + tested |
| Retail/service owners get B2C advice (Google listing, WhatsApp status posts) plus bulk buyers (schools, offices, hotels) | 30% retail sell to the public | ✅ |
| **Diary-page photo is the headline way to enter hisaab** | 90% already write a diary daily | ✅ (live test: 4/4 lines read) |
| Hindi number words (दो हज़ार, साढ़े तीन सौ, डेढ़, ढाई, सवा, पौने) understood even without AI | People speak amounts in words | ✅ |
| New units: box/डिब्बा, carton, meter, feet, sqft, set, pair, bottle, tin, quintal, ton, roll, sheet, bundle | Tiles, wire, wood, shoes, paint, flour | ✅ |
| **↩️ Undo** button after every save, and `/undo` | A diary can be corrected; the bot must be too | ✅ |
| **30-day free Plus trial** for every new business | 61% pay only after a free trial | ✅ |
| **📤 CA export** (monthly CSV of sales, purchases, udhaar) | 75% use a CA | ✅ |
| Friendly reply if anything ever crashes | No silent failures | ✅ |

## 5. How we tested

**120 automated tests pass** (`.venv\Scripts\python -m pytest`, all offline, no real keys used):

| Area | Tests | Examples |
| --- | --- | --- |
| How owners actually talk | 40 sentences + 4 stock lists + 13 number-word cases | "रमेश को दो हज़ार उधार तीस दिन", "12 डिब्बे टाइल्स बेचे 6000", "3 सेट सोफा बेचा 45 हज़ार", "ढाई क्विंटल आटा बनाया", "8 bori pashu aahar becha 9600 rs", questions like "मुद्रा लोन कैसे मिलेगा" must NOT become entries |
| Garbage input | 410 random/hostile strings | emojis, 500 zeros, SQL text, control characters, huge numbers — nothing crashes |
| Ledger correctness | undo of every entry type, undo after stock was floored at zero, undo of a button payment, items merging across Hindi/English spelling | |
| Every button before registering | 22 buttons/commands on both bots | polite reply, no crash |
| Stale and forged clicks | 27 clicks: old confirm buttons, another owner's lead, deleted items, fake IDs | nobody can touch another owner's data |
| Wrong input at every onboarding step | text where buttons are expected, unknown town, "ten km", /cancel midway | flow recovers, unknown town is explained |
| A day in the life | hardware trader: opening stock → sales by number words → contractor udhaar → wrong paint sale undone | stock, udhaar and today's sales exact |
| Earlier suites | Phase 1, Phase 2, Phase 2.1/3, two bots, OpenAI request format | 49 tests |

**Live tests with the real OpenAI key (1 Dec 2026):**

| Check | Result |
| --- | --- |
| 24 messy real-world sentences (Hinglish, number words, credit sales, services, questions) | First run **22/24 (92%)**; after fixing both misses (a cut-off AI answer; "taiyar hui" read as opening stock) **23/24 (96%)**. The remaining miss is ambiguous ("सलीम ने आधा पैसा दिया 1000 बाकी 1000" also added ₹1000 as new udhaar) and is visible on the confirm screen before saving |
| Faster "minimal" AI setting | 2.5 s instead of ~6 s, but only 19/24 and it misread the diary page → **not used for hisaab** (accuracy beats speed for money records); used only for signboards |
| Voice round-trip (Hindi speech → transcription → entry), 3 sentences | **3/3 word-perfect and saved correctly** |
| Diary page photo (5 handwritten-style lines) | **4/4 entries correct** |
| Shop signboard photo | Phone, address and shop type correct; name lost some vowel marks (our test image could not draw Hindi letters properly) |
| Web + map buyer search, Sector 20 Gurugram | 176 businesses, 21 with phone numbers, ~50 s |
| Speed | ~6 s per AI reading; slow replies remain a risk on poor networks |

## 6. Still not proven (say so to the judges)

| Risk | Why it matters | What we'd do |
| --- | --- | --- |
| Telegram adoption | 0 of 105 listed Telegram | Sakhi installs it in the pilot; move to WhatsApp Business API after the test passes (paid per conversation) |
| Women and rural owners | 4 women in the survey | Pilot quota: ≥30% women-run, ≥50% village (as in our validation plan); voice-first entry |
| Thin map data in small towns | 5 businesses within 10 km of Deoria on OpenStreetMap | Web search + signboard scans by Sakhis |
| Real handwriting and real Bhojpuri-accented voice | Tested only on generated samples | 20 real diary photos and 20 real voice notes in week 1 |
| Will a buyer reply to a pitch? | No data | Measured in the pilot (pitch → reply → order) |
| Cost of AI per owner | ~₹5/month assumed | Measure in the pilot; switch to a cheaper model if quality holds |
