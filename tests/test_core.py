import asyncio

import pytest

from vyapar import ai, services
from vyapar.catalog import BUSINESS_TYPES, BUYERS, buyers_for
from vyapar.db import DB
from vyapar.leads import (build_overpass_query, haversine_km, is_mobile, normalize_phone, parse_overpass,
                          score_leads)

DEORIA = (26.5024, 83.7791)

OVERPASS_FIXTURE = {"elements": [
    {"type": "node", "id": 1, "lat": 26.505, "lon": 83.780,
     "tags": {"shop": "convenience", "name": "Gupta Kirana", "phone": "+91 98390 12345"}},
    {"type": "way", "id": 2, "center": {"lat": 26.51, "lon": 83.79},
     "tags": {"amenity": "restaurant", "name": "Highway Dhaba", "contact:phone": "05568-222333"}},
    {"type": "node", "id": 3, "lat": 26.50, "lon": 83.77, "tags": {"shop": "convenience"}},  # no name, no phone
    {"type": "node", "id": 4, "lat": 26.50, "lon": 83.77, "tags": {"amenity": "bank", "name": "SBI"}},  # not a buyer
    {"type": "node", "id": 5, "lat": 27.50, "lon": 84.50,
     "tags": {"shop": "convenience", "name": "Far Away Store"}},  # outside radius
    {"type": "node", "id": 6, "lat": 26.5051, "lon": 83.7801,
     "tags": {"shop": "supermarket", "name": "Gupta Kirana dup", "phone": "9839012345"}},  # duplicate phone
]}


def test_catalog_consistent():
    for bt in BUSINESS_TYPES.values():
        assert all(b in BUYERS for b in bt.buyers), bt.id
    assert buyers_for("masala")[0].id == "kirana"


@pytest.mark.parametrize("raw,expected", [
    ("+91 98390 12345", "+919839012345"), ("09839012345", "+919839012345"), ("9839012345; 9415000000", "+919839012345"),
    ("05568-222333", "+915568222333"), ("123", None), (None, None)])
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


def test_is_mobile():
    assert is_mobile("+919839012345")
    assert not is_mobile("+915568222333")  # landline
    assert not is_mobile(None)


def test_overpass_query_and_parse():
    buyers = buyers_for("masala")
    q = build_overpass_query(*DEORIA, 10, buyers)
    assert 'nwr["shop"~"^(convenience|supermarket|general|grocery|variety_store|wholesale)$"](around:10000,26.5024,83.7791);' in q
    parsed = parse_overpass(OVERPASS_FIXTURE, buyers)
    ids = {p["source_id"] for p in parsed}
    assert "node/4" not in ids  # bank is not a buyer
    assert {"node/1", "way/2", "node/3", "node/5", "node/6"} <= ids


def test_scoring_dedupes_filters_and_ranks():
    parsed = parse_overpass(OVERPASS_FIXTURE, buyers_for("masala"))
    ranked = score_leads(parsed, *DEORIA, 10, list(BUSINESS_TYPES["masala"].buyers))
    names = [r["name"] for r in ranked]
    assert "Far Away Store" not in names
    assert names.count("Gupta Kirana") + names.count("Gupta Kirana dup") == 1
    assert ranked[0]["name"] == "Gupta Kirana"  # named kirana with a mobile, close by
    assert ranked[-1]["name"] is None  # unnamed, no phone goes last
    assert all(r["distance_km"] <= 10.5 for r in ranked)


def test_haversine():
    assert 40 < haversine_km(26.5024, 83.7791, 26.7606, 83.3732) < 60  # Deoria-Gorakhpur ~50 km
    assert haversine_km(*DEORIA, *DEORIA) == 0


def test_whatsapp_link_only_for_mobiles():
    assert services.whatsapp_link("+919839012345", "नमस्ते जी").startswith("https://wa.me/919839012345?text=")
    assert services.whatsapp_link("+915568222333", "x") is None


def test_db_flow_and_daily_cap(monkeypatch):
    db = DB(":memory:")
    db.save_business(1, 1, {"biz_name": "Test", "btype": "masala", "town": "Deoria", "lat": DEORIA[0],
                            "lon": DEORIA[1], "buyer_types": ["kirana"], "radius_km": 10, "profile": {}})
    leads = [{"source": "osm", "source_id": f"n/{i}", "name": f"Shop {i}", "buyer_type": "kirana",
              "phone": f"+91980000000{i}", "lat": 26.5, "lon": 83.78, "distance_km": 1.0, "score": 2 - i / 10,
              "reason": "r"} for i in range(8)]
    assert db.upsert_leads(1, leads) == 8
    assert db.upsert_leads(1, leads) == 0  # idempotent

    async def no_refresh(*a, **k):
        return {"added": 0}
    monkeypatch.setattr(services, "refresh_pool", no_refresh)
    b = db.get_business(1)
    got, note = asyncio.run(services.todays_leads(db, b))
    assert note == "ok" and len(got) == 5
    got2, note2 = asyncio.run(services.todays_leads(db, b))
    assert note2 == "cap" and got2 == []

    db.set_status(got[0]["id"], "dnc")
    db.set_status(got[1]["id"], "order", 2500)
    f = db.funnel(1)
    assert f["order"] == 1 and f["order_value"] == 2500 and f["dnc"] == 1 and f["shown"] == 5
    db.delete_user(1)
    assert db.get_business(1) is None


def test_ai_fallbacks_without_key():
    b = {"biz_name": "श्याम मसाला", "btype": "masala", "products": "हल्दी, मिर्च", "town": "Deoria",
         "radius_km": 10, "buyer_types": ["kirana", "dhaba"]}
    prof = asyncio.run(ai.profile_business(b)) if not ai.settings.ai_enabled else ai.template_profile(b)
    assert prof["buyer_types"][:2] == ["kirana", "dhaba"] and prof["products"] == ["हल्दी", "मिर्च"]
    b["profile"] = prof
    pitch = ai.template_pitch(b, "kirana", "Gupta Kirana")
    assert "Gupta Kirana" in pitch and "दोबारा मैसेज नहीं" in pitch
    for kind in ("group", "google", "indiamart", "festival"):
        assert "हल्दी" in ai.template_post(b, kind)


@pytest.mark.parametrize("text,name,phone", [
    ("Gupta Kirana, 98390 12345, Salempur road", "Gupta Kirana", "+919839012345"),
    ("शर्मा होटल\n+91-9415012345\nस्टेशन रोड", "शर्मा होटल", "+919415012345"),
    ("Verma Dhaba", "Verma Dhaba", None)])
def test_parse_shop_text(text, name, phone):
    s = services.parse_shop_text(text)
    assert s["name"] == name and s["phone"] == phone


def test_shop_from_scan_prefers_mobile_and_rejects_non_signs():
    scan = {"is_business_sign": True, "name": "Laxmi Sweets", "phones": ["05568-222333", "9415012345"],
            "buyer_type": "sweets", "address": "Station Road"}
    s = services.shop_from_scan(scan)
    assert s["phone"] == "+919415012345" and s["buyer_type"] == "sweets"
    assert services.shop_from_scan({**scan, "is_business_sign": False}) is None
    assert services.shop_from_scan({**scan, "buyer_type": "unknown"})["buyer_type"] is None


def test_scanned_shop_joins_shared_directory_and_other_owners_leads():
    db = DB(":memory:")
    base = {"btype": "masala", "town": "Deoria", "lat": DEORIA[0], "lon": DEORIA[1],
            "buyer_types": ["kirana", "sweets"], "radius_km": 10, "profile": {}}
    db.save_business(1, 1, {**base, "biz_name": "A"})
    db.save_business(2, 2, {**base, "biz_name": "B"})
    lead, new = services.save_shop(db, db.get_business(1), {"name": "Laxmi Sweets", "phone": "+919415012345",
                                                            "buyer_type": "sweets"})
    assert new and lead["user_id"] == 1 and lead["source"] == "local"
    _, again = services.save_shop(db, db.get_business(1), {"name": "Laxmi", "phone": "+919415012345",
                                                          "buyer_type": "sweets"})
    assert not again and db.directory_count() == 1
    # Owner 2 never scanned it, but finds it through the shared directory
    from vyapar.leads import score_leads, search_directory
    rows = search_directory(db.directory_near(*DEORIA, 10), ["kirana", "sweets"])
    ranked = score_leads(rows, *DEORIA, 10, ["kirana", "sweets"])
    assert ranked and ranked[0]["name"] == "Laxmi Sweets" and ranked[0]["source"] == "local"


def test_web_leads_without_coordinates_are_kept_and_deduped():
    osm = {"source": "osm", "source_id": "n/1", "name": "Momentz", "buyer_type": "gift", "phone": "+919818683000",
           "address": None, "lat": 26.505, "lon": 83.78}
    web_dup = {"source": "web", "source_id": "w1", "name": "Momentz", "buyer_type": "gift",
               "phone": "+919818683000", "address": "Sector 20", "lat": None, "lon": None}
    web_new = {"source": "web", "source_id": "w2", "name": "Gupta Garments", "buyer_type": "clothes",
               "phone": "+919811530016", "address": "Sector 20", "lat": None, "lon": None}
    ranked = score_leads([web_dup, web_new, osm], *DEORIA, 10, ["gift", "clothes"])
    assert [(r["source"], r["name"]) for r in ranked] == [("osm", "Momentz"), ("web", "Gupta Garments")]
    assert ranked[1]["distance_km"] is None and "इंटरनेट" in ranked[1]["reason"]
    assert "इंटरनेट पर मिली" in services.lead_card(ranked[1])
    assert "Gupta%20Garments" in services.map_link(None, None, "Gupta Garments", "Sector 20")
