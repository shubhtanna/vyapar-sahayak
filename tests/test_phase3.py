import asyncio
import csv
import io
import itertools
import time
from datetime import datetime, timedelta

from telegram import Update
from telegram.ext import Application

from vyapar import bot as botmod
from vyapar import ledger, money, services
from vyapar.config import IST
from vyapar.db import DB
from vyapar.entries import parse

from test_bot_flow import FakeBot

OWNER, SON, ADMIN, STRANGER = 42, 43, 900, 77
_ids = itertools.count(10_000)


def _user(i):
    return {"id": i, "is_bot": False, "first_name": f"U{i}"}


def msg(text, user=OWNER):
    m = {"message_id": next(_ids), "date": int(time.time()), "chat": {"id": user, "type": "private"},
         "from": _user(user), "text": text}
    if text.startswith("/"):
        m["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    return {"update_id": next(_ids), "message": m}


def cb(data, user=OWNER):
    return {"update_id": next(_ids), "callback_query": {
        "id": str(next(_ids)), "from": _user(user), "chat_instance": "ci", "data": data,
        "message": {"message_id": next(_ids), "date": int(time.time()), "chat": {"id": user, "type": "private"},
                    "from": {"id": 1, "is_bot": True, "first_name": "VS"}, "text": "x"}}}


def sent_to(chat_id):
    return [d.get("text", "") or d.get("caption", "") for e, d in FakeBot.sent
            if str(d.get("chat_id")) == str(chat_id) and e in ("sendMessage", "sendDocument", "editMessageText")]


def owner_db():
    db = DB(":memory:")
    db.save_business(OWNER, OWNER, {"biz_name": "श्याम मसाला", "btype": "masala", "town": "Deoria", "lat": 26.5,
                                    "lon": 83.78, "buyer_types": ["kirana"], "radius_km": 10, "profile": {},
                                    "owner_gender": "woman", "area_type": "village", "referred_by": "sakhi_ravi"})
    return db


def build(monkeypatch, db):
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
    return app


# ------------------------------------------------------------------ unit: plans, family, supplier, week, health
def test_plan_payment_approval_extends_and_raises_cap():
    db = owner_db()
    assert money.current_plan(db, OWNER)["plan"] == "free"
    assert money.leads_cap(db, OWNER, 5) == 5
    r = money.request_payment(db, OWNER, 3, "123456789012")
    assert r["amount"] == 297 and money.pending_payments(db)
    money.decide_payment(db, r["id"], ADMIN, True)
    p = money.current_plan(db, OWNER)
    assert p["plan"] == "plus" and money.leads_cap(db, OWNER, 5) == 10
    assert (datetime.fromisoformat(p["valid_until"]).date() - datetime.now(IST).date()).days == 90
    assert money.decide_payment(db, r["id"], ADMIN, True) is None  # can't decide twice
    r2 = money.request_payment(db, OWNER, 1, "999999999999")
    money.decide_payment(db, r2["id"], ADMIN, False)
    assert money.current_plan(db, OWNER)["valid_until"] == p["valid_until"]  # rejection changes nothing


def test_family_invite_join_leave():
    db = owner_db()
    code = money.make_invite(db, OWNER)
    assert money.join(db, OWNER, code) is None  # can't join own shop
    assert money.join(db, SON, "WRONG1") is None
    assert money.join(db, SON, code) == OWNER and money.owner_of(db, SON) == OWNER
    money.leave(db, SON)
    assert money.owner_of(db, SON) == SON


def test_supplier_and_order_text_in_restock_alert():
    db = owner_db()
    ledger.apply(db, OWNER, parse("हल्दी 60 पैकेट", opening=True))
    db._conn.execute("UPDATE stock_moves SET at=?", ((datetime.now(IST) - timedelta(days=9)).isoformat(),))
    ledger.apply(db, OWNER, parse("50 पैकेट हल्दी बेचा"))
    item = ledger.stock_list(db, OWNER)[0]
    it = ledger.set_supplier(db, OWNER, item["id"], "शर्मा ट्रेडर्स", "+919415012345", 3)
    assert it["lead_days"] == 3
    a = ledger.restock_alerts(db, OWNER)[0]
    assert a["supplier"] == "शर्मा ट्रेडर्स" and a["supplier_phone"] == "+919415012345"
    t = ledger.supplier_order_text("श्याम मसाला", a["name"], a["suggest"], a["unit"])
    assert "60 पैकेट हल्दी" in t


def test_week_card_and_payments_history():
    db = owner_db()
    ledger.apply(db, OWNER, parse("हल्दी 60 पैकेट", opening=True))
    ledger.apply(db, OWNER, parse("20 पैकेट हल्दी बेचा 1200 रुपये, 5 पैकेट हल्दी बेचा"))
    ledger.apply(db, OWNER, parse("30 पैकेट मिर्च खरीदा 900 रुपये"))
    ledger.apply(db, OWNER, parse("रमेश को 2000 उधार"))
    ledger.apply(db, OWNER, parse("रमेश ने 500 वापस दिए"))
    c = ledger.week_card(db, OWNER)
    assert (c["sales"], c["sale_entries"], c["sales_without_amount"], c["purchases"]) == (1200, 2, 1, 900)
    assert (c["udhaar_given"], c["udhaar_collected"]) == (2000, 500)
    txt = ledger.week_card_text(c)
    assert "₹300" in txt and "रकम नहीं लिखी" in txt and "हल्दी 25" in txt


def test_health_loan_readiness_report_and_consent():
    db = owner_db()
    ledger.apply(db, OWNER, parse("हल्दी 60 पैकेट", opening=True))
    ledger.apply(db, OWNER, parse("20 पैकेट हल्दी बेचा 1200 रुपये"))
    ledger.apply(db, OWNER, parse("रमेश को 1000 उधार"))
    ledger.apply(db, OWNER, parse("रमेश ने 800 वापस दिए"))
    h = money.health(db, OWNER)
    assert h["sales_30"] == 1200 and h["recovery_rate"] == 0.8 and h["active_days_30"] == 1
    checks = dict((label, ok) for label, ok, _ in money.loan_readiness(h))
    assert checks["उधार वसूली 60% या ज़्यादा"] and not checks["कम से कम 90 दिन का हिसाब"]
    html = money.report_html(db, OWNER).decode("utf-8")
    assert "श्याम मसाला" in html and "₹1,200" in html and "खुद दर्ज" in html
    assert money.consented_reports(db) == []
    money.give_consent(db, OWNER)
    assert money.has_consent(db, OWNER) and len(money.consented_reports(db)) == 1
    money.revoke_consent(db, OWNER)
    assert money.consented_reports(db) == []


def test_admin_stats_and_export():
    db = owner_db()
    ledger.apply(db, OWNER, parse("20 पैकेट हल्दी बेचा 1200 रुपये"))
    s = money.admin_stats(db)
    assert s["businesses"] == 1 and s["women_run"] == 1 and s["village"] == 1 and s["by_sakhi"] == {"sakhi_ravi": 1}
    rows = list(csv.reader(io.StringIO(money.export_csv(db).decode("utf-8-sig"))))
    assert rows[0][0] == "user_id" and rows[1][1] == "श्याम मसाला" and rows[1][4] == "woman"


def test_order_turns_buyer_into_customer():
    db = owner_db()
    db.upsert_leads(OWNER, [{"source": "osm", "source_id": "n/1", "name": "Gupta Kirana", "buyer_type": "kirana",
                             "phone": "+919839012345", "lat": 26.5, "lon": 83.78, "distance_km": 1, "score": 1,
                             "reason": "r"}])
    services.lead_to_customer(db, db.next_new_leads(OWNER, 1)[0])
    p = db._conn.execute("SELECT * FROM parties WHERE user_id=?", (OWNER,)).fetchone()
    assert p["name"] == "Gupta Kirana" and p["kind"] == "customer" and p["phone"] == "+919839012345"


def test_delete_removes_phase3_data_but_keeps_consent_trail():
    db = owner_db()
    money.give_consent(db, OWNER)
    money.join(db, SON, money.make_invite(db, OWNER))
    db.delete_user(OWNER)
    assert money.owner_of(db, SON) == SON and not money.has_consent(db, OWNER)
    assert db._conn.execute("SELECT COUNT(*) FROM credit_consents").fetchone()[0] == 1  # kept, marked revoked


# ------------------------------------------------------------------ Telegram flows
def test_telegram_family_supplier_account_and_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_IDS", str(ADMIN))
    monkeypatch.setenv("PAYMENT_UPI_ID", "jecp@okicici")
    db = owner_db()
    app = build(monkeypatch, db)

    async def go():
        await app.initialize()
        send = lambda u: app.process_update(Update.de_json(u, app.bot))  # noqa: E731

        # family: owner makes a code, son joins and writes into the owner's books
        await send(msg("💼 मेरा खाता"))
        await send(cb("acc:family"))
        code = db._conn.execute("SELECT code FROM invites").fetchone()[0]
        await send(msg(f"/join {code}", SON))
        assert money.owner_of(db, SON) == OWNER
        await send(msg("हल्दी 60 पैकेट, मिर्च 40 पैकेट", SON))  # not in opening mode, so not caught as hisaab
        await send(msg("📦 स्टॉक / उधार", SON))
        await send(cb("hb:open", SON))
        await send(msg("हल्दी 60 पैकेट, मिर्च 40 पैकेट", SON))
        await send(cb("en:save", SON))
        assert {i["name"] for i in ledger.stock_list(db, OWNER)} == {"हल्दी", "मिर्च"}
        await send(msg("/start", SON))  # a member can't start a second business by mistake
        assert any("जुड़े हैं" in t for t in sent_to(SON))

        # supplier for haldi, then a sale that triggers a restock alert with an order button
        hid = [i["id"] for i in ledger.stock_list(db, OWNER) if i["name"] == "हल्दी"][0]
        await send(cb("hb:sup"))
        await send(cb(f"sup:{hid}"))
        await send(msg("शर्मा ट्रेडर्स 9415012345 3 दिन"))
        assert ledger.stock_list(db, OWNER)[[i["id"] for i in ledger.stock_list(db, OWNER)].index(hid)]["lead_days"] == 3
        db._conn.execute("UPDATE stock_moves SET at=?", ((datetime.now(IST) - timedelta(days=9)).isoformat(),))
        await send(msg("50 पैकेट हल्दी बेचा 3000 रुपये"))
        await send(cb("en:save"))
        order_btns = [d for e, d in FakeBot.sent if e == "sendMessage" and "wa.me/919415012345" in str(d.get("reply_markup"))]
        assert order_btns, "restock alert should offer a WhatsApp order to the supplier"

        # account screens
        await send(cb("acc:week"))
        assert any("पिछले 7 दिन का हिसाब" in t for t in sent_to(OWNER))
        await send(cb("acc:report"))
        assert any(e == "sendDocument" for e, d in FakeBot.sent)
        await send(cb("acc:loan"))
        await send(cb("cons:give", SON))  # only the owner can consent
        assert not money.has_consent(db, OWNER)
        await send(cb("cons:give"))
        assert money.has_consent(db, OWNER)

        # plan payment -> admin approves -> owner told, cap raised
        await send(cb("acc:plan"))
        await send(cb("pl:1"))
        assert any("jecp@okicici" in t for t in sent_to(OWNER))
        await send(msg("UTR 4321 5678 9012"))
        req = money.pending_payments(db)[0]
        assert req["utr"] == "432156789012" and any(f"/approve {req['id']}" in t for t in sent_to(ADMIN))
        await send(msg(f"/approve {req['id']}", STRANGER))  # not an admin: ignored
        assert money.current_plan(db, OWNER)["plan"] == "free"
        await send(msg(f"/approve {req['id']}", ADMIN))
        assert money.current_plan(db, OWNER)["plan"] == "plus"
        assert any("प्लस चालू" in t for t in sent_to(OWNER))

        # admin numbers and exports
        await send(msg("/admin", ADMIN))
        assert any("पायलट आँकड़े" in t and "महिला-संचालित: 1" in t for t in sent_to(ADMIN))
        await send(msg("/admin_export", ADMIN))
        await send(msg("/admin_reports", ADMIN))
        docs = [d for e, d in FakeBot.sent if e == "sendDocument" and str(d.get("chat_id")) == str(ADMIN)]
        assert len(docs) == 2  # the CSV + one consented report
        n = len(FakeBot.sent)
        await send(msg("/admin", STRANGER))
        assert len(FakeBot.sent) == n  # strangers get nothing
        await app.shutdown()

    asyncio.run(go())
