import asyncio
from datetime import datetime, timedelta

import pytest
from telegram import Update
from telegram.ext import Application

from vyapar import bot as botmod
from vyapar import ledger, services
from vyapar.config import IST
from vyapar.db import DB
from vyapar.entries import looks_like_entry, parse

from test_bot_flow import FakeBot, cb, msg, texts


# ------------------------------------------------------------------ parser
@pytest.mark.parametrize("text,expected", [
    ("रमेश को 2000 उधार 30 दिन", [("udhaar_given", "रमेश", 2000)]),
    ("Ramesh ne 1000 wapas diye", [("udhaar_paid", "Ramesh", 1000)]),
    ("सुरेश ने ₹700 दिए", [("udhaar_paid", "सुरेश", 700)]),
    ("शर्मा जी से 5000 उधार लिया", [("udhaar_taken", "शर्मा जी", 5000)]),
    ("मोहन को ₹1,500 उधार दिया 15 दिन", [("udhaar_given", "मोहन", 1500)]),
])
def test_parse_udhaar(text, expected):
    got = [(e["kind"], e["party"], e["amount"]) for e in parse(text)]
    assert got == expected


def test_parse_stock_and_sales():
    e = parse("20 पैकेट हल्दी बेचा 1200 रुपये")[0]
    assert (e["kind"], e["item"], e["qty"], e["unit"], e["amount"]) == ("sale", "हल्दी", 20, "packet", 1200)
    e = parse("aaj 50 kg mirch banaya")[0]
    assert (e["kind"], e["item"], e["qty"], e["unit"]) == ("stock_in", "मिर्च", 50, "kg")
    two = parse("आज 30 पैकेट गरम मसाला बना और 12 पैकेट गरम मसाला बिका")
    assert [x["kind"] for x in two] == ["stock_in", "sale"] and two[0]["item"] == "गरम मसाला"
    credit = parse("Gupta ji ko 10 packet haldi udhaar becha 500 rs")
    assert [x["kind"] for x in credit] == ["sale", "udhaar_given"]
    op = parse("हल्दी 40 पैकेट, मिर्च 25 पैकेट, धनिया 10 kg", opening=True)
    assert [(x["item"], x["qty"]) for x in op] == [("हल्दी", 40), ("मिर्च", 25), ("धनिया", 10)]
    assert parse("१० पैकेट हल्दी बेचा")[0]["qty"] == 10  # Hindi digits


def test_not_an_entry():
    assert not looks_like_entry("kal ka rate kya hai")
    assert not looks_like_entry("नमस्ते")
    assert parse("नमस्ते भाई") == []


# ------------------------------------------------------------------ ledger maths
def _db_with_owner():
    db = DB(":memory:")
    db.save_business(1, 1, {"biz_name": "श्याम मसाला", "btype": "masala", "town": "Deoria", "lat": 26.5,
                            "lon": 83.78, "buyer_types": ["kirana"], "radius_km": 10, "profile": {}})
    return db


def test_stock_flow_and_negative_guard():
    db = _db_with_owner()
    ledger.apply(db, 1, parse("हल्दी 40 पैकेट", opening=True))
    ledger.apply(db, 1, parse("20 पैकेट हल्दी बेचा"))
    ledger.apply(db, 1, parse("10 पैकेट हल्दी बनाया"))
    assert ledger.stock_list(db, 1)[0]["stock"] == 30
    warn = ledger.apply(db, 1, parse("100 पैकेट हल्दी बेचा"))
    assert warn and ledger.stock_list(db, 1)[0]["stock"] == 0


def test_udhaar_settle_fifo_ageing_and_payables():
    db = _db_with_owner()
    ledger.apply(db, 1, parse("रमेश को 2000 उधार 30 दिन"))
    ledger.apply(db, 1, parse("रमेश को 500 उधार"))
    ledger.apply(db, 1, parse("शर्मा जी से 5000 उधार लिया"))
    r = ledger.receivables(db, 1)
    assert len(r) == 1 and r[0]["due"] == 2500 and r[0]["days_overdue"] == -30
    ledger.apply(db, 1, parse("रमेश ने 2200 वापस दिए"))
    assert ledger.receivables(db, 1)[0]["due"] == 300
    warn = ledger.apply(db, 1, parse("सुरेश ने 100 दिए"))  # never owed anything
    assert warn
    assert ledger.payables(db, 1)[0]["due"] == 5000
    assert ledger.ageing(ledger.receivables(db, 1)) == {"0-15": 300, "16-30": 0, "30+": 0}


def test_overdue_shows_in_morning_report_and_snooze():
    db = _db_with_owner()
    ledger.apply(db, 1, parse("मोहन को 1500 उधार 30 दिन"))
    past = (datetime.now(IST).date() - timedelta(days=35)).isoformat()
    db._conn.execute("UPDATE udhaar SET given_on=?, due_on=?", (past, (datetime.now(IST).date() - timedelta(days=5)).isoformat()))
    rep = ledger.morning_report(db, 1)
    assert "मोहन" in rep and "5 दिन ऊपर" in rep and "₹1,500" in rep
    assert ledger.ageing(ledger.receivables(db, 1))["30+"] == 1500
    pid = ledger.receivables(db, 1)[0]["party_id"]
    ledger.snooze(db, 1, pid, 7)
    assert ledger.receivables(db, 1)[0]["days_overdue"] == -7


def test_restock_alert_from_sales_rate():
    db = _db_with_owner()
    ledger.apply(db, 1, parse("हल्दी 60 पैकेट, मिर्च 100 पैकेट", opening=True))
    # 10 days of history: 50 haldi sold (5/day), 10 mirch sold (1/day)
    ten_days_ago = (datetime.now(IST) - timedelta(days=9)).isoformat(timespec="seconds")
    db._conn.execute("UPDATE stock_moves SET at=?", (ten_days_ago,))
    ledger.apply(db, 1, parse("50 पैकेट हल्दी बेचा, 10 पैकेट मिर्च बेचा"))
    alerts = ledger.restock_alerts(db, 1)
    assert [a["name"] for a in alerts] == ["हल्दी"]  # 10 left at 5/day = 2 days <= lead 2 + 2
    a = alerts[0]
    assert a["rate"] == 5 and a["days_left"] == 2 and a["suggest"] == 60  # 14 days x 5 - 10


def test_reminder_text_and_delete():
    t = ledger.reminder_text("श्याम मसाला", "रमेश", 2500, "shyam@okicici")
    assert "₹2,500" in t and "shyam@okicici" in t
    db = _db_with_owner()
    ledger.apply(db, 1, parse("रमेश को 2000 उधार"))
    db.delete_user(1)
    assert not ledger.has_ledger(db, 1)


def test_read_entries_without_ai_uses_rules():
    got, reader = asyncio.run(services.read_entries("रमेश को 2000 उधार 30 दिन"))
    if not services.settings.ai_enabled:
        assert reader == "rules" and got[0]["kind"] == "udhaar_given"


# ------------------------------------------------------------------ Telegram flow
def test_hisaab_flow_in_telegram(monkeypatch):
    db = _db_with_owner()
    db.save_business(42, 42, {"biz_name": "श्याम मसाला", "btype": "masala", "town": "Deoria", "lat": 26.5,
                              "lon": 83.78, "buyer_types": ["kirana"], "radius_km": 10, "profile": {}})
    monkeypatch.setattr(botmod, "db", db)
    FakeBot.sent = []
    application = Application.builder().bot(FakeBot("1:T")).build()

    class B:
        def token(self, _):
            return self

        def build(self):
            return application
    orig = Application.builder
    monkeypatch.setattr(Application, "builder", staticmethod(lambda: B()))
    monkeypatch.setattr(botmod.settings.__class__, "telegram_token", property(lambda s: "1:T"))
    app = botmod.build_app()
    monkeypatch.setattr(Application, "builder", orig)

    async def go():
        await app.initialize()
        send = lambda u: app.process_update(Update.de_json(u, app.bot))  # noqa: E731
        await send(msg("📦 स्टॉक / उधार"))
        await send(cb("hb:open"))
        await send(msg("हल्दी 40 पैकेट, मिर्च 25 पैकेट"))
        assert "मैंने यह समझा" in texts()[-1]
        await send(cb("en:save"))
        assert {i["name"]: i["stock"] for i in ledger.stock_list(db, 42)} == {"हल्दी": 40, "मिर्च": 25}

        # free text that looks like hisaab is caught even without pressing the button
        await send(msg("रमेश को 2000 उधार 30 दिन और 20 पैकेट हल्दी बेचा 1200 रुपये"))
        assert "रमेश को ₹2,000 उधार" in texts()[-1]
        await send(cb("en:save"))
        assert [i["stock"] for i in ledger.stock_list(db, 42) if i["name"] == "हल्दी"] == [20]
        assert ledger.receivables(db, 42)[0]["due"] == 2000

        # add a phone -> reminder button opens the owner's WhatsApp
        pid = ledger.receivables(db, 42)[0]["party_id"]
        await send(cb(f"ud:{pid}:phone"))
        await send(msg("98390 12345"))
        await send(msg("📦 स्टॉक / उधार"))
        await send(cb("hb:recv"))
        last = [d for e, d in FakeBot.sent if e == "sendMessage"][-1]
        assert "wa.me/919839012345" in str(last.get("reply_markup"))

        # partial payment, then full
        await send(cb(f"ud:{pid}:part"))
        await send(msg("500"))
        assert ledger.receivables(db, 42)[0]["due"] == 1500
        await send(cb(f"ud:{pid}:full"))
        assert ledger.receivables(db, 42) == []

        # a normal question is not swallowed as hisaab
        n = len(FakeBot.sent)
        await send(msg("मेरा माल ज़्यादा कैसे बिके?"))
        assert not any("मैंने यह समझा" in d.get("text", "") for e, d in FakeBot.sent[n:])
        await app.shutdown()

    asyncio.run(go())
