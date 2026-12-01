"""Phase 3 — the money layer: who pays, and the proof that makes them pay.

  * Plans: Free (generous) and Plus (₹99/month) paid by UPI and approved by JECP staff.
  * Family/staff sharing of one shop's books (Phase 2.1).
  * Business report ("व्यापार पासपोर्ट"): an HTML document built only from the owner's own records,
    which the owner can download and, with explicit consent, share with a lender through JECP.
  * Loan readiness checks and a consent record (no data leaves without consent; revocable).
  * JECP admin numbers and the 60-day test export.
"""
from __future__ import annotations

import csv
import html
import io
import json
import os
import secrets
from datetime import date, datetime, timedelta
from typing import Any

from .config import IST
from .db import DB, now

MONEY_SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    member_id  INTEGER PRIMARY KEY,   -- Telegram user who writes into someone else's books
    owner_id   INTEGER NOT NULL,
    joined_at  TEXT
);
CREATE TABLE IF NOT EXISTS invites (
    code       TEXT PRIMARY KEY,
    owner_id   INTEGER NOT NULL,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id     INTEGER PRIMARY KEY,
    plan        TEXT NOT NULL,
    valid_until TEXT,
    updated_at  TEXT
);
CREATE TABLE IF NOT EXISTS payment_requests (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    plan        TEXT NOT NULL,
    months      INTEGER NOT NULL,
    amount      INTEGER NOT NULL,
    utr         TEXT,                 -- UPI reference the owner types in
    status      TEXT DEFAULT 'pending',  -- pending | approved | rejected
    created_at  TEXT,
    decided_by  INTEGER,
    decided_at  TEXT
);
CREATE TABLE IF NOT EXISTS credit_consents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    purpose     TEXT,
    consent_at  TEXT,
    revoked_at  TEXT
);
"""

# columns added to earlier tables (safe to run many times)
MIGRATIONS = [
    ("businesses", "owner_gender", "TEXT"),   # woman | man | both  (for the case's women-run target)
    ("businesses", "area_type", "TEXT"),      # village | town | city (for the rural target)
    ("businesses", "referred_by", "TEXT"),    # Sakhi / JECP code from the /start link
    ("items", "supplier_id", "INTEGER"),
    # undo support: every saved hisaab batch can be reversed exactly
    ("stock_moves", "batch", "TEXT"),
    ("stock_moves", "applied", "REAL"),
    ("udhaar", "batch", "TEXT"),
    ("udhaar_payments", "batch", "TEXT"),
    ("udhaar_payments", "udhaar_id", "INTEGER"),
]

PLANS = {
    "free": {"name_hi": "मुफ़्त", "price": 0, "leads_per_day": 5},
    "plus": {"name_hi": "प्लस", "price": 99, "leads_per_day": 10},
}


def init(db: DB) -> None:
    c = db._conn
    c.executescript(MONEY_SCHEMA)
    for table, col, typ in MIGRATIONS:
        cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    c.commit()


def admin_ids() -> set[int]:
    return {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.isdigit()}


def payment_upi() -> str:
    return os.getenv("PAYMENT_UPI_ID", "")


# ------------------------------------------------------------------ family / staff sharing (Phase 2.1)
def owner_of(db: DB, user_id: int) -> int:
    r = db._conn.execute("SELECT owner_id FROM members WHERE member_id=?", (user_id,)).fetchone()
    return r[0] if r else user_id


def make_invite(db: DB, owner_id: int) -> str:
    code = secrets.token_hex(3).upper()  # e.g. 4F9A1C
    with db.tx() as c:
        c.execute("DELETE FROM invites WHERE owner_id=?", (owner_id,))
        c.execute("INSERT INTO invites (code, owner_id, created_at) VALUES (?,?,?)", (code, owner_id, now()))
    return code


def join(db: DB, member_id: int, code: str) -> int | None:
    r = db._conn.execute("SELECT owner_id FROM invites WHERE code=?", (code.strip().upper(),)).fetchone()
    if not r or r[0] == member_id:
        return None
    with db.tx() as c:
        c.execute("INSERT OR REPLACE INTO members (member_id, owner_id, joined_at) VALUES (?,?,?)",
                  (member_id, r[0], now()))
    db.log(r[0], "member_joined", {"member": member_id})
    return r[0]


def members(db: DB, owner_id: int) -> list[int]:
    return [r[0] for r in db._conn.execute("SELECT member_id FROM members WHERE owner_id=?", (owner_id,))]


def leave(db: DB, member_id: int) -> None:
    with db.tx() as c:
        c.execute("DELETE FROM members WHERE member_id=?", (member_id,))


# ------------------------------------------------------------------ plans and payments
def current_plan(db: DB, user_id: int) -> dict[str, Any]:
    r = db._conn.execute("SELECT * FROM subscriptions WHERE user_id=?", (user_id,)).fetchone()
    if r and r["plan"] in PLANS and r["valid_until"] and date.fromisoformat(r["valid_until"]) >= datetime.now(IST).date():
        return {**PLANS[r["plan"]], "plan": r["plan"], "valid_until": r["valid_until"]}
    return {**PLANS["free"], "plan": "free", "valid_until": None}


TRIAL_DAYS = 30


def start_trial(db: DB, user_id: int, days: int = TRIAL_DAYS) -> bool:
    """Pre-survey: 61% would pay only after a free trial. Every new business gets Plus free for 30 days, once."""
    if db._conn.execute("SELECT 1 FROM subscriptions WHERE user_id=?", (user_id,)).fetchone():
        return False
    until = (datetime.now(IST).date() + timedelta(days=days)).isoformat()
    with db.tx() as c:
        c.execute("INSERT INTO subscriptions (user_id, plan, valid_until, updated_at) VALUES (?,?,?,?)",
                  (user_id, "plus", until, now()))
    db.log(user_id, "trial_started", {"days": days})
    return True


def ca_month_csv(db: DB, user_id: int, year: int, month: int) -> bytes:
    """Month summary the owner can forward to their CA (pre-survey: 75% use a CA, mostly paid per filing)."""
    start = f"{year:04d}-{month:02d}-01"
    end = f"{year + (month == 12):04d}-{(month % 12) + 1:02d}-01"
    c = db._conn
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["तारीख़ / Date", "प्रकार / Type", "माल / Item", "मात्रा / Qty", "इकाई / Unit", "पार्टी / Party",
                "रकम ₹ / Amount"])
    for r in c.execute("""SELECT substr(m.at,1,10) d, m.kind, i.name, m.qty, i.unit, p.name pn, m.amount
                          FROM stock_moves m JOIN items i ON i.id=m.item_id LEFT JOIN parties p ON p.id=m.party_id
                          WHERE m.user_id=? AND m.at>=? AND m.at<? AND m.kind IN ('sale','in') ORDER BY m.at""",
                       (user_id, start, end)):
        w.writerow([r["d"], "बिक्री / Sale" if r["kind"] == "sale" else "ख़रीद-बनाया / Purchase-made", r["name"],
                    abs(r["qty"]), r["unit"], r["pn"] or "", r["amount"] or ""])
    for r in c.execute("""SELECT u.given_on d, u.direction, p.name pn, u.amount FROM udhaar u JOIN parties p
                          ON p.id=u.party_id WHERE u.user_id=? AND u.given_on>=? AND u.given_on<? ORDER BY u.given_on""",
                       (user_id, start, end)):
        w.writerow([r["d"], "उधार दिया / Credit given" if r["direction"] == "given" else "उधार लिया / Credit taken",
                    "", "", "", r["pn"], r["amount"]])
    for r in c.execute("""SELECT substr(x.at,1,10) d, p.name pn, x.amount FROM udhaar_payments x JOIN parties p
                          ON p.id=x.party_id WHERE x.user_id=? AND x.at>=? AND x.at<? ORDER BY x.at""",
                       (user_id, start, end)):
        w.writerow([r["d"], "उधार वसूली / Credit received", "", "", "", r["pn"], r["amount"]])
    tot = c.execute("""SELECT COALESCE(SUM(CASE WHEN kind='sale' THEN amount END),0),
                              COALESCE(SUM(CASE WHEN kind='in' THEN amount END),0)
                       FROM stock_moves WHERE user_id=? AND at>=? AND at<?""", (user_id, start, end)).fetchone()
    w.writerow([])
    w.writerow(["कुल बिक्री / Total sales (recorded)", "", "", "", "", "", tot[0]])
    w.writerow(["कुल ख़रीद / Total purchases (recorded)", "", "", "", "", "", tot[1]])
    w.writerow(["Self-declared by the owner in Vyapar Sahayak; not audited."])
    return ("﻿" + out.getvalue()).encode("utf-8")


def leads_cap(db: DB, user_id: int, default: int) -> int:
    p = current_plan(db, user_id)
    return max(default, p["leads_per_day"]) if p["plan"] != "free" else default


def request_payment(db: DB, user_id: int, months: int, utr: str | None = None) -> dict[str, Any]:
    amount = PLANS["plus"]["price"] * months
    with db.tx() as c:
        cur = c.execute("""INSERT INTO payment_requests (user_id, plan, months, amount, utr, created_at)
                           VALUES (?,?,?,?,?,?)""", (user_id, "plus", months, amount, utr, now()))
    db.log(user_id, "payment_requested", {"months": months, "amount": amount})
    return dict(db._conn.execute("SELECT * FROM payment_requests WHERE id=?", (cur.lastrowid,)).fetchone())


def pending_payments(db: DB) -> list[dict[str, Any]]:
    return [dict(r) for r in db._conn.execute(
        "SELECT * FROM payment_requests WHERE status='pending' ORDER BY created_at")]


def decide_payment(db: DB, request_id: int, admin_id: int, approve: bool) -> dict[str, Any] | None:
    r = db._conn.execute("SELECT * FROM payment_requests WHERE id=? AND status='pending'", (request_id,)).fetchone()
    if not r:
        return None
    with db.tx() as c:
        c.execute("UPDATE payment_requests SET status=?, decided_by=?, decided_at=? WHERE id=?",
                  ("approved" if approve else "rejected", admin_id, now(), request_id))
        if approve:
            cur = current_plan(db, r["user_id"])
            start = date.fromisoformat(cur["valid_until"]) if cur["valid_until"] else datetime.now(IST).date()
            until = start + timedelta(days=30 * r["months"])
            c.execute("""INSERT INTO subscriptions (user_id, plan, valid_until, updated_at) VALUES (?,?,?,?)
                         ON CONFLICT(user_id) DO UPDATE SET plan=excluded.plan, valid_until=excluded.valid_until,
                         updated_at=excluded.updated_at""", (r["user_id"], r["plan"], until.isoformat(), now()))
    db.log(r["user_id"], "payment_" + ("approved" if approve else "rejected"), {"id": request_id})
    return dict(db._conn.execute("SELECT * FROM payment_requests WHERE id=?", (request_id,)).fetchone())


# ------------------------------------------------------------------ business health from the owner's own records
def _days(db: DB, user_id: int, since: str) -> int:
    return db._conn.execute(
        "SELECT COUNT(DISTINCT substr(at,1,10)) FROM stock_moves WHERE user_id=? AND at>=?", (user_id, since)
    ).fetchone()[0]


def health(db: DB, user_id: int) -> dict[str, Any]:
    """Facts about the business, computed only from what the owner recorded. No external data."""
    c = db._conn
    t = datetime.now(IST)
    d90 = (t - timedelta(days=90)).isoformat(timespec="seconds")
    d30 = (t - timedelta(days=30)).isoformat(timespec="seconds")
    first = c.execute("""SELECT MIN(at) FROM (SELECT at FROM stock_moves WHERE user_id=?
                         UNION ALL SELECT given_on AS at FROM udhaar WHERE user_id=?)""",
                      (user_id, user_id)).fetchone()[0]
    days_on_record = (t.date() - date.fromisoformat(first[:10])).days + 1 if first else 0
    sales90 = c.execute("SELECT COALESCE(SUM(amount),0), COUNT(*) FROM stock_moves WHERE user_id=? AND kind='sale' "
                        "AND at>=?", (user_id, d90)).fetchone()
    sales30 = c.execute("SELECT COALESCE(SUM(amount),0) FROM stock_moves WHERE user_id=? AND kind='sale' AND at>=?",
                        (user_id, d30)).fetchone()[0]
    given = c.execute("SELECT COALESCE(SUM(amount),0), COALESCE(SUM(paid),0) FROM udhaar WHERE user_id=? AND "
                      "direction='given' AND given_on>=?", (user_id, d90[:10])).fetchone()
    open_recv = c.execute("SELECT COALESCE(SUM(amount-paid),0) FROM udhaar WHERE user_id=? AND direction='given' "
                          "AND status='open'", (user_id,)).fetchone()[0]
    overdue = c.execute("SELECT COALESCE(SUM(amount-paid),0) FROM udhaar WHERE user_id=? AND direction='given' AND "
                        "status='open' AND due_on<?", (user_id, t.date().isoformat())).fetchone()[0]
    owed = c.execute("SELECT COALESCE(SUM(amount-paid),0) FROM udhaar WHERE user_id=? AND direction='taken' AND "
                     "status='open'", (user_id,)).fetchone()[0]
    buyers_won = c.execute("SELECT COUNT(*), COALESCE(SUM(order_value),0) FROM leads WHERE user_id=? AND "
                           "status='order'", (user_id,)).fetchone()
    customers = c.execute("SELECT COUNT(*) FROM parties WHERE user_id=? AND kind='customer'", (user_id,)).fetchone()[0]
    return {
        "days_on_record": days_on_record,
        "active_days_90": _days(db, user_id, d90),
        "active_days_30": _days(db, user_id, d30),
        "sales_90": sales90[0], "sales_entries_90": sales90[1], "sales_30": sales30,
        "udhaar_given_90": given[0], "udhaar_recovered_90": given[1],
        "recovery_rate": round(given[1] / given[0], 2) if given[0] else None,
        "open_receivable": open_recv, "overdue_receivable": overdue, "owner_owes": owed,
        "new_buyers_won": buyers_won[0], "new_buyer_orders_value": buyers_won[1], "customers": customers,
    }


LOAN_RULES = [  # what a pilot lender partner would likely want to see; thresholds are our assumptions
    ("days_on_record", 90, "कम से कम 90 दिन का हिसाब"),
    ("active_days_90", 45, "90 में से कम से कम 45 दिन एंट्री"),
    ("sales_entries_90", 30, "कम से कम 30 बिक्री दर्ज"),
]


def loan_readiness(h: dict[str, Any]) -> list[tuple[str, bool, str]]:
    out = [(label, (h.get(k) or 0) >= need, f"{h.get(k) or 0}/{need}") for k, need, label in LOAN_RULES]
    rr = h.get("recovery_rate")
    out.append(("उधार वसूली 60% या ज़्यादा", rr is not None and rr >= 0.6, "-" if rr is None else f"{int(rr * 100)}%"))
    return out


def give_consent(db: DB, user_id: int, purpose: str = "lender_referral_via_jecp") -> None:
    with db.tx() as c:
        c.execute("INSERT INTO credit_consents (user_id, purpose, consent_at) VALUES (?,?,?)", (user_id, purpose, now()))
    db.log(user_id, "credit_consent", {"purpose": purpose})


def revoke_consent(db: DB, user_id: int) -> None:
    with db.tx() as c:
        c.execute("UPDATE credit_consents SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now(), user_id))
    db.log(user_id, "credit_consent_revoked", {})


def has_consent(db: DB, user_id: int) -> bool:
    return bool(db._conn.execute("SELECT 1 FROM credit_consents WHERE user_id=? AND revoked_at IS NULL",
                                 (user_id,)).fetchone())


def _r(n: Any) -> str:
    return f"₹{int(n or 0):,}"


def report_html(db: DB, user_id: int) -> bytes:
    """Printable 'व्यापार पासपोर्ट' built only from the owner's own records."""
    b = db.get_business(user_id) or {}
    h = health(db, user_id)
    checks = loan_readiness(h)
    rows = [("हिसाब कितने दिन से", f"{h['days_on_record']} दिन"),
            ("पिछले 30 / 90 दिन में एंट्री वाले दिन", f"{h['active_days_30']} / {h['active_days_90']}"),
            ("पिछले 30 दिन की बिक्री (दर्ज)", _r(h["sales_30"])),
            ("पिछले 90 दिन की बिक्री (दर्ज)", _r(h["sales_90"])),
            ("90 दिन में दिया उधार / वसूला", f"{_r(h['udhaar_given_90'])} / {_r(h['udhaar_recovered_90'])}"),
            ("अभी बाज़ार में उधार (समय से ऊपर)", f"{_r(h['open_receivable'])} ({_r(h['overdue_receivable'])})"),
            ("मालिक को चुकाना है", _r(h["owner_owes"])),
            ("व्यापार सहायक से मिले नए ग्राहक", f"{h['new_buyers_won']} ({_r(h['new_buyer_orders_value'])})"),
            ("दर्ज ग्राहक", str(h["customers"]))]
    e = html.escape
    tr = "".join(f"<tr><td>{e(k)}</td><td><b>{e(v)}</b></td></tr>" for k, v in rows)
    ck = "".join(f"<li>{'✅' if ok else '⬜'} {e(label)} <span>({e(val)})</span></li>" for label, ok, val in checks)
    gen = datetime.now(IST).strftime("%d-%m-%Y %H:%M")
    doc = f"""<!doctype html><html lang="hi"><head><meta charset="utf-8"><title>व्यापार पासपोर्ट</title>
<style>body{{font-family:'Noto Sans Devanagari',Arial,sans-serif;max-width:720px;margin:24px auto;color:#222}}
h1{{font-size:22px;margin:0}} .sub{{color:#666;font-size:13px}} table{{width:100%;border-collapse:collapse;margin:16px 0}}
td{{border-bottom:1px solid #ddd;padding:8px}} ul{{list-style:none;padding:0}} li span{{color:#666}}
.note{{font-size:12px;color:#666;border-top:1px solid #ddd;padding-top:8px}}</style></head><body>
<h1>व्यापार पासपोर्ट — {e(b.get('biz_name') or '')}</h1>
<div class="sub">{e(b.get('town') or '')} · बनाया: {gen} IST · Vyapar Sahayak (Jagriti / JECP पायलट)</div>
<table>{tr}</table><h3>लोन/क्रेडिट तैयारी</h3><ul>{ck}</ul>
<p class="note">यह रिपोर्ट सिर्फ़ मालिक द्वारा खुद दर्ज किए गए हिसाब से बनी है; इसकी किसी बैंक ने जाँच नहीं की है।
मालिक की अनुमति के बिना यह किसी को नहीं भेजी जाती। This report is self-declared data recorded by the owner.</p>
</body></html>"""
    return doc.encode("utf-8")


# ------------------------------------------------------------------ JECP admin: pilot numbers and 60-day export
def admin_stats(db: DB) -> dict[str, Any]:
    c = db._conn
    t = datetime.now(IST)
    d7 = (t - timedelta(days=7)).isoformat(timespec="seconds")
    biz = [dict(r) for r in c.execute("SELECT user_id, owner_gender, area_type, referred_by FROM businesses WHERE active=1")]
    active7 = {r[0] for r in c.execute("SELECT DISTINCT user_id FROM events WHERE at>=? AND kind NOT IN "
                                       "('start','pool_refreshed')", (d7,))}
    entry4 = sum(1 for b in biz if _days(db, b["user_id"], d7) >= 4)
    orders = c.execute("SELECT COUNT(*), COALESCE(SUM(order_value),0) FROM leads WHERE status='order'").fetchone()
    recovered = c.execute("SELECT COALESCE(SUM(paid),0) FROM udhaar WHERE direction='given'").fetchone()[0]
    by_sakhi: dict[str, int] = {}
    for b in biz:
        k = b["referred_by"] or "—"
        by_sakhi[k] = by_sakhi.get(k, 0) + 1
    return {
        "businesses": len(biz), "active_7d": len(active7 & {b["user_id"] for b in biz}),
        "women_run": sum(1 for b in biz if b["owner_gender"] in ("woman", "both")),
        "village": sum(1 for b in biz if b["area_type"] == "village"),
        "entry_4of7": entry4, "orders": orders[0], "orders_value": orders[1], "udhaar_recovered": recovered,
        "directory": db.directory_count(),
        "plus": c.execute("SELECT COUNT(*) FROM subscriptions WHERE valid_until>=?", (t.date().isoformat(),)).fetchone()[0],
        "pending_payments": len(pending_payments(db)), "by_sakhi": by_sakhi,
    }


def export_csv(db: DB) -> bytes:
    """One row per business: everything the 60-day build-or-kill test needs."""
    t = datetime.now(IST)
    d28 = (t - timedelta(days=28)).isoformat(timespec="seconds")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["user_id", "biz_name", "btype", "town", "owner_gender", "area_type", "referred_by", "onboarded",
                "leads_shown", "talked", "orders", "order_value", "entry_days_last28", "sales_90",
                "udhaar_given_90", "udhaar_recovered_90", "plan", "credit_consent"])
    for r in db._conn.execute("SELECT * FROM businesses WHERE active=1"):
        f = db.funnel(r["user_id"])
        h = health(db, r["user_id"])
        w.writerow([r["user_id"], r["biz_name"], r["btype"], r["town"], r["owner_gender"], r["area_type"],
                    r["referred_by"], (r["created_at"] or "")[:10], f["shown"], f["talked"], f["order"],
                    f["order_value"], _days(db, r["user_id"], d28), h["sales_90"], h["udhaar_given_90"],
                    h["udhaar_recovered_90"], current_plan(db, r["user_id"])["plan"], has_consent(db, r["user_id"])])
    return ("﻿" + out.getvalue()).encode("utf-8")  # BOM so Excel shows Hindi correctly


def consented_reports(db: DB) -> list[tuple[int, bytes]]:
    ids = [r[0] for r in db._conn.execute("SELECT DISTINCT user_id FROM credit_consents WHERE revoked_at IS NULL")]
    return [(i, report_html(db, i)) for i in ids]


def stats_text(s: dict[str, Any]) -> str:
    sakhi = "\n".join(f"  • {k}: {v}" for k, v in sorted(s["by_sakhi"].items(), key=lambda x: -x[1])[:10])
    return (f"📊 पायलट आँकड़े\nव्यापार: {s['businesses']} (पिछले 7 दिन सक्रिय: {s['active_7d']})\n"
            f"महिला-संचालित: {s['women_run']} · गाँव: {s['village']}\n7 में से 4+ दिन हिसाब: {s['entry_4of7']}\n"
            f"नए ग्राहकों से ऑर्डर: {s['orders']} ({_r(s['orders_value'])})\nवसूला गया उधार: {_r(s['udhaar_recovered'])}\n"
            f"साझा दुकान सूची: {s['directory']}\nप्लस: {s['plus']} · बाकी भुगतान: {s['pending_payments']}\n"
            f"सखी/रेफ़रल के हिसाब से:\n{sakhi}")


def dumps(o: Any) -> str:
    return json.dumps(o, ensure_ascii=False)
