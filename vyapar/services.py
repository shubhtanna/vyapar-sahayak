"""Business logic, independent of Telegram (used by the bot, the simulator and tests)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from . import ai, seasons
from .catalog import BUSINESS_TYPES, BUYERS
from .config import IST, settings
from .db import DB
from .leads import find_leads, geocode, is_mobile, normalize_phone, reverse_geocode

STATUS_HI = {
    "new": "नया", "shown": "दिखाया", "called": "बात हुई", "interested": "रुचि है",
    "order": "ऑर्डर मिला", "no": "नहीं चाहिए", "dnc": "संपर्क न करें",
}


def whatsapp_link(phone: str, text: str) -> str | None:
    """Click-to-chat link: opens WhatsApp on the OWNER's phone with the text filled in. Nothing is auto-sent."""
    if not is_mobile(phone):
        return None
    return f"https://wa.me/{phone.lstrip('+')}?text={quote(text)}"


def map_link(lat: float | None, lon: float | None, name: str | None = None, address: str | None = None) -> str:
    if lat is not None and lon is not None:
        return f"https://www.google.com/maps/search/?api=1&query={lat},{lon}"
    return f"https://www.google.com/maps/search/?api=1&query={quote(' '.join(x for x in (name, address) if x))}"


def lead_card(lead: dict[str, Any]) -> str:
    lines = [f"🏪 {lead.get('name') or 'नाम नहीं मिला (नक्शे पर देखें)'}", lead.get("reason") or ""]
    if lead.get("source") == "web":
        lines.append("🌐 इंटरनेट पर मिली जानकारी — मिलने से पहले फ़ोन करके पक्का कर लें")
    if lead.get("phone"):
        lines.append(f"📞 {lead['phone']}")
    if lead.get("address"):
        lines.append(f"📍 {lead['address']}")
    if lead.get("status") not in (None, "new", "shown"):
        lines.append(f"स्थिति: {STATUS_HI.get(lead['status'], lead['status'])}")
    return "\n".join(l for l in lines if l)


def profile_text(b: dict[str, Any]) -> str:
    prof = b.get("profile") or {}
    bt = BUSINESS_TYPES.get(b.get("btype") or "other", BUSINESS_TYPES["other"])
    buyers = ", ".join(BUYERS[x].hi for x in b.get("buyer_types", []) if x in BUYERS)
    ideas = "\n".join(f"• {i}" for i in prof.get("growth_ideas_hi", [])[:3])
    return (
        f"📒 आपका व्यापार\n{prof.get('summary_hi') or b.get('biz_name')}\n\n"
        f"काम: {bt.hi}\nमाल: {', '.join(prof.get('products', [])) or b.get('products') or '-'}\n"
        f"जगह: {b.get('town') or ('📍 आपकी भेजी लोकेशन' if b.get('lat') else '-')} ({b.get('radius_km')} किमी तक)\n"
        f"ग्राहक: {buyers}\n\n"
        f"इस हफ्ते के 3 काम:\n{ideas}"
    )


def hisaab_profile_text(b: dict[str, Any]) -> str:
    """Profile as the Hisaab bot shows it: who you are, nothing about buyers or delivery radius."""
    bt = BUSINESS_TYPES.get(b.get("btype") or "other", BUSINESS_TYPES["other"])
    return f"📒 {b.get('biz_name')}\nकाम: {bt.hi}" + (f"\nजगह: {b['town']}" if b.get("town") else "")


def needs_buyer_setup(b: dict[str, Any] | None) -> bool:
    """True for a business that signed up through the Hisaab bot and never answered the buyer questions."""
    return bool(b) and b.get("capacity") is None and b.get("lat") is None


def finish_hisaab_onboarding(db: DB, user_id: int, chat_id: int, data: dict[str, Any]) -> dict[str, Any]:
    """Phase 2 sign-up: save the business at once. No AI profile, no map search, no lead pool — the Hisaab bot
    needs none of them. Anything already saved (e.g. buyer setup from the Grahak bot) is kept."""
    from .money import start_trial

    old = db.get_business(user_id) or {}
    bt = BUSINESS_TYPES.get(data.get("btype") or "other", BUSINESS_TYPES["other"])
    merged = {**old, **{k: v for k, v in data.items() if v is not None}}
    if not merged.get("buyer_types"):
        merged["buyer_types"] = list(bt.buyers)
    merged["consent_at"] = merged.get("consent_at") or datetime.now(IST).isoformat(timespec="seconds")
    db.save_business(user_id, chat_id, merged)
    db.log(user_id, "onboarded", {"btype": merged.get("btype"), "via": "hisaab"})
    start_trial(db, user_id)
    return db.get_business(user_id)


async def resolve_location(data: dict[str, Any]) -> bool:
    if data.get("lat") is not None and data.get("lon") is not None:
        if not data.get("town"):  # location was shared: name the area so web search and the profile can use it
            data["town"] = await reverse_geocode(data["lat"], data["lon"])
        return True
    if data.get("town"):
        coords = await geocode(data["town"])
        if coords:
            data["lat"], data["lon"] = coords
            return True
    return False


async def finish_onboarding(db: DB, user_id: int, chat_id: int, data: dict[str, Any]) -> dict[str, Any]:
    """Build the AI profile, save the business, and pre-fetch the lead pool."""
    data.setdefault("radius_km", 10)
    data["consent_at"] = data.get("consent_at") or datetime.now(IST).isoformat(timespec="seconds")
    await resolve_location(data)
    data["profile"] = await ai.profile_business(data)
    data["buyer_types"] = data["profile"].get("buyer_types") or data.get("buyer_types")
    db.save_business(user_id, chat_id, data)
    db.log(user_id, "onboarded", {"btype": data.get("btype"), "town": data.get("town"), "ai": settings.ai_enabled})
    from .money import start_trial

    start_trial(db, user_id)  # survey: most owners pay only after a free trial
    return db.get_business(user_id)


async def refresh_pool(db: DB, b: dict[str, Any], radius_km: float | None = None) -> dict[str, Any]:
    if b.get("lat") is None:
        return {"added": 0, "raw_count": 0, "errors": ["no location"]}
    if not b.get("town"):  # older profiles saved from a shared location had no area name
        b["town"] = await reverse_geocode(b["lat"], b["lon"])
        if b["town"]:
            db.save_business(b["user_id"], b["chat_id"], b)
    r = radius_km or b.get("radius_km") or 10
    prof = b.get("profile") or {}
    products = ", ".join(prof.get("products") or []) or b.get("products") or ""
    res = await find_leads(b["lat"], b["lon"], r, b.get("town") or "", b.get("buyer_types") or [],
                           directory_rows=db.directory_near(b["lat"], b["lon"], r), products=products,
                           season_buyers=seasons.boosted_buyers(b.get("btype")))
    added = db.upsert_leads(b["user_id"], res["leads"])
    db.log(b["user_id"], "pool_refreshed", {"raw": res["raw_count"], "added": added, "errors": res["errors"],
                                            "counts": res.get("counts")})
    return {"added": added, "raw_count": res["raw_count"], "errors": res["errors"]}


async def todays_leads(db: DB, b: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    """Up to the daily cap of fresh leads. Returns (leads, note)."""
    from .money import leads_cap

    left = leads_cap(db, b["user_id"], settings.leads_per_day) - db.shown_today(b["user_id"])
    if left <= 0:
        return [], "cap"
    pool = db.next_new_leads(b["user_id"], left)
    if len(pool) < left:
        await refresh_pool(db, b)
        pool = db.next_new_leads(b["user_id"], left)
    if not pool:
        return [], "empty"
    db.mark_shown([l["id"] for l in pool])
    db.log(b["user_id"], "leads_shown", {"n": len(pool)})
    return [db.get_lead(l["id"]) for l in pool], "ok"


def lead_to_customer(db: DB, lead: dict[str, Any]) -> None:
    """Phase 2.1: a buyer won in Phase 1 becomes a customer in the Phase 2 books automatically."""
    from .ledger import _party

    with db.tx():
        _party(db, lead["user_id"], lead.get("name") or f"नया ग्राहक #{lead['id']}", lead.get("phone"), "customer")


def parse_shop_text(text: str) -> dict[str, Any]:
    """Manual entry, e.g. 'Gupta Kirana, 98390 12345, Salempur road'. First phone wins."""
    m = re.search(r"(?:\+?91[\s-]?)?0?[6-9]\d{4}[\s-]?\d{5}", text)
    phone = normalize_phone(m.group()) if m else None
    rest = (text[:m.start()] + text[m.end():]) if m else text
    parts = [p.strip(" ,-।") for p in re.split(r"[,\n।]", rest) if p.strip(" ,-।")]
    return {"name": parts[0][:80] if parts else None, "phone": phone,
            "address": ", ".join(parts[1:])[:120] or None, "buyer_type": None}


def shop_from_scan(scan: dict[str, Any]) -> dict[str, Any] | None:
    if not scan or not scan.get("is_business_sign"):
        return None
    phones = [p for p in (normalize_phone(x) for x in scan.get("phones", [])) if p]
    phones.sort(key=lambda p: not is_mobile(p))  # prefer a mobile number
    bt = scan.get("buyer_type")
    return {"name": (scan.get("name") or "").strip()[:80] or None, "phone": phones[0] if phones else None,
            "address": (scan.get("address") or "").strip()[:120] or None,
            "buyer_type": bt if bt in BUYERS else None}


def save_shop(db: DB, b: dict[str, Any], shop: dict[str, Any]) -> tuple[dict[str, Any] | None, bool]:
    """Add a scanned/typed shop to the shared directory AND to this owner's leads."""
    shop = dict(shop)
    if shop.get("lat") is None:
        shop["lat"], shop["lon"], shop["loc_exact"] = b.get("lat"), b.get("lon"), False
    dir_id, is_new = db.add_to_directory(shop, b["user_id"])
    bt = BUYERS.get(shop.get("buyer_type") or "")
    reach = "WhatsApp/फ़ोन उपलब्ध" if is_mobile(shop.get("phone")) else ("फ़ोन उपलब्ध" if shop.get("phone") else "फ़ोन नहीं")
    db.upsert_leads(b["user_id"], [{
        "source": "local", "source_id": f"dir/{dir_id}", "name": shop.get("name"),
        "buyer_type": shop.get("buyer_type"), "phone": shop.get("phone"), "address": shop.get("address"),
        "lat": shop.get("lat"), "lon": shop.get("lon"), "distance_km": 0.0, "score": 3.0,
        "reason": f"{bt.hi if bt else 'दुकान'} · आपने जोड़ा · {reach}"}])
    db.log(b["user_id"], "shop_added", {"new_in_directory": is_new, "has_phone": bool(shop.get("phone"))})
    lead = db._conn.execute("SELECT * FROM leads WHERE user_id=? AND source='local' AND source_id=?",
                            (b["user_id"], f"dir/{dir_id}")).fetchone()
    return (dict(lead) if lead else None), is_new


async def read_entries(text: str, opening: bool = False) -> tuple[list[dict[str, Any]], str]:
    """AI first (handles messy speech), rule parser as fallback. Returns (entries, reader)."""
    from . import entries as rules
    from .ledger import clean_entries

    rule = clean_entries(rules.parse(text, opening=opening))
    if settings.ai_enabled:
        got = await ai.parse_entries(text, opening=opening)
        if got is not None:
            got = clean_entries(got)
            if got or not rule:
                return got, "ai"
    return rule, "rules"


def funnel_text(db: DB, user_id: int) -> str:
    week_ago = (datetime.now(IST) - timedelta(days=7)).isoformat(timespec="seconds")
    w, a = db.funnel(user_id, week_ago), db.funnel(user_id)

    def block(f: dict[str, int]) -> str:
        return (f"दिखाए गए ग्राहक: {f['shown']}\nबात हुई: {f['talked']}\nरुचि दिखाई: {f['interested'] + f['order']}\n"
                f"ऑर्डर मिले: {f['order']} (₹{f['order_value']:,})")

    return f"📈 पिछले 7 दिन\n{block(w)}\n\n📊 शुरू से अब तक\n{block(a)}"
