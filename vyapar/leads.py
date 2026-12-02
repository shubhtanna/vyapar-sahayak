"""Find likely buyers near a business from PUBLIC business listings.

Sources (both official, no page scraping):
  * OpenStreetMap via the Overpass API — free, open data (ODbL). Coverage in small
    towns can be thin and phones are often missing.
  * Google Places API (New) Text Search — paid, needs GOOGLE_PLACES_API_KEY. Better
    coverage and phone numbers. Used only when a key is configured.

Only business listings are used (shops, dhabas, hotels...), never private people.
"""
from __future__ import annotations

import logging
import math
import re
from typing import Any, Iterable

import httpx

from .catalog import BUYERS, BuyerType
from .config import settings

log = logging.getLogger(__name__)

OVERPASS_URLS = [  # public mirrors; tried in order because the main server often returns 502/504
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
PLACES_URL = "https://places.googleapis.com/v1/places:searchText"

# Approximate district HQ coordinates — fallback when online geocoding fails.
KNOWN_TOWNS = {
    "deoria": (26.5024, 83.7791), "देवरिया": (26.5024, 83.7791),
    "gorakhpur": (26.7606, 83.3732), "गोरखपुर": (26.7606, 83.3732),
    "kushinagar": (26.9045, 83.9817), "padrauna": (26.9045, 83.9817), "कुशीनगर": (26.9045, 83.9817),
    "maharajganj": (27.1316, 83.5617), "महराजगंज": (27.1316, 83.5617),
    "basti": (26.8009, 82.7369), "बस्ती": (26.8009, 82.7369),
    "mau": (25.9417, 83.5611), "मऊ": (25.9417, 83.5611),
    "ballia": (25.7584, 84.1487), "बलिया": (25.7584, 84.1487),
    "azamgarh": (26.0686, 83.1840), "आजमगढ़": (26.0686, 83.1840),
}


# ---------------------------------------------------------------- geo helpers
def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


async def geocode(town: str, client: httpx.AsyncClient | None = None) -> tuple[float, float] | None:
    key = town.strip().lower()
    for name, coords in KNOWN_TOWNS.items():
        if name in key:
            return coords
    own = client is None
    client = client or httpx.AsyncClient(timeout=15)
    try:
        r = await client.get(NOMINATIM_URL, params={"q": f"{town}, Uttar Pradesh, India", "format": "json", "limit": 1},
                             headers={"User-Agent": settings.http_user_agent})
        r.raise_for_status()
        data = r.json()
        if data:
            return float(data[0]["lat"]), float(data[0]["lon"])
    except Exception as e:  # network or service problem: caller falls back
        log.warning("geocode failed for %r: %s", town, e)
    finally:
        if own:
            await client.aclose()
    return None


# ---------------------------------------------------------------- phones
def normalize_phone(raw: str | None) -> str | None:
    """Return a clean +91 number, or None. Takes the first of several numbers."""
    if not raw:
        return None
    first = re.split(r"[;,/]", raw)[0]
    digits = re.sub(r"\D", "", first)
    if digits.startswith("0091"):
        digits = digits[4:]
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        return "+91" + digits
    return None


def is_mobile(phone: str | None) -> bool:
    """Indian mobile numbers start with 6-9 (landlines can't receive WhatsApp)."""
    return bool(phone) and len(phone) == 13 and phone[3] in "6789"


# ---------------------------------------------------------------- OpenStreetMap
def build_overpass_query(lat: float, lon: float, radius_km: float, buyers: Iterable[BuyerType]) -> str:
    """One clause per tag key (regex over values) — far lighter than one clause per value, so dense
    cities don't time out. Results are capped at 300."""
    r = int(radius_km * 1000)
    by_key: dict[str, list[str]] = {}
    for b in buyers:
        for k, v in b.osm:
            if v not in by_key.setdefault(k, []):
                by_key[k].append(v)
    parts = [f'  nwr["{k}"~"^({"|".join(vs)})$"](around:{r},{lat},{lon});' for k, vs in by_key.items()]
    return "[out:json][timeout:20];\n(\n" + "\n".join(parts) + "\n);\nout center tags 300;"


def match_buyer(tags: dict[str, str], buyers: list[BuyerType]) -> BuyerType | None:
    for b in buyers:
        if any(tags.get(k) == v for k, v in b.osm):
            return b
    return None


def parse_overpass(data: dict[str, Any], buyers: list[BuyerType]) -> list[dict[str, Any]]:
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        b = match_buyer(tags, buyers)
        if not b:
            continue
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None or lon is None:
            continue
        phone_raw = tags.get("phone") or tags.get("contact:phone") or tags.get("contact:mobile") or tags.get("mobile")
        addr = tags.get("addr:full") or ", ".join(
            x for x in (tags.get("addr:street"), tags.get("addr:place") or tags.get("addr:suburb"),
                        tags.get("addr:city")) if x)
        out.append({
            "source": "osm", "source_id": f'{el.get("type")}/{el.get("id")}',
            "name": tags.get("name") or tags.get("name:hi") or tags.get("name:en"),
            "buyer_type": b.id, "phone": normalize_phone(phone_raw), "address": addr or None,
            "lat": float(lat), "lon": float(lon),
        })
    return out


async def search_osm(lat: float, lon: float, radius_km: float, buyers: list[BuyerType],
                     client: httpx.AsyncClient) -> list[dict[str, Any]]:
    """Ask all mirrors at once; the first good answer wins (the public servers are often slow or down)."""
    import asyncio

    q = build_overpass_query(lat, lon, radius_km, buyers)

    async def one(url: str) -> list[dict[str, Any]]:
        r = await client.post(url, data={"data": q}, headers={"User-Agent": settings.http_user_agent},
                              timeout=30)
        r.raise_for_status()
        return parse_overpass(r.json(), buyers)

    tasks = [asyncio.create_task(one(u)) for u in OVERPASS_URLS]
    errors = []
    try:
        for fut in asyncio.as_completed(tasks):
            try:
                return await fut
            except Exception as e:
                errors.append(f"{type(e).__name__}: {e}")
        raise RuntimeError("all Overpass mirrors failed: " + "; ".join(errors))
    finally:
        for t in tasks:
            t.cancel()


async def reverse_geocode(lat: float, lon: float) -> str | None:
    """'Sector 21, Gurugram' from coordinates (OpenStreetMap Nominatim)."""
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.get("https://nominatim.openstreetmap.org/reverse",
                            params={"lat": lat, "lon": lon, "format": "json", "zoom": 14, "accept-language": "en"},
                            headers={"User-Agent": settings.http_user_agent})
            r.raise_for_status()
            a = r.json().get("address", {})
    except Exception as e:
        log.warning("reverse geocode failed: %s", e)
        return None
    local = a.get("suburb") or a.get("neighbourhood") or a.get("village") or a.get("town")
    city = a.get("city") or a.get("town") or a.get("county") or a.get("state_district")
    parts = [p for p in (local, city) if p]
    return ", ".join(dict.fromkeys(parts)) or None


async def search_web(area: str, buyer_ids: list[str], products: str) -> list[dict[str, Any]]:
    """Public business listings found by the AI's web search (needs the OpenAI key)."""
    import hashlib

    from . import ai

    found = await ai.find_businesses_web(area, buyer_ids, products)
    out = []
    for b in found:
        phone = normalize_phone(b.get("phone"))
        key = phone or f"{b['name'].strip().lower()}|{(b.get('address') or '').strip().lower()}"
        out.append({"source": "web", "source_id": hashlib.sha1(key.encode()).hexdigest()[:16],
                    "name": b["name"].strip()[:80], "buyer_type": b["buyer_type"], "phone": phone,
                    "address": (b.get("address") or "").strip()[:120] or None, "lat": None, "lon": None,
                    "url": b.get("source_url")})
    return out


def search_directory(directory_rows: list[dict[str, Any]], buyer_ids: list[str]) -> list[dict[str, Any]]:
    """Shops added by owners/Sakhis (signboard scans) — the local data no map has."""
    return [{**r, "source": "local", "source_id": f"dir/{r['id']}"} for r in directory_rows
            if r.get("buyer_type") in buyer_ids]


# ---------------------------------------------------------------- Google Places
async def search_google(lat: float, lon: float, radius_km: float, town: str, buyers: list[BuyerType],
                        client: httpx.AsyncClient) -> list[dict[str, Any]]:
    if not settings.google_places_key:
        return []
    out = []
    headers = {
        "X-Goog-Api-Key": settings.google_places_key,
        "X-Goog-FieldMask": "places.id,places.displayName,places.formattedAddress,places.location,"
                            "places.nationalPhoneNumber,places.businessStatus",
    }
    for b in buyers:
        body = {
            "textQuery": f"{b.google_query} in {town}" if town else b.google_query,
            "maxResultCount": 20,
            "locationBias": {"circle": {"center": {"latitude": lat, "longitude": lon},
                                        "radius": min(radius_km * 1000, 50000.0)}},
        }
        try:
            r = await client.post(PLACES_URL, json=body, headers=headers)
            r.raise_for_status()
        except Exception as e:
            log.warning("Google Places failed for %s: %s", b.id, e)
            continue
        for p in r.json().get("places", []):
            if p.get("businessStatus") not in (None, "OPERATIONAL"):
                continue
            loc = p.get("location", {})
            out.append({
                "source": "google", "source_id": p["id"],
                "name": p.get("displayName", {}).get("text"), "buyer_type": b.id,
                "phone": normalize_phone(p.get("nationalPhoneNumber")), "address": p.get("formattedAddress"),
                "lat": loc.get("latitude"), "lon": loc.get("longitude"),
            })
    return out


# ---------------------------------------------------------------- ranking
def score_leads(raw: list[dict[str, Any]], lat: float, lon: float, radius_km: float,
                buyer_order: list[str], season_buyers: set[str] | None = None) -> list[dict[str, Any]]:
    """Distance, buyer priority, reachability and season decide the order. Removes duplicates."""
    season_buyers = season_buyers or set()
    seen: set[str] = set()
    out = []
    # map/directory entries first, so a web result for the same phone is the one dropped
    for l in sorted(raw, key=lambda x: x.get("source") == "web"):
        web = l.get("lat") is None or l.get("lon") is None
        if web and l.get("source") != "web":
            continue
        d = None if web else haversine_km(lat, lon, l["lat"], l["lon"])
        if d is not None and d > radius_km * 1.05:
            continue
        name_key = (l.get("name") or "").strip().lower()
        key = l["phone"] or (f"{name_key}@{round(l['lat'], 3)},{round(l['lon'], 3)}" if not web
                             else f"{name_key}|{(l.get('address') or '').lower()}")
        if key in seen or (web and name_key and name_key in seen):
            continue
        seen.add(key)
        if name_key:
            seen.add(name_key)
        rank = buyer_order.index(l["buyer_type"]) if l["buyer_type"] in buyer_order else len(buyer_order)
        score = (1.0 - 0.15 * rank) + (0.6 if is_mobile(l["phone"]) else 0.3 if l["phone"] else 0.0)
        score += 0.2 if l.get("name") else -0.3
        score += 0.3 if l["source"] == "local" else 0.0  # seen on the ground by a real person
        score += 0.5 * max(0.0, 1 - d / max(radius_km, 1)) if d is not None else 0.2
        in_season = l["buyer_type"] in season_buyers
        score += 0.35 if in_season else 0.0  # buyers who buy more this month go first
        b = BUYERS.get(l["buyer_type"])
        reach = "WhatsApp/फ़ोन उपलब्ध" if is_mobile(l["phone"]) else ("फ़ोन उपलब्ध" if l["phone"] else "फ़ोन नहीं - जाकर मिलें")
        where = f"{d:.1f} किमी" if d is not None else "इंटरनेट लिस्टिंग (दूरी देखें)"
        out.append({**l, "distance_km": round(d, 1) if d is not None else None, "score": round(score, 3),
                    "reason": f"{b.hi if b else l['buyer_type']} · {where} · {reach}"
                              + (" · 🗓️ इस मौसम में ज़्यादा ख़रीद" if in_season else "")})
    out.sort(key=lambda x: (-x["score"], x["distance_km"] if x["distance_km"] is not None else 999))
    return out


async def find_leads(lat: float, lon: float, radius_km: float, town: str, buyer_ids: list[str],
                     directory_rows: list[dict[str, Any]] | None = None, products: str = "",
                     use_web: bool = True, season_buyers: set[str] | None = None) -> dict[str, Any]:
    """Map (OpenStreetMap), Google Places (if key), shared directory and web search (if OpenAI key), in parallel."""
    import asyncio

    buyers = [BUYERS[b] for b in buyer_ids if b in BUYERS]
    raw: list[dict[str, Any]] = search_directory(directory_rows or [], buyer_ids)
    errors: list[str] = []
    counts: dict[str, int] = {"local": len(raw)}
    async with httpx.AsyncClient(timeout=40) as client:
        jobs = {"osm": search_osm(lat, lon, radius_km, buyers, client),
                "google": search_google(lat, lon, radius_km, town, buyers, client)}
        if use_web and town:
            jobs["web"] = search_web(town, buyer_ids, products)
        results = await asyncio.gather(*jobs.values(), return_exceptions=True)
    for name, res in zip(jobs, results):
        if isinstance(res, Exception):
            errors.append(f"{name}: {res}")
            log.warning("%s search failed: %s", name, res)
            counts[name] = 0
        else:
            raw += res
            counts[name] = len(res)
    log.info("lead sources: %s", counts)
    return {"leads": score_leads(raw, lat, lon, radius_km, buyer_ids, season_buyers), "raw_count": len(raw),
            "errors": errors,
            "counts": counts}
