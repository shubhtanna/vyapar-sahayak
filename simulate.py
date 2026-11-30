"""Run the Phase 1 flow without Telegram — for demos, testing and the case video.

    python simulate.py                      # masala maker in Deoria (default)
    python simulate.py --btype namkeen --town Gorakhpur --radius 10
"""
from __future__ import annotations

import argparse
import asyncio
import sys

from vyapar import ai, services
from vyapar.catalog import BUSINESS_TYPES
from vyapar.config import settings
from vyapar.db import DB

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--name", default="श्याम मसाला उद्योग")
    p.add_argument("--btype", default="masala", choices=list(BUSINESS_TYPES))
    p.add_argument("--products", default="हल्दी, मिर्च, धनिया पाउडर, गरम मसाला")
    p.add_argument("--town", default="Deoria")
    p.add_argument("--radius", type=int, default=10)
    p.add_argument("--db", default=":memory:")
    a = p.parse_args()

    db = DB(a.db)
    uid = 1001
    onb = {"biz_name": a.name, "btype": a.btype, "products": a.products, "town": a.town,
           "radius_km": a.radius, "capacity": "double", "buyer_types": list(BUSINESS_TYPES[a.btype].buyers)}
    print(f"AI: {'on (' + settings.llm_model + ')' if settings.ai_enabled else 'off — using templates'} | "
          f"Google Places: {'on' if settings.google_places_key else 'off — OpenStreetMap only'}\n")

    b = await services.finish_onboarding(db, uid, uid, onb)
    print(services.profile_text(b), "\n")
    print(f"Location: {b.get('lat')}, {b.get('lon')}")

    leads, note = await services.todays_leads(db, b)
    pool = db._conn.execute("SELECT COUNT(*), SUM(phone IS NOT NULL) FROM leads WHERE user_id=?", (uid,)).fetchone()
    print(f"\nLead pool: {pool[0]} businesses found, {pool[1] or 0} with a phone number. Today's note: {note}\n")
    for l in leads:
        print("-" * 60)
        print(services.lead_card(l))
    if leads:
        first = leads[0]
        pitch = await ai.write_pitch(b, first["buyer_type"], first.get("name"))
        print("\n=== Ready pitch for the first lead ===\n" + pitch)
        print("WhatsApp link:", services.whatsapp_link(first.get("phone"), pitch) or "(no mobile number)")
        db.set_status(first["id"], "order", 2500)
    print("\n=== Group post ===\n" + await ai.write_post(b, "group"))
    print("\n" + services.funnel_text(db, uid))


if __name__ == "__main__":
    asyncio.run(main())
