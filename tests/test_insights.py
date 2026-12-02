"""Customer intelligence, udhaar guard and season engine — the parts that make us more than a ledger."""
import asyncio
from datetime import date, datetime, timedelta

from telegram import Update

from vyapar import insights, ledger, seasons
from vyapar.config import IST
from vyapar.db import DB
from vyapar.entries import parse
from vyapar.leads import score_leads

from test_phase3 import cb, msg
from test_two_bots_openai import two_apps

OWNER = 42


def ago(days: int) -> str:
    return (datetime.now(IST) - timedelta(days=days)).isoformat(timespec="seconds")


def dago(days: int) -> str:
    return (datetime.now(IST).date() - timedelta(days=days)).isoformat()


def setup_history(db: DB) -> None:
    """Three customers with different habits, backdated."""
    db.save_business(OWNER, OWNER, {"biz_name": "Shiv Hardware", "btype": "hardware", "town": "Deoria", "lat": 26.5,
                                    "lon": 83.78, "buyer_types": ["contractor"], "radius_km": 10, "profile": {}})
    ledger.apply(db, OWNER, parse("वायर 1000 मीटर", opening=True))
    # Gupta: buys every ~10 days, last 14 days ago -> due to re-order; pays on time
    for d in (44, 34, 24, 14):
        b = ledger.new_batch()
        ledger.apply(db, OWNER, parse("गुप्ता जी को 50 मीटर वायर बेचा 3000 रुपये"), batch=b)
        db._conn.execute("UPDATE stock_moves SET at=? WHERE batch=?", (ago(d), b))
    # Ramu: credit customer, paid late twice, now overdue
    for given, paid in ((90, 70), (60, 15)):
        b = ledger.new_batch()
        ledger.apply(db, OWNER, parse("रामू ठेकेदार को 10000 उधार 30 दिन"), batch=b)
        db._conn.execute("UPDATE udhaar SET given_on=?, due_on=? WHERE batch=?", (dago(given), dago(given - 30), b))
        pid = ledger.receivables(db, OWNER)[0]["party_id"]
        ledger.settle(db, OWNER, pid, 10000)
        db._conn.execute("UPDATE udhaar_payments SET at=? WHERE id=(SELECT MAX(id) FROM udhaar_payments)", (ago(paid),))
    b = ledger.new_batch()
    ledger.apply(db, OWNER, parse("रामू ठेकेदार को 8000 उधार 30 दिन"), batch=b)
    db._conn.execute("UPDATE udhaar SET given_on=?, due_on=? WHERE batch=?", (dago(40), dago(10), b))
    # Sita: reliable payer, paid within 10 days
    b = ledger.new_batch()
    ledger.apply(db, OWNER, parse("सीता स्टोर को 3000 उधार 30 दिन"), batch=b)
    db._conn.execute("UPDATE udhaar SET given_on=?, due_on=? WHERE batch=?", (dago(20), dago(-10), b))
    pid = [p for p in insights.customer_profiles(db, OWNER) if p["name"] == "सीता स्टोर"][0]["party_id"]
    ledger.settle(db, OWNER, pid, 3000)
    db._conn.execute("UPDATE udhaar_payments SET at=? WHERE id=(SELECT MAX(id) FROM udhaar_payments)", (ago(10),))
    db._conn.commit()


def test_buying_cycle_and_reorder_due():
    db = DB(":memory:")
    setup_history(db)
    g = [p for p in insights.customer_profiles(db, OWNER) if p["name"] == "गुप्ता जी"][0]
    assert g["orders"] == 4 and g["cycle_days"] == 10 and g["days_since"] == 14 and g["reorder_due"]
    assert g["avg_order"] == 3000 and "वायर" in g["last_items"]
    text = insights.reorder_text("Shiv Hardware", g)
    assert "50 मीटर वायर" in text and "14 दिन" in text


def test_payment_habit_and_credit_guard_levels():
    db = DB(":memory:")
    setup_history(db)
    profs = {p["name"]: p for p in insights.customer_profiles(db, OWNER)}
    r, s = profs["रामू ठेकेदार"], profs["सीता स्टोर"]
    assert r["paid_count"] == 2 and r["avg_pay_days"] == 32 and r["on_time_rate"] == 0.5  # (20 + 45) / 2
    assert r["open_due"] == 8000 and r["overdue_days"] == 10
    assert s["on_time_rate"] == 1.0 and "भरोसेमंद" in insights.reliability(s)
    assert insights.credit_check(db, OWNER, "रामू ठेकेदार", 5000)["level"] == "risky"  # already overdue
    assert insights.credit_check(db, OWNER, "सीता स्टोर", 2000)["level"] == "ok"
    assert insights.credit_check(db, OWNER, "नया ग्राहक", 2000)["level"] == "new"


def test_slow_payer_is_flagged_even_when_not_overdue():
    db = DB(":memory:")
    db.save_business(OWNER, OWNER, {"biz_name": "X", "btype": "masala", "profile": {}})
    for given, paid in ((120, 40), (70, 10)):  # took 80 and 60 days on a 30-day term
        b = ledger.new_batch()
        ledger.apply(db, OWNER, parse("बबलू को 4000 उधार 30 दिन"), batch=b)
        db._conn.execute("UPDATE udhaar SET given_on=?, due_on=? WHERE batch=?", (dago(given), dago(given - 30), b))
        pid = ledger.receivables(db, OWNER)[0]["party_id"]
        ledger.settle(db, OWNER, pid, 4000)
        db._conn.execute("UPDATE udhaar_payments SET at=? WHERE id=(SELECT MAX(id) FROM udhaar_payments)", (ago(paid),))
    chk = insights.credit_check(db, OWNER, "बबलू", 4000)
    assert chk["level"] == "watch" and "70 दिन" in chk["note"]


def test_daily_plan_puts_overdue_money_first_then_reorders():
    db = DB(":memory:")
    setup_history(db)
    plan = insights.daily_plan(db, OWNER)
    assert [p["name"] for p in plan["collect"]] == ["रामू ठेकेदार"]
    assert [p["name"] for p in plan["reorder"]] == ["गुप्ता जी"]
    text = insights.plan_text(plan)
    assert "रामू ठेकेदार: ₹8,000, 10 दिन ऊपर" in text and "हर ~10 दिन" in text


def test_phase1_orders_feed_the_buying_cycle():
    db = DB(":memory:")
    db.save_business(OWNER, OWNER, {"biz_name": "X", "btype": "masala", "profile": {}})
    from vyapar import services
    for i, d in enumerate((40, 25, 10)):
        db.upsert_leads(OWNER, [{"source": "osm", "source_id": f"n/{i}", "name": "Gupta Kirana", "buyer_type": "kirana",
                                 "phone": "+919839012345", "lat": 26.5, "lon": 83.78, "distance_km": 1, "score": 1,
                                 "reason": "r"}])
    lead = db.next_new_leads(OWNER, 1)[0]
    services.lead_to_customer(db, lead)
    db.set_status(lead["id"], "order", 2500)
    db._conn.execute("UPDATE leads SET updated_at=? WHERE id=?", (ago(10), lead["id"]))
    db._conn.commit()
    p = insights.customer_profiles(db, OWNER)[0]
    assert p["name"] == "Gupta Kirana" and p["orders"] == 1 and p["avg_order"] == 2500 and p["days_since"] == 10


def test_season_engine():
    dec, jul, feb = date(2026, 12, 2), date(2027, 7, 10), date(2027, 2, 20)
    assert "caterer" in seasons.boosted_buyers("masala", dec)
    assert "शादियों" in seasons.tip("masala", dec)
    assert "बरसात" in seasons.tip("building_mat", jul)
    assert "होली" in seasons.tip("namkeen", feb) or "शादि" in seasons.tip("namkeen", feb)
    assert seasons.tip("agri_inputs", date(2027, 3, 15)).startswith("🗓️ अगले महीने")  # harvest is coming
    for s in seasons.SEASONS:
        assert s.months and s.buyers and s.tip_hi


def test_season_boost_changes_lead_order():
    raw = [{"source": "osm", "source_id": "1", "name": "Gupta Kirana", "buyer_type": "kirana", "phone": "+919800000001",
            "address": None, "lat": 26.501, "lon": 83.78},
           {"source": "osm", "source_id": "2", "name": "Shubh Caterers", "buyer_type": "caterer",
            "phone": "+919800000002", "address": None, "lat": 26.501, "lon": 83.78}]
    plain = score_leads(raw, 26.5, 83.78, 10, ["kirana", "caterer"])
    boosted = score_leads(raw, 26.5, 83.78, 10, ["kirana", "caterer"], {"caterer"})
    assert plain[0]["name"] == "Gupta Kirana" and boosted[0]["name"] == "Shubh Caterers"
    assert "मौसम" in boosted[0]["reason"]


def test_telegram_plan_guard_and_customer_view(monkeypatch):
    from test_bot_flow import FakeBot
    db = DB(":memory:")
    a1, a2 = two_apps(monkeypatch, db)
    setup_history(db)

    async def go():
        for a in (a1, a2):
            await a.initialize()
        s1 = lambda u: a1.process_update(Update.de_json(u, a1.bot))  # noqa: E731
        s2 = lambda u: a2.process_update(Update.de_json(u, a2.bot))  # noqa: E731
        await s1(msg("📞 आज किसे फ़ोन करें"))
        t = [d.get("text") or "" for e, d in FakeBot.sent if e == "sendMessage"]
        assert any("रामू ठेकेदार: ₹8,000 बाकी" in x for x in t) and any("🔁 गुप्ता जी" in x for x in t)
        # the udhaar guard appears on the confirm screen before saving
        await s2(msg("रामू ठेकेदार को 5000 उधार 30 दिन"))
        confirm = [d.get("text") or "" for e, d in FakeBot.sent if e == "sendMessage"][-1]
        assert "मैंने यह समझा" in confirm and "पहले से ₹8,000 बाकी" in confirm
        await s2(cb("en:cancel"))
        await s2(cb("hb:cust"))
        assert any("ग्राहक कुंडली" in (d.get("text") or "") for e, d in FakeBot.sent)
        for a in (a1, a2):
            await a.shutdown()

    asyncio.run(go())
