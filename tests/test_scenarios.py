"""Rigorous scenario tests built from Jagriti's pre-survey (105 owners in Deoria/Kushinagar):
trading 40% (hardware, electrical, paint, tiles, batteries), retail 30% (clothes, shoes, medicine, mobile),
manufacturing 19% (furniture, flour, mattress, paper plates, cleaning products), services (salon, printing).
68% give udhaar; 90% keep a diary. These are the sentences such owners would actually send."""
import asyncio
import random
import string

import pytest
from telegram import Update

from vyapar import bot as botmod
from vyapar import ledger, money, services
from vyapar.catalog import BUSINESS_TYPES, BUYERS
from vyapar.db import DB
from vyapar.entries import looks_like_entry, parse, words_to_digits
from vyapar.leads import build_overpass_query

from test_phase3 import cb, msg
from test_two_bots_openai import two_apps

OWNER = 42


def k(entries):
    """compact view: (kind, item/party, qty, unit, amount)"""
    out = []
    for e in entries:
        who = e.get("item") or e.get("party")
        out.append((e["kind"], who, e.get("qty"), e.get("unit") or None, e.get("amount")))
    return out


# ------------------------------------------------------------------ A. how owners actually talk
CASES = [
    # udhaar given — Hindi, Hinglish, number words, phone, days
    ("रमेश को 2000 उधार 30 दिन", [("udhaar_given", "रमेश", None, None, 2000)]),
    ("रमेश को दो हज़ार उधार तीस दिन", [("udhaar_given", "रमेश", None, None, 2000)]),
    ("Ramesh ko do hazaar udhaar", [("udhaar_given", "Ramesh", None, None, 2000)]),
    ("Pappu ko 1500 udhar diya", [("udhaar_given", "Pappu", None, None, 1500)]),
    ("मोहन को ₹1,500 उधार दिया 15 दिन", [("udhaar_given", "मोहन", None, None, 1500)]),
    ("गुप्ता जी को साढ़े तीन हज़ार उधार", [("udhaar_given", "गुप्ता जी", None, None, 3500)]),
    ("Rs.5000 udhaar Sharma ji ko", [("udhaar_given", "Sharma ji", None, None, 5000)]),
    # repayments
    ("सुरेश ने 500 वापस दिए", [("udhaar_paid", "सुरेश", None, None, 500)]),
    ("सुरेश ने पाँच सौ लौटाए", [("udhaar_paid", "सुरेश", None, None, 500)]),
    ("Ramesh ne 1000 jama kiye", [("udhaar_paid", "Ramesh", None, None, 1000)]),
    ("बबलू ने डेढ़ हज़ार दिए", [("udhaar_paid", "बबलू", None, None, 1500)]),
    # owner took credit
    ("शर्मा जी से 5000 उधार लिया", [("udhaar_taken", "शर्मा जी", None, None, 5000)]),
    ("Agarwal traders se 20 hazaar udhaar liya", [("udhaar_taken", "Agarwal traders", None, None, 20000)]),
    # sales — survey businesses and units
    ("20 पैकेट हल्दी बेचा 1200 रुपये", [("sale", "हल्दी", 20, "packet", 1200)]),
    ("बीस पैकेट हल्दी बेचा बारह सौ रुपये", [("sale", "हल्दी", 20, "packet", 1200)]),
    ("12 डिब्बे टाइल्स बेचे 6000 रुपये", [("sale", "टाइल्स", 12, "box", 6000)]),
    ("3 सेट सोफा बेचा 45 हज़ार", [("sale", "सोफा", 3, "set", 45000)]),
    ("10 जोड़ी जूते बेचे 4500", [("sale", "जूते", 10, "pair", 4500)]),
    ("5 बोतल फिनाइल बिका 250 रुपये", [("sale", "फिनाइल", 5, "bottle", 250)]),
    ("40 मीटर वायर बेचा", [("sale", "वायर", 40, "meter", None)]),
    ("8 bori pashu aahar becha 9600 rs", [("sale", "pashu aahar", 8, "bori", 9600)]),
    ("2 tin paint beche 3400", [("sale", "paint", 2, "tin", 3400)]),
    ("१० पैकेट हल्दी बेचा", [("sale", "हल्दी", 10, "packet", None)]),
    ("15 हेयरकट 1500 रुपये बिक्री", [("sale", "हेयरकट", 15, None, 1500)]),
    ("Gupta ji ko 10 packet haldi udhaar becha 500 rs",
     [("sale", "हल्दी", 10, "packet", 500), ("udhaar_given", "Gupta ji", None, None, 500)]),
    # stock made / bought
    ("aaj 50 kg mirch banaya", [("stock_in", "मिर्च", 50, "kg", None)]),
    ("ढाई क्विंटल आटा बनाया", [("stock_in", "आटा", 2.5, "quintal", None)]),
    ("50 मीटर कपड़ा आया", [("stock_in", "कपड़ा", 50, "meter", None)]),
    ("100 sqft plywood kharida 8000", [("stock_in", "plywood", 100, "sqft", 8000)]),
    ("6 अलमारी बनाई", [("stock_in", "अलमारी", 6, None, None)]),
    ("डेढ़ किलो धनिया आया", [("stock_in", "धनिया", 1.5, "kg", None)]),
    # several in one breath
    ("आज 30 पैकेट गरम मसाला बना और 12 पैकेट गरम मसाला बिका",
     [("stock_in", "गरम मसाला", 30, "packet", None), ("sale", "गरम मसाला", 12, "packet", None)]),
    ("रमेश को 2000 उधार, सुरेश ने 500 दिए",
     [("udhaar_given", "रमेश", None, None, 2000), ("udhaar_paid", "सुरेश", None, None, 500)]),
    # not records: must be ignored (go to advice instead)
    ("kal ka rate kya hai", []),
    ("नमस्ते भाई", []),
    ("माल ज़्यादा कैसे बिकेगा?", []),
    ("मुद्रा लोन कैसे मिलेगा", []),
    ("paise do", []),
    ("", []),
]


@pytest.mark.parametrize("text,expected", CASES, ids=[c[0][:30] or "empty" for c in CASES])
def test_owner_sentences(text, expected):
    assert k(parse(text)) == expected


OPENING = [
    ("हल्दी 40 पैकेट, मिर्च 25 पैकेट, धनिया 10 kg", [("हल्दी", 40, "packet"), ("मिर्च", 25, "packet"), ("धनिया", 10, "kg")]),
    ("टाइल्स 200 डिब्बे, सीमेंट 50 बोरी", [("टाइल्स", 200, "box"), ("सीमेंट", 50, "bori")]),
    ("जूते चालीस जोड़ी\nचप्पल साठ जोड़ी", [("जूते", 40, "pair"), ("चप्पल", 60, "pair")]),
    ("pine wood 300 feet", [("pine wood", 300, "feet")]),
]


@pytest.mark.parametrize("text,expected", OPENING, ids=[c[0][:25] for c in OPENING])
def test_opening_stock_lists(text, expected):
    assert [(e["item"], e["qty"], e["unit"]) for e in parse(text, opening=True)] == expected


@pytest.mark.parametrize("words,digits", [
    ("दो हज़ार", "2000"), ("साढ़े तीन सौ", "350"), ("सवा सौ", "125"), ("पौने दो सौ", "175"), ("ढाई लाख", "250000"),
    ("पच्चीस हज़ार पाँच सौ", "25500"), ("5 हज़ार", "5000"), ("do hazaar", "2000"), ("डेढ़ किलो", "1.5 किलो"),
    ("दे दो", "दे दो"), ("paise do", "paise do"), ("एक दुकान", "एक दुकान"), ("साथ में", "साथ में"),
])
def test_number_words(words, digits):
    assert words_to_digits(words) == digits


def test_entry_detection_vs_questions():
    for t in ["रमेश को दो हज़ार उधार", "20 पैकेट बेचा", "सुरेश ने 500 दिए", "aaj 50 kg banaya"]:
        assert looks_like_entry(t), t
    for t in ["kal ka rate kya hai", "मेरा माल कैसे बिके", "GST कैसे भरें", "loan chahiye 50000"]:
        assert not looks_like_entry(t), t


# ------------------------------------------------------------------ B. garbage in, no crash
def test_fuzz_parser_never_crashes():
    rnd = random.Random(7)
    alphabet = string.printable + "उधारबेचाबनायाहज़ारसौदोतीन₹,।🙏😀०१२३"
    samples = ["".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 120))) for _ in range(400)]
    samples += ["0" * 500, "₹" * 50, "उधार " * 300, "'; DROP TABLE items; --", "\x00\x01", "🙏" * 100,
                "1,2,3,4,5", "को को को", "ने ने 5", "99999999999999999999 पैकेट बेचा"]
    for s in samples:
        parse(s)
        parse(s, opening=True)
        looks_like_entry(s)
        words_to_digits(s)
        services.parse_shop_text(s)


def test_absurd_values_are_still_safe_in_ledger():
    db = DB(":memory:")
    ledger.apply(db, 1, parse("99999999999999999999 पैकेट हल्दी बेचा"))  # stock floors at 0, no crash
    assert ledger.stock_list(db, 1)[0]["stock"] == 0
    assert ledger.clean_entries([{"kind": "sale", "item": "x", "qty": -5}]) == []
    assert ledger.clean_entries([{"kind": "udhaar_given", "party": "", "amount": 100}]) == []
    assert ledger.clean_entries([{"kind": "unknown"}, {}, None and {}]) == []


# ------------------------------------------------------------------ C. ledger correctness and undo
def test_undo_restores_everything_exactly():
    db = DB(":memory:")
    ledger.apply(db, 1, parse("हल्दी 40 पैकेट", opening=True))
    b1 = ledger.new_batch()
    ledger.apply(db, 1, parse("रमेश को 2000 उधार और 10 पैकेट हल्दी बेचा 600"), batch=b1)
    assert ledger.stock_list(db, 1)[0]["stock"] == 30 and ledger.receivables(db, 1)[0]["due"] == 2000
    b2 = ledger.new_batch()
    ledger.apply(db, 1, parse("रमेश ने 500 दिए"), batch=b2)
    assert ledger.receivables(db, 1)[0]["due"] == 1500
    assert ledger.undo(db, 1, b2) == 1
    assert ledger.receivables(db, 1)[0]["due"] == 2000  # payment reversed
    assert ledger.undo(db, 1, b1) == 2
    assert ledger.stock_list(db, 1)[0]["stock"] == 40 and ledger.receivables(db, 1) == []
    assert ledger.undo(db, 1, b1) == 0  # twice is harmless


def test_undo_after_stock_was_clamped_to_zero():
    db = DB(":memory:")
    ledger.apply(db, 1, parse("हल्दी 5 पैकेट", opening=True))
    b = ledger.new_batch()
    ledger.apply(db, 1, parse("20 पैकेट हल्दी बेचा"), batch=b)  # only 5 existed
    assert ledger.stock_list(db, 1)[0]["stock"] == 0
    ledger.undo(db, 1, b)
    assert ledger.stock_list(db, 1)[0]["stock"] == 5  # back to the real 5, not 20


def test_undo_last_without_batch_and_full_payment_from_button():
    db = DB(":memory:")
    ledger.apply(db, 1, parse("रमेश को 2000 उधार"))
    pid = ledger.receivables(db, 1)[0]["party_id"]
    ledger.settle(db, 1, pid, 2000)  # "✅ पूरे मिले" button path
    db._conn.commit()
    assert ledger.receivables(db, 1) == []
    ledger.undo(db, 1)  # /undo: the most recent action was the payment
    assert ledger.receivables(db, 1)[0]["due"] == 2000


def test_items_merge_across_scripts_and_units_kept():
    db = DB(":memory:")
    ledger.apply(db, 1, parse("haldi 40 packet", opening=True))
    ledger.apply(db, 1, parse("10 पैकेट हल्दी बेचा"))
    items = ledger.stock_list(db, 1)
    assert len(items) == 1 and items[0]["name"] == "हल्दी" and items[0]["stock"] == 30
    assert items[0]["unit"] == "packet"


def test_trial_and_ca_export():
    db = DB(":memory:")
    db.save_business(1, 1, {"biz_name": "Shiv Hardware", "btype": "hardware", "profile": {}})
    assert money.start_trial(db, 1) and not money.start_trial(db, 1)  # only once
    assert money.current_plan(db, 1)["plan"] == "plus" and money.leads_cap(db, 1, 5) == 10
    ledger.apply(db, 1, parse("40 मीटर वायर बेचा 2400 रुपये, 10 डिब्बे स्विच खरीदा 3000"))
    ledger.apply(db, 1, parse("रमेश को 2000 उधार"))
    from datetime import datetime

    from vyapar.config import IST
    t = datetime.now(IST)
    csv_text = money.ca_month_csv(db, 1, t.year, t.month).decode("utf-8-sig")
    assert "वायर" in csv_text and "2400" in csv_text and "3000" in csv_text and "रमेश" in csv_text
    assert "Total sales (recorded),,,,,,2400" in csv_text


# ------------------------------------------------------------------ D. catalogue fits the survey's businesses
def test_every_business_type_has_findable_buyers():
    for bt in BUSINESS_TYPES.values():
        assert len(bt.buyers) >= 2, bt.id
        for b in bt.buyers:
            assert BUYERS[b].osm and BUYERS[b].google_query, b
        q = build_overpass_query(26.5, 83.78, 10, [BUYERS[b] for b in bt.buyers])
        assert q.count("nwr[") >= 1 and "around:10000" in q
    survey_kinds = ["hardware", "building_mat", "furniture", "clothes_shoes", "electronics", "medicine", "printing",
                    "agri_inputs", "paper_plastic", "salon_service", "food_service", "atta"]
    assert all(s in BUSINESS_TYPES for s in survey_kinds)


# ------------------------------------------------------------------ E. every button and wrong click, both bots
@pytest.fixture
def bots(monkeypatch):
    db = DB(":memory:")
    a1, a2 = two_apps(monkeypatch, db)

    async def no_refresh(*a, **kw):
        return {"added": 0}
    monkeypatch.setattr(botmod.services, "refresh_pool", no_refresh)
    return db, a1, a2


def _run(app_list, updates):
    async def go():
        for a in app_list:
            await a.initialize()
        for a, u in updates:
            await a.process_update(Update.de_json(u, a.bot))
        for a in app_list:
            await a.shutdown()
    asyncio.run(go())


def test_every_button_before_registering_is_polite(bots):
    from test_bot_flow import FakeBot
    db, a1, a2 = bots
    p1 = ["🔍 नए ग्राहक", "📋 मेरे ग्राहक", "📸 दुकान जोड़ें", "✍️ पोस्ट / लिस्टिंग", "📈 मेरी प्रगति", "🌐 ऑनलाइन दिखें",
          "⚙️ प्रोफ़ाइल", "/leads", "/stats", "/menu", "/delete", "random text", "/admin", "/join XYZ", "/leave"]
    p2 = ["📒 हिसाब लिखें", "📦 स्टॉक / उधार", "💼 मेरा खाता", "⚙️ प्रोफ़ाइल", "/undo", "रमेश को 2000 उधार", "/menu"]
    _run([a1, a2], [(a1, msg(t)) for t in p1] + [(a2, msg(t)) for t in p2])
    errors = [d for e, d in FakeBot.sent if "गड़बड़" in str((d.get("text") or ""))]
    assert not errors, errors  # nothing crashed into the error handler
    assert db.get_business(OWNER) is None


def test_stale_and_forged_button_clicks(bots):
    from test_bot_flow import FakeBot
    db, a1, a2 = bots
    db.save_business(OWNER, OWNER, {"biz_name": "Shiv Hardware", "btype": "hardware", "town": "Deoria", "lat": 26.5,
                                    "lon": 83.78, "buyer_types": ["contractor"], "radius_km": 10, "profile": {}})
    db.save_business(7, 7, {"biz_name": "Other", "btype": "masala", "town": "Deoria", "lat": 26.5, "lon": 83.78,
                            "buyer_types": ["kirana"], "radius_km": 10, "profile": {}})
    db.upsert_leads(7, [{"source": "osm", "source_id": "n/1", "name": "Someone else's lead", "buyer_type": "kirana",
                         "phone": "+919800000001", "lat": 26.5, "lon": 83.78, "distance_km": 1, "score": 1,
                         "reason": "r"}])
    other_lead = db.next_new_leads(7, 1)[0]["id"]
    clicks = [(a1, cb(f"ld:{other_lead}:pitch")), (a1, cb(f"ld:{other_lead}:order")), (a1, cb("ld:99999:called")),
              (a1, cb("shop:save")), (a1, cb("shoptype:kirana")), (a1, cb("widen:25")), (a1, cb("post:group")),
              (a2, cb("en:save")), (a2, cb("en:cancel")), (a2, cb("en:undo:nonexistent")), (a2, cb("ud:9999:full")),
              (a2, cb("ud:9999:part")), (a2, cb("ud:9999:snooze")), (a2, cb("sup:9999")), (a2, msg("Sharma 9415012345 3 din")),
              (a2, cb("hb:stock")), (a2, cb("hb:recv")), (a2, cb("hb:pay")), (a2, cb("hb:sup")), (a2, cb("acc:week")),
              (a2, cb("acc:report")), (a2, cb("acc:ca")), (a2, cb("acc:loan")), (a2, cb("pl:1")), (a2, cb("cons:revoke")),
              (a1, cb("prof:keep")), (a1, cb("ph:shop"))]
    _run([a1, a2], clicks)
    assert db.get_lead(other_lead)["status"] == "new"  # another owner's lead can't be touched
    errors = [d for e, d in FakeBot.sent if "गड़बड़" in str((d.get("text") or ""))]
    assert not errors, errors


def test_wrong_input_at_every_onboarding_step(bots, monkeypatch):
    from test_bot_flow import FakeBot
    db, a1, a2 = bots

    async def fake_geocode(town, client=None):
        return (26.5, 83.78) if "deoria" in town.lower() else None
    monkeypatch.setattr(services, "geocode", fake_geocode)
    ups = [msg("/start"), msg("hello?"), cb("consent:yes"), cb("bt:masala"),  # button before the name: ignored
           msg("Shiv Hardware"), msg("I don't know"), cb("bt:hardware"), cb("prod:skip"), cb("by:done"),
           msg("Nowhere-town-xyz"), cb("by:contractor"), cb("by:contractor"), cb("by:done"), msg("ten km"),
           cb("rad:25"), cb("cap:some"), cb("own:skip"), cb("area:town")]
    _run([a1], [(a1, u) for u in ups])
    b = db.get_business(OWNER)
    assert b and b["btype"] == "hardware" and b["radius_km"] == 25 and b["lat"] is None
    texts = [(d.get("text") or "") for e, d in FakeBot.sent]
    assert any("नक्शे पर नहीं मिली" in t for t in texts)  # unknown town is explained, not silent
    assert not any("गड़बड़" in t for t in texts)


def test_cancel_midway_then_restart_and_b2c_tip(bots):
    from test_bot_flow import FakeBot
    db, a1, a2 = bots
    ups = [msg("/start"), cb("consent:yes"), msg("Sita Footwear"), msg("/cancel"),
           msg("/start"), cb("consent:yes"), msg("Sita Footwear"), cb("bt:clothes_shoes"), msg("जूते, चप्पल"),
           msg("Deoria"), cb("by:done"), cb("rad:10"), cb("cap:double"), cb("own:woman"), cb("area:town")]
    _run([a1], [(a1, u) for u in ups])
    b = db.get_business(OWNER)
    assert b["biz_name"] == "Sita Footwear" and b["owner_gender"] == "woman"
    texts = [(d.get("text") or "") for e, d in FakeBot.sent]
    assert any("आम ग्राहकों" in t for t in texts)  # retail owner gets the B2C advice
    assert any("30 दिन प्लस मुफ़्त" in t for t in texts)  # free trial announced
    assert money.current_plan(db, OWNER)["plan"] == "plus"


def test_phase2_day_in_the_life_with_undo(bots):
    from test_bot_flow import FakeBot
    db, a1, a2 = bots
    db.save_business(OWNER, OWNER, {"biz_name": "Shiv Hardware", "btype": "hardware", "town": "Deoria", "lat": 26.5,
                                    "lon": 83.78, "buyer_types": ["contractor"], "radius_km": 10, "profile": {}})
    day = [msg("📦 स्टॉक / उधार"), cb("hb:open"), msg("वायर 500 मीटर, स्विच 40 डिब्बे, पेंट 20 टीन"), cb("en:save"),
           msg("📒 हिसाब लिखें"), msg("120 मीटर वायर बेचा सात हज़ार दो सौ रुपये"), cb("en:save"),
           msg("ठेकेदार रामू को पंद्रह हज़ार उधार पैंतालीस दिन"), cb("en:save"),
           msg("3 टीन पेंट बेचा 5100"), cb("en:save")]
    _run([a2], [(a2, u) for u in day])
    stock = {i["name"]: i["stock"] for i in ledger.stock_list(db, OWNER)}
    assert stock == {"वायर": 380, "स्विच": 40, "पेंट": 17}
    assert ledger.receivables(db, OWNER)[0]["due"] == 15000
    assert ledger.today_sales(db, OWNER) == (2, 12300)
    # the owner realises the paint sale was wrong: press the undo button of that save
    undo_btns = [d for e, d in FakeBot.sent if e == "editMessageText" and "en:undo:" in str(d.get("reply_markup"))]
    last_batch = str(undo_btns[-1]["reply_markup"]).split("en:undo:")[1].split("'")[0]
    _run([a2], [(a2, cb(f"en:undo:{last_batch}"))])
    assert {i["name"]: i["stock"] for i in ledger.stock_list(db, OWNER)}["पेंट"] == 20
    assert ledger.today_sales(db, OWNER) == (1, 7200)


def test_error_handler_replies_instead_of_silence(bots, monkeypatch):
    from test_bot_flow import FakeBot
    db, a1, a2 = bots
    db.save_business(OWNER, OWNER, {"biz_name": "X", "btype": "masala", "profile": {}})

    def boom(*a, **kw):
        raise RuntimeError("simulated failure")
    monkeypatch.setattr(services, "funnel_text", boom)
    _run([a1], [(a1, msg("📈 मेरी प्रगति"))])
    assert any("गड़बड़" in str((d.get("text") or "")) for e, d in FakeBot.sent)
