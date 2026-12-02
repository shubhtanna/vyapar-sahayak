"""Customer intelligence: the part no ledger app does for a B2B seller.

Why (research, Dec 2026):
  * Recordent (Jun 2026, ~1.1 lakh MSMEs): invoices take 73 days to be paid although 82.6% carry 0–30 day
    terms — the gap is collection discipline, not credit terms.
  * D&B: micro/small firms whose working-capital days improved 10% grew net sales 11%.
  * Jagriti pre-survey open answers: "customer attachment", "convert customers in off-season",
    "customers don't pay credit in time", "seasonal selling".

So from the owner's own entries we learn, per customer:
  buying cycle -> who is due to re-order today
  paying habit -> who to chase first, and how much credit is safe to give
and turn it into ONE daily call list.
"""
from __future__ import annotations

from datetime import date, datetime
from statistics import median
from typing import Any

from .config import IST
from .db import DB
from .ledger import UNIT_HI, rupees


def _today() -> date:
    return datetime.now(IST).date()


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s[:10]) if s else None


# ------------------------------------------------------------------ per-customer profile
def customer_profiles(db: DB, user_id: int) -> list[dict[str, Any]]:
    c = db._conn
    parties = {r["id"]: dict(r) for r in c.execute(
        "SELECT * FROM parties WHERE user_id=? AND kind='customer'", (user_id,))}
    if not parties:
        return []
    orders: dict[int, dict[date, float]] = {pid: {} for pid in parties}
    items: dict[int, dict[str, tuple[float, str]]] = {pid: {} for pid in parties}
    for r in c.execute("""SELECT m.party_id, m.at, m.amount, -m.qty AS q, i.name, i.unit FROM stock_moves m
                          JOIN items i ON i.id=m.item_id WHERE m.user_id=? AND m.kind='sale' AND m.party_id IS NOT NULL
                          ORDER BY m.at""", (user_id,)):
        if r["party_id"] in orders:
            day = _d(r["at"])
            orders[r["party_id"]][day] = orders[r["party_id"]].get(day, 0) + (r["amount"] or 0)
            items[r["party_id"]][r["name"]] = (r["q"], r["unit"])  # last quantity of each item
    for r in c.execute("SELECT party_id, given_on, amount FROM udhaar WHERE user_id=? AND direction='given'",
                       (user_id,)):
        if r["party_id"] in orders:  # a credit sale is an order even when no item was named
            day = _d(r["given_on"])
            orders[r["party_id"]].setdefault(day, 0)
            orders[r["party_id"]][day] = max(orders[r["party_id"]][day], r["amount"])
    # orders won through Phase 1 (🎉 ऑर्डर मिला) count too: the two bots share one memory
    by_phone = {p["phone"]: pid for pid, p in parties.items() if p.get("phone")}
    by_name = {p["name"]: pid for pid, p in parties.items()}
    for r in c.execute("SELECT name, phone, order_value, updated_at FROM leads WHERE user_id=? AND status='order'",
                       (user_id,)):
        pid = by_phone.get(r["phone"]) or by_name.get((r["name"] or "").strip())
        if pid:
            day = _d(r["updated_at"])
            orders[pid][day] = max(orders[pid].get(day, 0), r["order_value"] or 0)
    # payment habit from fully paid udhaar
    pay_days: dict[int, list[int]] = {pid: [] for pid in parties}
    on_time: dict[int, list[bool]] = {pid: [] for pid in parties}
    for r in c.execute("""SELECT u.party_id, u.given_on, u.due_on, MAX(x.at) AS paid_at FROM udhaar u
                          JOIN udhaar_payments x ON x.udhaar_id=u.id
                          WHERE u.user_id=? AND u.direction='given' AND u.status='paid' GROUP BY u.id""", (user_id,)):
        if r["party_id"] in pay_days:
            days = (_d(r["paid_at"]) - _d(r["given_on"])).days
            pay_days[r["party_id"]].append(days)
            on_time[r["party_id"]].append(_d(r["paid_at"]) <= _d(r["due_on"]))
    open_rows = {r["party_id"]: dict(r) for r in c.execute(
        """SELECT party_id, SUM(amount-paid) AS due, MIN(given_on) AS since, MIN(due_on) AS due_on FROM udhaar
           WHERE user_id=? AND direction='given' AND status='open' GROUP BY party_id""", (user_id,))}
    t = _today()
    out = []
    for pid, p in parties.items():
        days = sorted(orders[pid])
        gaps = [(b - a).days for a, b in zip(days, days[1:]) if (b - a).days > 0]
        cycle = int(median(gaps)) if gaps else None
        last = days[-1] if days else None
        o = open_rows.get(pid) or {}
        due = int(o.get("due") or 0)
        values = [v for v in orders[pid].values() if v]
        prof = {
            "party_id": pid, "name": p["name"], "phone": p["phone"],
            "orders": len(days), "last_order": last.isoformat() if last else None,
            "days_since": (t - last).days if last else None, "cycle_days": cycle,
            "avg_order": int(sum(values) / len(values)) if values else None,
            "last_items": items[pid],
            "open_due": due, "open_since_days": (t - _d(o["since"])).days if o.get("since") else 0,
            "overdue_days": max(0, (t - _d(o["due_on"])).days) if o.get("due_on") else 0,
            "paid_count": len(pay_days[pid]),
            "avg_pay_days": int(sum(pay_days[pid]) / len(pay_days[pid])) if pay_days[pid] else None,
            "on_time_rate": round(sum(on_time[pid]) / len(on_time[pid]), 2) if on_time[pid] else None,
        }
        prof["reorder_due"] = bool(cycle and prof["days_since"] is not None and prof["days_since"] >= round(cycle * 1.2))
        prof["check_in"] = bool(prof["orders"] == 1 and (prof["days_since"] or 0) >= 30)
        out.append(prof)
    return out


def reliability(p: dict[str, Any]) -> str:
    """Hindi label of how this customer pays."""
    if p["paid_count"] == 0:
        return "नया — भुगतान का इतिहास नहीं"
    if (p["on_time_rate"] or 0) >= 0.8:
        return f"भरोसेमंद — {p['paid_count']} में से ज़्यादातर समय पर, औसत {p['avg_pay_days']} दिन"
    if (p["on_time_rate"] or 0) >= 0.5:
        return f"कभी-कभी देर — औसत {p['avg_pay_days']} दिन में चुकाते हैं"
    return f"अक्सर देर — औसत {p['avg_pay_days']} दिन में चुकाते हैं"


# ------------------------------------------------------------------ credit guard
def credit_check(db: DB, user_id: int, party_name: str, new_amount: int, credit_days: int = 30) -> dict[str, Any]:
    """Before giving udhaar: is it safe? Returns level ok|new|watch|risky and a Hindi note."""
    from .ledger import norm

    prof = next((p for p in customer_profiles(db, user_id) if p["name"] == norm(party_name)), None)
    if not prof:
        return {"level": "new", "note": f"🆕 {party_name}: पहली बार उधार। शुरुआत छोटी रकम से करें और तारीख़ पक्की बताएँ।"}
    exposure = prof["open_due"] + new_amount
    hist = [prof["avg_order"] or 0]
    typical = max(hist) or new_amount
    if prof["overdue_days"] > 0:
        return {"level": "risky", "exposure": exposure,
                "note": f"⚠️ {party_name} पर पहले से {rupees(prof['open_due'])} बाकी है, {prof['overdue_days']} दिन ऊपर हो गए। "
                        f"नया उधार देने से पहले पुराना माँग लें — कुल {rupees(exposure)} हो जाएगा।"}
    if prof["avg_pay_days"] and prof["avg_pay_days"] > credit_days * 1.5:
        return {"level": "watch", "exposure": exposure,
                "note": f"🟡 {party_name} औसत {prof['avg_pay_days']} दिन में चुकाते हैं। "
                        f"सुझाव: {rupees(min(new_amount, typical))} तक, और {credit_days} दिन की तारीख़ लिखवा लें।"}
    if prof["open_due"] and exposure > 2 * typical:
        return {"level": "watch", "exposure": exposure,
                "note": f"🟡 {party_name} पर पहले से {rupees(prof['open_due'])} बाकी; अब कुल {rupees(exposure)} — "
                        f"इनके आम ऑर्डर ({rupees(typical)}) से दोगुने से ज़्यादा।"}
    return {"level": "ok", "exposure": exposure, "note": f"✅ {party_name}: {reliability(prof)}।"}


# ------------------------------------------------------------------ the daily call list
def reorder_text(biz_name: str, p: dict[str, Any]) -> str:
    if p["last_items"]:
        name, (q, unit) = next(iter(sorted(p["last_items"].items(), key=lambda x: -x[1][0])))
        what = f"{q:g} {UNIT_HI.get(unit, unit)} {name}".strip()
        return (f"नमस्ते {p['name']} जी 🙏 {biz_name} से। पिछली बार आपने {what} लिया था, लगभग {p['days_since']} दिन पहले। "
                f"क्या इस बार भी भेज दें? नया माल तैयार है।")
    return f"नमस्ते {p['name']} जी 🙏 {biz_name} से। काफ़ी दिन से आपका ऑर्डर नहीं आया — इस हफ़्ते कुछ भेज दें?"


def daily_plan(db: DB, user_id: int, limit: int = 8) -> dict[str, list[dict[str, Any]]]:
    """Who to call today: money to collect first, then customers due to re-order."""
    profs = customer_profiles(db, user_id)
    collect = [p for p in profs if p["open_due"] > 0 and p["overdue_days"] >= 0 and p["open_since_days"] >= 1]
    # rank: overdue first, then amount x age, reliable payers slightly ahead (more likely to pay when asked)
    def cscore(p):
        rel = p["on_time_rate"] if p["on_time_rate"] is not None else 0.5
        return (p["overdue_days"] > 0, p["open_due"] * (1 + p["open_since_days"] / 30) * (0.7 + 0.6 * rel))
    collect.sort(key=cscore, reverse=True)
    reorder = [p for p in profs if (p["reorder_due"] or p["check_in"]) and p["open_due"] == 0 or
               (p["reorder_due"] and p["overdue_days"] == 0)]
    reorder.sort(key=lambda p: (-(p["avg_order"] or 0), -(p["days_since"] or 0)))
    seen = {p["party_id"] for p in collect[:limit]}
    reorder = [p for p in reorder if p["party_id"] not in seen]
    return {"collect": collect[:limit], "reorder": reorder[:limit]}


def plan_text(plan: dict[str, list[dict[str, Any]]]) -> str | None:
    lines = []
    if plan["collect"]:
        lines.append("💰 पैसे माँगने हैं")
        for p in plan["collect"][:5]:
            late = f", {p['overdue_days']} दिन ऊपर" if p["overdue_days"] > 0 else ""
            lines.append(f"• {p['name']}: {rupees(p['open_due'])}{late} — {reliability(p)}")
    if plan["reorder"]:
        lines.append("\n🔁 दोबारा ऑर्डर का समय")
        for p in plan["reorder"][:5]:
            cyc = f"हर ~{p['cycle_days']} दिन लेते हैं, " if p["cycle_days"] else ""
            lines.append(f"• {p['name']}: {cyc}आख़िरी ऑर्डर {p['days_since']} दिन पहले"
                         + (f" (औसत {rupees(p['avg_order'])})" if p["avg_order"] else ""))
    return "\n".join(lines) if lines else None
