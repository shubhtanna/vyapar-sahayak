"""Phase 2 — रोज़ का हिसाब: stock, sales, udhaar, and what to do about them.

Entries come from text, voice (after speech-to-text) or photos (after AI reading) as
a list of dicts:
    {kind, item, qty, unit, party, phone, amount, days}
kind: opening_stock | stock_in | sale | udhaar_given | udhaar_paid | udhaar_taken
Nothing is saved until the owner confirms the read-back.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any

from .config import IST
from .db import DB, now
from .leads import is_mobile

LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    name       TEXT NOT NULL,
    unit       TEXT DEFAULT '',
    stock      REAL DEFAULT 0,
    lead_days  INTEGER DEFAULT 2,     -- days needed to make / receive more
    updated_at TEXT,
    UNIQUE(user_id, name)
);
CREATE TABLE IF NOT EXISTS parties (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    name       TEXT NOT NULL,
    phone      TEXT,
    kind       TEXT DEFAULT 'customer',  -- customer | supplier
    created_at TEXT,
    UNIQUE(user_id, name)
);
CREATE TABLE IF NOT EXISTS stock_moves (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id  INTEGER NOT NULL,
    item_id  INTEGER NOT NULL,
    qty      REAL NOT NULL,      -- + in, - out
    kind     TEXT NOT NULL,      -- opening | in | sale
    party_id INTEGER,
    amount   INTEGER,
    source   TEXT,               -- text | voice | photo
    at       TEXT
);
CREATE TABLE IF NOT EXISTS udhaar_payments (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id   INTEGER NOT NULL,
    party_id  INTEGER NOT NULL,
    amount    INTEGER NOT NULL,
    at        TEXT
);
CREATE TABLE IF NOT EXISTS udhaar (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id   INTEGER NOT NULL,
    party_id  INTEGER NOT NULL,
    direction TEXT NOT NULL,     -- given (they owe the owner) | taken (owner owes them)
    amount    INTEGER NOT NULL,
    paid      INTEGER DEFAULT 0,
    given_on  TEXT,
    due_on    TEXT,
    status    TEXT DEFAULT 'open',
    source    TEXT
);
"""

DEFAULT_CREDIT_DAYS = 30
UNIT_HI = {"kg": "किलो", "packet": "पैकेट", "bori": "बोरी", "piece": "पीस", "dozen": "दर्जन", "litre": "लीटर",
           "gram": "ग्राम", "quintal": "क्विंटल", "ton": "टन", "box": "डिब्बा", "pair": "जोड़ी", "set": "सेट",
           "bottle": "बोतल", "tin": "टीन", "meter": "मीटर", "feet": "फीट", "sqft": "वर्ग फीट", "roll": "रोल",
           "sheet": "शीट", "bundle": "बंडल", "": ""}
UNIT_KEYS = [k for k in UNIT_HI if k]


def init(db: DB) -> None:
    db._conn.executescript(LEDGER_SCHEMA)
    db._conn.commit()


def today() -> date:
    return datetime.now(IST).date()


def norm(name: str | None) -> str:
    return " ".join((name or "").strip().split())[:60]


def rupees(n: float | int) -> str:
    return f"₹{int(round(n)):,}"


# ------------------------------------------------------------------ helpers
def _item(db: DB, user_id: int, name: str, unit: str = "") -> dict[str, Any]:
    name = norm(name)
    c = db._conn
    r = c.execute("SELECT * FROM items WHERE user_id=? AND name=?", (user_id, name)).fetchone()
    if r:
        if unit and not r["unit"]:
            c.execute("UPDATE items SET unit=? WHERE id=?", (unit, r["id"]))
        return dict(c.execute("SELECT * FROM items WHERE id=?", (r["id"],)).fetchone())
    cur = c.execute("INSERT INTO items (user_id, name, unit, stock, updated_at) VALUES (?,?,?,0,?)",
                    (user_id, name, unit or "", now()))
    return dict(c.execute("SELECT * FROM items WHERE id=?", (cur.lastrowid,)).fetchone())


def _party(db: DB, user_id: int, name: str, phone: str | None = None, kind: str = "customer") -> dict[str, Any]:
    name = norm(name) or "बिना नाम"
    c = db._conn
    r = c.execute("SELECT * FROM parties WHERE user_id=? AND name=?", (user_id, name)).fetchone()
    if r:
        if phone and not r["phone"]:
            c.execute("UPDATE parties SET phone=? WHERE id=?", (phone, r["id"]))
        return dict(c.execute("SELECT * FROM parties WHERE id=?", (r["id"],)).fetchone())
    cur = c.execute("INSERT INTO parties (user_id, name, phone, kind, created_at) VALUES (?,?,?,?,?)",
                    (user_id, name, phone, kind, now()))
    return dict(c.execute("SELECT * FROM parties WHERE id=?", (cur.lastrowid,)).fetchone())


# ------------------------------------------------------------------ validation + read-back
def clean_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop entries that can't be saved safely (missing item/party/amount)."""
    ok = []
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        k = e.get("kind")
        qty = e.get("qty")
        amt = e.get("amount")
        if k in ("opening_stock", "stock_in", "sale") and norm(e.get("item")) and isinstance(qty, (int, float)) and qty > 0:
            ok.append(e)
        elif k in ("udhaar_given", "udhaar_paid", "udhaar_taken") and norm(e.get("party")) \
                and isinstance(amt, (int, float)) and amt > 0:
            ok.append(e)
    return ok


def describe(e: dict[str, Any]) -> str:
    """One Hindi line per entry, used for the confirm step."""
    unit = UNIT_HI.get(e.get("unit") or "", e.get("unit") or "")
    q = f"{e.get('qty'):g} {unit}".strip() if e.get("qty") is not None else ""
    amt = f" · {rupees(e['amount'])}" if e.get("amount") else ""
    k = e["kind"]
    if k == "opening_stock":
        return f"📦 {e['item']}: अभी {q} स्टॉक में"
    if k == "stock_in":
        return f"📦 +{q} {e['item']} (बना / माल आया){amt}"
    if k == "sale":
        who = f" — {e['party']} को" if e.get("party") else ""
        return f"🛒 −{q} {e['item']} बिका{who}{amt}"
    if k == "udhaar_given":
        days = int(e.get("days") or DEFAULT_CREDIT_DAYS)
        due = today() + timedelta(days=days)
        return f"💸 {e['party']} को {rupees(e['amount'])} उधार · {days} दिन में वापस ({due.day}/{due.month})"
    if k == "udhaar_paid":
        return f"✅ {e['party']} ने {rupees(e['amount'])} लौटाए"
    if k == "udhaar_taken":
        return f"📝 आपने {e['party']} से {rupees(e['amount'])} उधार लिया"
    return str(e)


# ------------------------------------------------------------------ saving
def new_batch() -> str:
    """Sortable by creation time (nanoseconds + a per-process counter), so '/undo' always picks the latest."""
    import itertools
    import time

    global _BATCH_SEQ
    try:
        _BATCH_SEQ
    except NameError:
        _BATCH_SEQ = itertools.count()
    return f"{time.time_ns():020d}{next(_BATCH_SEQ) % 1_000_000:06d}"


def apply(db: DB, user_id: int, entries: list[dict[str, Any]], source: str = "text",
          batch: str | None = None) -> list[str]:
    """Save confirmed entries as one batch (so the owner can undo them together).
    Returns warnings in Hindi (e.g. stock went below zero)."""
    warnings: list[str] = []
    ts = now()
    batch = batch or new_batch()
    with db.tx() as c:
        for e in clean_entries(entries):
            k = e["kind"]
            if k in ("opening_stock", "stock_in", "sale"):
                it = _item(db, user_id, e["item"], e.get("unit") or "")
                party = _party(db, user_id, e["party"], e.get("phone")) if e.get("party") else None
                if k == "opening_stock":
                    delta = e["qty"] - it["stock"]
                    mk = "opening"
                elif k == "stock_in":
                    delta, mk = e["qty"], "in"
                else:
                    delta, mk = -e["qty"], "sale"
                new_stock = it["stock"] + delta
                if new_stock < 0:
                    warnings.append(f"⚠️ {it['name']} का स्टॉक शून्य से कम हो रहा था — 0 मान लिया। "
                                    f"'शुरुआती स्टॉक' दोबारा बता दें।")
                    new_stock = 0
                c.execute("UPDATE items SET stock=?, updated_at=? WHERE id=?", (new_stock, ts, it["id"]))
                c.execute("""INSERT INTO stock_moves (user_id, item_id, qty, kind, party_id, amount, source, at,
                             batch, applied) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                          (user_id, it["id"], delta, mk, party["id"] if party else None, e.get("amount"), source, ts,
                           batch, new_stock - it["stock"]))
            elif k in ("udhaar_given", "udhaar_taken"):
                party = _party(db, user_id, e["party"], e.get("phone"),
                               "customer" if k == "udhaar_given" else "supplier")
                days = int(e.get("days") or DEFAULT_CREDIT_DAYS)
                c.execute("""INSERT INTO udhaar (user_id, party_id, direction, amount, given_on, due_on, source, batch)
                             VALUES (?,?,?,?,?,?,?,?)""",
                          (user_id, party["id"], "given" if k == "udhaar_given" else "taken", int(e["amount"]),
                           today().isoformat(), (today() + timedelta(days=days)).isoformat(), source, batch))
            elif k == "udhaar_paid":
                party = _party(db, user_id, e["party"], e.get("phone"))
                left = settle(db, user_id, party["id"], int(e["amount"]), batch=batch)
                if left > 0:
                    warnings.append(f"ℹ️ {party['name']} पर {rupees(left)} का कोई खुला उधार दर्ज नहीं था, इसलिए "
                                    f"यह रकम कहीं नहीं जोड़ी। अगर उधार पहले दिया था तो पहले वह लिखें।")
    db.log(user_id, "hisaab_saved", {"n": len(entries), "source": source, "batch": batch})
    return warnings


def undo(db: DB, user_id: int, batch: str | None = None) -> int:
    """Reverse one saved batch (default: the most recent one). Returns how many records were reversed."""
    c = db._conn
    if batch is None:
        r = c.execute("""SELECT batch FROM (SELECT batch, at FROM stock_moves WHERE user_id=? AND batch IS NOT NULL
                         UNION ALL SELECT batch, given_on AS at FROM udhaar WHERE user_id=? AND batch IS NOT NULL
                         UNION ALL SELECT batch, at FROM udhaar_payments WHERE user_id=? AND batch IS NOT NULL)
                         ORDER BY batch DESC LIMIT 1""", (user_id, user_id, user_id)).fetchone()
        if not r:
            return 0
        batch = r[0]
    n = 0
    with db.tx():
        for m in c.execute("SELECT * FROM stock_moves WHERE user_id=? AND batch=?", (user_id, batch)).fetchall():
            applied = m["applied"] if m["applied"] is not None else m["qty"]
            c.execute("UPDATE items SET stock=MAX(0, stock-?), updated_at=? WHERE id=?", (applied, now(), m["item_id"]))
            c.execute("DELETE FROM stock_moves WHERE id=?", (m["id"],))
            n += 1
        for p in c.execute("SELECT * FROM udhaar_payments WHERE user_id=? AND batch=?", (user_id, batch)).fetchall():
            if p["udhaar_id"]:
                c.execute("UPDATE udhaar SET paid=MAX(0, paid-?), status='open' WHERE id=?", (p["amount"], p["udhaar_id"]))
            c.execute("DELETE FROM udhaar_payments WHERE id=?", (p["id"],))
            n += 1
        cur = c.execute("DELETE FROM udhaar WHERE user_id=? AND batch=?", (user_id, batch))
        n += cur.rowcount
    db.log(user_id, "hisaab_undone", {"batch": batch, "n": n})
    return n


def settle(db: DB, user_id: int, party_id: int, amount: int, batch: str | None = None) -> int:
    """Apply a payment to the oldest open udhaar first. Returns any amount left over."""
    c = db._conn
    for r in c.execute("""SELECT * FROM udhaar WHERE user_id=? AND party_id=? AND direction='given' AND status='open'
                          ORDER BY given_on, id""", (user_id, party_id)).fetchall():
        if amount <= 0:
            break
        due = r["amount"] - r["paid"]
        pay = min(due, amount)
        amount -= pay
        status = "paid" if pay == due else "open"
        c.execute("UPDATE udhaar SET paid=paid+?, status=? WHERE id=?", (pay, status, r["id"]))
        c.execute("INSERT INTO udhaar_payments (user_id, party_id, amount, at, batch, udhaar_id) VALUES (?,?,?,?,?,?)",
                  (user_id, party_id, pay, now(), batch or new_batch(), r["id"]))
    return amount


def snooze(db: DB, user_id: int, party_id: int, days: int = 7) -> None:
    with db.tx() as c:
        c.execute("""UPDATE udhaar SET due_on=? WHERE user_id=? AND party_id=? AND direction='given' AND status='open'
                     AND due_on <= ?""", ((today() + timedelta(days=days)).isoformat(), user_id, party_id,
                                          today().isoformat()))


# ------------------------------------------------------------------ views
def stock_list(db: DB, user_id: int) -> list[dict[str, Any]]:
    return [dict(r) for r in db._conn.execute("SELECT * FROM items WHERE user_id=? ORDER BY name", (user_id,))]


def receivables(db: DB, user_id: int) -> list[dict[str, Any]]:
    """Who owes the owner money, oldest due first, with ageing."""
    rows = db._conn.execute(
        """SELECT p.id AS party_id, p.name, p.phone, SUM(u.amount - u.paid) AS due, MIN(u.due_on) AS due_on,
                  MIN(u.given_on) AS since
           FROM udhaar u JOIN parties p ON p.id = u.party_id
           WHERE u.user_id=? AND u.direction='given' AND u.status='open'
           GROUP BY p.id HAVING due > 0 ORDER BY due_on""", (user_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["days_overdue"] = (today() - date.fromisoformat(d["due_on"])).days
        d["age_days"] = (today() - date.fromisoformat(d["since"])).days
        out.append(d)
    return out


def payables(db: DB, user_id: int) -> list[dict[str, Any]]:
    rows = db._conn.execute(
        """SELECT p.name, SUM(u.amount - u.paid) AS due, MIN(u.due_on) AS due_on FROM udhaar u
           JOIN parties p ON p.id=u.party_id WHERE u.user_id=? AND u.direction='taken' AND u.status='open'
           GROUP BY p.id HAVING due > 0 ORDER BY due_on""", (user_id,)).fetchall()
    return [dict(r) for r in rows]


def ageing(recv: list[dict[str, Any]]) -> dict[str, int]:
    b = {"0-15": 0, "16-30": 0, "30+": 0}
    for r in recv:
        key = "0-15" if r["age_days"] <= 15 else "16-30" if r["age_days"] <= 30 else "30+"
        b[key] += r["due"]
    return b


def restock_alerts(db: DB, user_id: int, window_days: int = 14, cover_days: int = 14) -> list[dict[str, Any]]:
    """Items likely to run out before more can be made/received.

    daily rate = units sold in the last `window_days` / days of history (at least 1, at most window).
    Alert when days left <= lead time + 2. Suggest enough for `cover_days` of sales.
    """
    since = (datetime.now(IST) - timedelta(days=window_days)).isoformat(timespec="seconds")
    out = []
    suppliers = {r["id"]: dict(r) for r in db._conn.execute("SELECT * FROM parties WHERE user_id=?", (user_id,))}
    for it in stock_list(db, user_id):
        r = db._conn.execute(
            "SELECT -SUM(qty) AS sold, MIN(at) AS first FROM stock_moves WHERE item_id=? AND kind='sale' AND at>=?",
            (it["id"], since)).fetchone()
        sold = r["sold"] or 0
        if sold <= 0:
            continue
        first = db._conn.execute("SELECT MIN(at) FROM stock_moves WHERE item_id=?", (it["id"],)).fetchone()[0]
        hist = (datetime.now(IST) - datetime.fromisoformat(first)).days + 1 if first else 1
        rate = sold / max(1, min(window_days, hist))
        days_left = it["stock"] / rate if rate else math.inf
        if days_left <= it["lead_days"] + 2:
            suggest = max(0, math.ceil(rate * cover_days - it["stock"]))
            sup = suppliers.get(it.get("supplier_id"))
            out.append({**it, "rate": round(rate, 1), "days_left": round(days_left, 1), "suggest": suggest,
                        "supplier": sup["name"] if sup else None, "supplier_phone": sup["phone"] if sup else None})
    out.sort(key=lambda x: x["days_left"])
    return out


def today_sales(db: DB, user_id: int) -> tuple[int, int]:
    start = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
    r = db._conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(amount),0) FROM stock_moves WHERE user_id=? AND kind='sale' AND at>=?",
        (user_id, start)).fetchone()
    return r[0], r[1]


def has_ledger(db: DB, user_id: int) -> bool:
    return bool(db._conn.execute(
        "SELECT 1 FROM items WHERE user_id=? UNION SELECT 1 FROM udhaar WHERE user_id=? LIMIT 1",
        (user_id, user_id)).fetchone())


def delete_user(db: DB, user_id: int) -> None:
    with db.tx() as c:
        for t in ("items", "parties", "stock_moves", "udhaar"):
            c.execute(f"DELETE FROM {t} WHERE user_id=?", (user_id,))


# ------------------------------------------------------------------ messages
def reminder_text(biz_name: str, party_name: str, due: int, upi_id: str | None = None) -> str:
    pay = f"\nUPI से भेज सकते हैं: {upi_id}" if upi_id else ""
    return (f"नमस्ते {party_name} जी 🙏\n{biz_name} की तरफ़ से याद दिला रहे हैं: आपका {rupees(due)} बाकी है। "
            f"सुविधा हो तो इस हफ्ते चुका दीजिए।{pay}\nधन्यवाद!")


def morning_report(db: DB, user_id: int) -> str | None:
    lines = []
    alerts = restock_alerts(db, user_id)
    if alerts:
        lines.append("📦 *माल ख़त्म होने वाला है*")
        for a in alerts[:5]:
            unit = UNIT_HI.get(a["unit"], a["unit"])
            lines.append(f"• {a['name']}: {a['stock']:g} {unit} बचा, रोज़ ~{a['rate']:g} बिकता है → "
                         f"~{a['days_left']:g} दिन। *{a['suggest']} {unit}* बनाइए/मँगाइए")
    recv = receivables(db, user_id)
    due_now = [r for r in recv if r["days_overdue"] >= 0]
    if due_now:
        lines.append("\n💰 *आज पैसे माँगने हैं*")
        for r in due_now[:5]:
            late = f" ({r['days_overdue']} दिन ऊपर)" if r["days_overdue"] > 0 else " (आज)"
            lines.append(f"• {r['name']}: {rupees(r['due'])}{late}")
    if recv:
        lines.append(f"\nकुल बाज़ार में उधार: {rupees(sum(r['due'] for r in recv))}")
    return "\n".join(lines) if lines else None


# ------------------------------------------------------------------ Phase 2.1: suppliers and weekly card
def set_supplier(db: DB, user_id: int, item_id: int, name: str | None, phone: str | None,
                 lead_days: int | None) -> dict[str, Any] | None:
    it = db._conn.execute("SELECT * FROM items WHERE id=? AND user_id=?", (item_id, user_id)).fetchone()
    if not it:
        return None
    with db.tx() as c:
        sup_id = it["supplier_id"]
        if name:
            sup = _party(db, user_id, name, phone, "supplier")
            c.execute("UPDATE parties SET kind='supplier' WHERE id=?", (sup["id"],))
            sup_id = sup["id"]
        c.execute("UPDATE items SET supplier_id=?, lead_days=COALESCE(?, lead_days) WHERE id=?",
                  (sup_id, lead_days, item_id))
    return dict(db._conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone())


def supplier_order_text(biz_name: str, item: str, qty: float, unit: str) -> str:
    u = UNIT_HI.get(unit, unit)
    return (f"नमस्ते जी 🙏 {biz_name} से। कृपया {qty:g} {u} {item} भेज दीजिए। "
            f"रेट और पहुँचने का दिन बता दीजिए। धन्यवाद!")


def week_card(db: DB, user_id: int) -> dict[str, Any]:
    since = (datetime.now(IST) - timedelta(days=7)).isoformat(timespec="seconds")
    c = db._conn
    sales = c.execute("SELECT COALESCE(SUM(amount),0), COUNT(*), SUM(amount IS NULL) FROM stock_moves WHERE "
                      "user_id=? AND kind='sale' AND at>=?", (user_id, since)).fetchone()
    buys = c.execute("SELECT COALESCE(SUM(amount),0) FROM stock_moves WHERE user_id=? AND kind='in' AND at>=?",
                     (user_id, since)).fetchone()[0]
    given = c.execute("SELECT COALESCE(SUM(amount),0) FROM udhaar WHERE user_id=? AND direction='given' AND "
                      "given_on>=?", (user_id, since[:10])).fetchone()[0]
    got = c.execute("SELECT COALESCE(SUM(amount),0) FROM udhaar_payments WHERE user_id=? AND at>=?",
                    (user_id, since)).fetchone()[0]
    top = c.execute("""SELECT i.name, -SUM(m.qty) AS q, i.unit FROM stock_moves m JOIN items i ON i.id=m.item_id
                       WHERE m.user_id=? AND m.kind='sale' AND m.at>=? GROUP BY i.id ORDER BY q DESC LIMIT 3""",
                    (user_id, since)).fetchall()
    return {"sales": sales[0], "sale_entries": sales[1], "sales_without_amount": sales[2] or 0, "purchases": buys,
            "udhaar_given": given, "udhaar_collected": got, "top": [dict(t) for t in top]}


def week_card_text(card: dict[str, Any]) -> str:
    top = ", ".join(f"{t['name']} {t['q']:g} {UNIT_HI.get(t['unit'], t['unit'])}" for t in card["top"]) or "-"
    gap = card["sales"] - card["purchases"]
    lines = [
        "📊 पिछले 7 दिन का हिसाब",
        f"बिक्री: {rupees(card['sales'])} ({card['sale_entries']} एंट्री)",
        f"माल ख़रीद/बनाने का ख़र्च (जो लिखा): {rupees(card['purchases'])}",
        f"बिक्री − ख़र्च: {rupees(gap)}  (मोटा अंदाज़ा, सिर्फ़ जो दर्ज है)",
        f"उधार दिया: {rupees(card['udhaar_given'])} · उधार वसूला: {rupees(card['udhaar_collected'])}",
        f"सबसे ज़्यादा बिका: {top}",
    ]
    if card["sales_without_amount"]:
        lines.append(f"⚠️ {card['sales_without_amount']} बिक्री में रकम नहीं लिखी — अगली बार रुपये भी बोलिए।")
    return "\n".join(lines)
