"""Phase 2 demo without Telegram: a masala maker's two weeks of hisaab, then the morning report.

    python simulate_hisaab.py
"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta

from vyapar import ledger, services
from vyapar.config import IST
from vyapar.db import DB

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SAYS = [
    ("opening", "हल्दी 60 पैकेट, मिर्च 80 पैकेट, धनिया 40 पैकेट"),
    ("entry", "रमेश को 2000 उधार 30 दिन"),
    ("entry", "Gupta ji ko 10 packet haldi udhaar becha 600 rs"),
    ("entry", "35 पैकेट हल्दी बेचा 2100 रुपये और 12 पैकेट मिर्च बिका"),
    ("entry", "aaj 20 packet dhaniya banaya"),
    ("entry", "सुरेश ने 500 वापस दिए"),
    ("entry", "शर्मा जी से 5000 उधार लिया"),
]


async def main() -> None:
    db = DB(":memory:")
    db.save_business(1, 1, {"biz_name": "श्याम मसाला उद्योग", "btype": "masala", "town": "Deoria", "lat": 26.5,
                            "lon": 83.78, "buyer_types": ["kirana"], "radius_km": 10,
                            "profile": {"upi_id": "shyam@okicici"}})
    for i, (mode, text) in enumerate(SAYS):
        entries, reader = await services.read_entries(text, opening=(mode == "opening"))
        print(f"\n🎙️ मालिक: {text}\n   ({reader}) " + "\n   ".join(ledger.describe(e) for e in entries))
        for w in ledger.apply(db, 1, entries):
            print("   " + w)
        if i == 0:  # pretend the opening stock was 10 days ago, so sales rates are realistic
            db._conn.execute("UPDATE stock_moves SET at=?",
                             ((datetime.now(IST) - timedelta(days=9)).isoformat(timespec="seconds"),))
    # make Ramesh's udhaar 35 days old so it shows as overdue
    old = (datetime.now(IST).date() - timedelta(days=35)).isoformat()
    due = (datetime.now(IST).date() - timedelta(days=5)).isoformat()
    db._conn.execute("UPDATE udhaar SET given_on=?, due_on=? WHERE party_id=(SELECT id FROM parties WHERE name='रमेश')",
                     (old, due))

    print("\n" + "=" * 60 + "\n☀️ अगली सुबह 9 बजे का मैसेज:\n")
    print(ledger.morning_report(db, 1))
    print("\n📦 स्टॉक:", ", ".join(f"{i['name']} {i['stock']:g}" for i in ledger.stock_list(db, 1)))
    r = ledger.receivables(db, 1)[0]
    print("\n📲 रमेश को याद दिलाने का मैसेज (मालिक खुद भेजेंगे):\n" +
          ledger.reminder_text("श्याम मसाला उद्योग", r["name"], r["due"], "shyam@okicici"))


if __name__ == "__main__":
    asyncio.run(main())
