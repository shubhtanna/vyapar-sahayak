"""AI helpers: understand a business, write pitches and posts, answer growth questions.

Every function has a template fallback, so the bot keeps working with no API key,
when the API is down, or when a reply fails validation.
Privacy: owners' phone numbers and buyers' numbers are never sent to the AI.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from .catalog import BUSINESS_TYPES, BUYERS
from .config import settings

log = logging.getLogger(__name__)

_client = None


def _get_client():
    """OpenAI by default (LLM_PROVIDER=openai). Set LLM_PROVIDER=anthropic to use Claude instead."""
    global _client
    if _client is None and settings.ai_enabled:
        if settings.llm_provider == "openai":
            from openai import AsyncOpenAI

            _client = AsyncOpenAI(api_key=settings.openai_key, timeout=40.0, max_retries=1)
        else:
            import anthropic

            _client = anthropic.AsyncAnthropic(api_key=settings.anthropic_key, timeout=45.0, max_retries=1)
    return _client


def _image_part(image_b64: str, media_type: str) -> dict[str, Any]:
    if settings.llm_provider == "openai":
        return {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{image_b64}"}}
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": image_b64}}


async def _call(content: str | list[dict[str, Any]], max_tokens: int = 1200,
                schema: dict | None = None, schema_name: str = "result", fast: bool = False) -> str | None:
    """One request to the configured model. Returns the text (JSON text when a schema is given), or None.
    fast=True: minimal reasoning (~2.5 s vs ~6 s). Used only for signboards: on hisaab it dropped accuracy
    from 22/24 to 19/24 and misread a diary page in our live test, so hisaab keeps the normal setting."""
    client = _get_client()
    if client is None:
        return None
    try:
        if settings.llm_provider == "openai":
            kwargs: dict[str, Any] = {}
            if schema:
                kwargs["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": schema_name, "schema": schema, "strict": True}}
            if settings.openai_reasoning_effort:
                kwargs["reasoning_effort"] = "minimal" if fast else settings.openai_reasoning_effort
            resp = await client.chat.completions.create(
                model=settings.llm_model,
                messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
                # reasoning models spend part of this budget thinking, so leave headroom
                max_completion_tokens=max_tokens + 6000, **kwargs)
            choice = resp.choices[0]
            if choice.finish_reason == "length" or getattr(choice.message, "refusal", None):
                log.warning("AI finish_reason=%s refusal=%s", choice.finish_reason, getattr(choice.message, "refusal", None))
                return None
            return (choice.message.content or "").strip() or None
        output_config: dict[str, Any] = {"effort": "low"}
        if schema:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        resp = await client.messages.create(
            model=settings.llm_model, max_tokens=max_tokens, system=SYSTEM,
            messages=[{"role": "user", "content": content}], output_config=output_config)
        if resp.stop_reason in ("refusal", "max_tokens"):
            log.warning("AI stop_reason=%s", resp.stop_reason)
            return None
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip() or None
    except Exception as e:
        log.warning("AI call failed (%s): %s", settings.llm_provider, e)
        return None


SYSTEM = (
    "You are Vyapar Sahayak, a friendly business helper for very small businesses in eastern Uttar Pradesh "
    "(Deoria, Gorakhpur, Kushinagar). Write in simple, warm, respectful Hindi (Devanagari), the way a helpful "
    "local person speaks; English words that shopkeepers use daily (order, rate, delivery, sample) are fine. "
    "Be short and practical. Never invent facts, prices, certifications or customer names. Never promise income. "
    "Never suggest spam, bulk messaging, fake reviews or misleading claims."
)


async def _ask(prompt: str, max_tokens: int = 1200, schema: dict | None = None) -> str | None:
    return await _call(prompt, max_tokens=max_tokens, schema=schema)


# ------------------------------------------------------------------ profiler
PROFILE_SCHEMA = {
    "type": "object",
    "properties": {
        "summary_hi": {"type": "string"},
        "products": {"type": "array", "items": {"type": "string"}},
        "buyer_types": {"type": "array", "items": {"type": "string", "enum": list(BUYERS)}},
        "selling_points_hi": {"type": "array", "items": {"type": "string"}},
        "growth_ideas_hi": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary_hi", "products", "buyer_types", "selling_points_hi", "growth_ideas_hi"],
    "additionalProperties": False,
}


def template_profile(b: dict[str, Any]) -> dict[str, Any]:
    bt = BUSINESS_TYPES.get(b.get("btype") or "other", BUSINESS_TYPES["other"])
    products = [p.strip() for p in (b.get("products") or bt.example_products).replace("।", ",").split(",") if p.strip()]
    buyers = b.get("buyer_types") or list(bt.buyers)
    names = ", ".join(BUYERS[x].hi for x in buyers[:3] if x in BUYERS)
    return {
        "summary_hi": f"{b.get('biz_name') or 'आपका व्यापार'}: {bt.hi}, {b.get('town') or ''}। "
                      f"मुख्य ग्राहक: {names}। {b.get('radius_km') or 10} किमी तक डिलीवरी।",
        "products": products[:8],
        "buyer_types": buyers,
        "selling_points_hi": ["लोकल माल, ताज़ा सप्लाई", "छोटा ऑर्डर भी", "समय पर डिलीवरी"],
        "growth_ideas_hi": [
            "Google पर अपनी दुकान/यूनिट मुफ़्त में लिस्ट करें (Google Business Profile)",
            "हर हफ्ते 5 नई दुकानों को सैंपल दें और 3 दिन बाद फ़ोन करें",
            "पुराने ग्राहकों से पूछें: आपके जैसे और कौन दुकानदार माल ले सकते हैं?",
        ],
    }


async def profile_business(b: dict[str, Any]) -> dict[str, Any]:
    base = template_profile(b)
    bt = BUSINESS_TYPES.get(b.get("btype") or "other", BUSINESS_TYPES["other"])
    prompt = (
        "Understand this small business from the owner's onboarding answers and return JSON.\n"
        f"Business name: {b.get('biz_name')}\nType: {bt.hi}\nProducts (owner's words): {b.get('products')}\n"
        f"Town: {b.get('town')}\nDelivers up to: {b.get('radius_km')} km\nSpare capacity: {b.get('capacity')}\n"
        f"Buyers the owner selected: {b.get('buyer_types')}\n"
        f"Allowed buyer_types ids: {', '.join(f'{k} ({v.hi})' for k, v in BUYERS.items())}\n"
        "Rules: buyer_types = the owner's selections first, then at most 2 more ids that clearly also buy such "
        "products locally, most likely first. products = clean short Hindi names. selling_points_hi = 3 short "
        "honest points drawn only from the answers (no invented quality claims). growth_ideas_hi = 3 concrete "
        "actions this owner can do this week without paying for ads. summary_hi = 1-2 sentences."
    )
    text = await _ask(prompt, schema=PROFILE_SCHEMA)
    if not text:
        return base
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return base
    owner_first = [x for x in (b.get("buyer_types") or []) if x in BUYERS]
    extra = [x for x in data.get("buyer_types", []) if x in BUYERS and x not in owner_first]
    data["buyer_types"] = (owner_first + extra)[:7] or base["buyer_types"]
    for k in ("products", "selling_points_hi", "growth_ideas_hi"):
        data[k] = [s for s in data.get(k, []) if isinstance(s, str) and s.strip()][:8] or base[k]
    return data


# ------------------------------------------------------------------ pitch messages
def template_pitch(b: dict[str, Any], buyer_type: str, lead_name: str | None) -> str:
    prof = b.get("profile") or {}
    products = ", ".join((prof.get("products") or [b.get("products") or "हमारा माल"])[:3])
    hint = BUYERS[buyer_type].pitch_hint if buyer_type in BUYERS else ""
    greet = f"नमस्ते {lead_name} जी," if lead_name else "नमस्ते जी,"
    return (
        f"{greet}\nमैं {b.get('biz_name') or 'हम'} ({b.get('town') or 'आपके पास'}) से बात कर रहा/रही हूँ। "
        f"हम {products} बनाते/सप्लाई करते हैं। आपके यहाँ के लिए {hint}।\n"
        f"क्या मैं एक बार सैंपल और रेट लेकर आ सकता/सकती हूँ? "
        f"अगर अभी ज़रूरत नहीं है तो बता दीजिए, दोबारा मैसेज नहीं करेंगे। धन्यवाद 🙏"
    )


async def write_pitch(b: dict[str, Any], buyer_type: str, lead_name: str | None) -> str:
    prof = b.get("profile") or {}
    buyer = BUYERS.get(buyer_type)
    prompt = (
        "Write ONE short WhatsApp message (max 70 words, Hindi) that this small business owner will send "
        "personally to a nearby business that might buy from them.\n"
        f"Seller: {b.get('biz_name')}, {b.get('town')}. Products: {', '.join(prof.get('products', [])) or b.get('products')}\n"
        f"Honest selling points: {'; '.join(prof.get('selling_points_hi', []))}\n"
        f"Buyer type: {buyer.hi if buyer else buyer_type}. What this buyer cares about: {buyer.pitch_hint if buyer else ''}\n"
        f"Buyer's shop name (may be empty): {lead_name or ''}\n"
        "Must: greet politely, say who the seller is, one reason it helps this buyer, offer a free sample visit, "
        "and end with an easy opt-out line saying we won't message again if not needed. No prices, no emojis "
        "except one 🙏 at the end, no claims not given above. Output only the message."
    )
    text = await _ask(prompt, max_tokens=500)
    if not text or len(text) > 900:
        return template_pitch(b, buyer_type, lead_name)
    return text


# ------------------------------------------------------------------ posts / listings
POST_KINDS = {
    "group": "a post for a local WhatsApp or Facebook business/traders group (the owner posts it personally)",
    "google": "a Google Business Profile description (max 600 characters) in Hindi with a short English line at the end",
    "indiamart": "an IndiaMART / B2B listing: product title line, 4 bullet details, minimum order line",
    "festival": "a short seasonal offer message for existing customers ahead of the next festival or wedding season",
}


def template_post(b: dict[str, Any], kind: str) -> str:
    prof = b.get("profile") or {}
    products = ", ".join((prof.get("products") or [b.get("products") or "हमारा माल"])[:5])
    town = b.get("town") or ""
    name = b.get("biz_name") or "हमारा व्यापार"
    if kind == "google":
        return (f"{name} — {town}। हम {products} बनाते और सप्लाई करते हैं। दुकानों, ढाबों और होटलों के लिए "
                f"नियमित सप्लाई, छोटा ऑर्डर भी। {b.get('radius_km') or 10} किमी तक डिलीवरी।\n"
                f"Local supplier of {products} in {town}.")
    if kind == "indiamart":
        return (f"{products} — {name}, {town}\n• लोकल बना माल\n• दुकान/होटल के लिए नियमित सप्लाई\n"
                f"• {b.get('radius_km') or 10} किमी तक डिलीवरी\n• सैंपल उपलब्ध\nन्यूनतम ऑर्डर: बात करके तय करें")
    if kind == "festival":
        return (f"नमस्ते! त्योहार/शादी के सीज़न के लिए {products} का ऑर्डर पहले से बुक कर लीजिए, "
                f"ताकि समय पर पक्की सप्लाई मिले। — {name}, {town}")
    return (f"🙏 नमस्ते व्यापारी भाइयों-बहनों,\n{name} ({town}) से {products} की सप्लाई उपलब्ध है। "
            f"दुकान, ढाबा, होटल के लिए नियमित माल, छोटा ऑर्डर भी। सैंपल के लिए मैसेज करें।")


async def write_post(b: dict[str, Any], kind: str) -> str:
    prof = b.get("profile") or {}
    prompt = (
        f"Write {POST_KINDS.get(kind, POST_KINDS['group'])} for this business.\n"
        f"Business: {b.get('biz_name')}, {b.get('town')}. Products: {', '.join(prof.get('products', [])) or b.get('products')}\n"
        f"Honest selling points: {'; '.join(prof.get('selling_points_hi', []))}\n"
        f"Delivery radius: {b.get('radius_km')} km.\n"
        "Simple Hindi. Do not invent prices, discounts, awards, certifications or customer names. "
        "Do not include any phone number (the owner adds their own). Output only the text."
    )
    text = await _ask(prompt, max_tokens=700)
    return text if text and len(text) < 1500 else template_post(b, kind)


# ------------------------------------------------------------------ signboard scan
SIGNBOARD_SCHEMA = {
    "type": "object",
    "properties": {
        "is_business_sign": {"type": "boolean"},
        "name": {"type": "string"},
        "phones": {"type": "array", "items": {"type": "string"}},
        "buyer_type": {"type": "string", "enum": list(BUYERS) + ["unknown"]},
        "address": {"type": "string"},
    },
    "required": ["is_business_sign", "name", "phones", "buyer_type", "address"],
    "additionalProperties": False,
}


async def read_signboard(image_b64: str, media_type: str = "image/jpeg") -> dict[str, Any] | None:
    """Read a shop signboard / visiting card photo. Returns None when AI is off or fails."""
    text = await _call([
        _image_part(image_b64, media_type),
        {"type": "text", "text": (
            "This is a photo of a shop signboard, shop front, bill or visiting card in eastern UP. "
            "Extract the business name (as written, Hindi or English), every phone number shown, the "
            "address/area if written, and which buyer_type id fits the shop best: "
            + ", ".join(f"{k} ({v.hi})" for k, v in BUYERS.items())
            + ". If it is not a business sign or card (e.g. a person's photo), set is_business_sign=false "
            "and leave the other fields empty. Copy only what is visible; never guess a number.")},
    ], max_tokens=1500, schema=SIGNBOARD_SCHEMA, schema_name="signboard", fast=True)
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        log.warning("signboard read returned non-JSON")
        return None


# ------------------------------------------------------------------ Phase 2: hisaab entries
ENTRY_KINDS = ["opening_stock", "stock_in", "sale", "udhaar_given", "udhaar_paid", "udhaar_taken"]
ENTRIES_SCHEMA = {
    "type": "object",
    "properties": {"entries": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ENTRY_KINDS},
            "item": {"type": "string"},
            "qty": {"type": "number"},
            "unit": {"type": "string", "enum": ["kg", "quintal", "ton", "gram", "packet", "bori", "box", "piece",
                                                "dozen", "pair", "set", "litre", "bottle", "tin", "meter", "feet",
                                                "sqft", "roll", "sheet", "bundle", ""]},
            "party": {"type": "string"},
            "amount": {"type": "number"},
            "days": {"type": "integer"},
        },
        "required": ["kind", "item", "qty", "unit", "party", "amount", "days"],
        "additionalProperties": False,
    }}},
    "required": ["entries"],
    "additionalProperties": False,
}

ENTRY_RULES = (
    "Extract the owner's business records as entries. kinds: opening_stock (ONLY when the owner is telling the "
    "current count of goods in hand, not something that happened today), stock_in (goods made, prepared, ground, "
    "finished — 'bana', 'taiyar hui', 'pisa' — or bought/received), sale (goods sold or services done; party = "
    "buyer if named), udhaar_given (owner gave credit: party owes "
    "owner money; days = credit period if said), udhaar_paid (party paid back owner), udhaar_taken (owner took "
    "credit from party). Item names in short Hindi (Devanagari), e.g. haldi -> हल्दी. A credit sale gives two "
    "entries: sale + udhaar_given. Use 0 / empty string for anything not said; never invent quantities, amounts "
    "or names. If nothing is a record, return an empty list."
)


def _entries_from(text: str | None) -> list[dict[str, Any]] | None:
    if not text:
        return None
    try:
        raw = json.loads(text).get("entries", [])
    except json.JSONDecodeError:
        return None
    out = []
    for e in raw:
        out.append({k: (v if v not in (0, "", None) else None) for k, v in e.items()} | {"kind": e["kind"]})
    return out


async def parse_entries(text: str, opening: bool = False) -> list[dict[str, Any]] | None:
    hint = " This message lists CURRENT stock: use opening_stock." if opening else ""
    return _entries_from(await _call(f"{ENTRY_RULES}{hint}\n\nOwner said: {text}", max_tokens=1500,
                                     schema=ENTRIES_SCHEMA, schema_name="hisaab_entries"))


async def read_ledger_image(image_b64: str, media_type: str = "image/jpeg") -> list[dict[str, Any]] | None:
    """Photo of a bahi-khata page, bill book or stock list -> entries."""
    return _entries_from(await _call([
        _image_part(image_b64, media_type),
        {"type": "text", "text": "This is a photo of a small Indian business's register page, bill or "
                                 "stock list (often handwritten Hindi). " + ENTRY_RULES +
                                 " Only include rows you can read clearly."},
    ], max_tokens=2500, schema=ENTRIES_SCHEMA, schema_name="hisaab_entries"))


# ------------------------------------------------------------------ Phase 1: find buyers on the public web
WEB_LEADS_SCHEMA = {
    "type": "object",
    "properties": {"businesses": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "buyer_type": {"type": "string", "enum": list(BUYERS)},
            "phone": {"type": "string"},
            "address": {"type": "string"},
            "source_url": {"type": "string"},
        },
        "required": ["name", "buyer_type", "phone", "address", "source_url"],
        "additionalProperties": False,
    }}},
    "required": ["businesses"],
    "additionalProperties": False,
}


async def find_businesses_web(area: str, buyer_ids: list[str], products: str, limit: int = 15) -> list[dict[str, Any]]:
    """Search the public web (business directories, maps listings, shop websites) for nearby BUSINESSES
    that could buy these products, with the phone number they publish for trade. OpenAI only."""
    if not settings.ai_enabled or settings.llm_provider != "openai":
        return []
    client = _get_client()
    kinds = "; ".join(f"{b} = {BUYERS[b].google_query} ({BUYERS[b].hi})" for b in buyer_ids if b in BUYERS)
    prompt = (
        f"Find up to {limit} real, currently operating BUSINESSES (shops, wholesalers, restaurants, hotels — "
        f"never private individuals) in or very near: {area}, India, that could buy these products from a local "
        f"supplier: {products or 'local goods'}.\nBusiness types wanted (use these ids): {kinds}.\n"
        "Use public business listings (e.g. Google Maps listings, Justdial, IndiaMART, the shop's own website). "
        "For each: exact business name, buyer_type id, the business phone number exactly as published (empty if "
        "none is shown), short address/locality, and the URL where you found it. Never invent or guess a number "
        "or a business; skip anything you cannot see on a page. Prefer businesses that show a phone number."
    )
    try:
        resp = await client.responses.create(
            model=settings.llm_model,
            tools=[{"type": "web_search", "search_context_size": "medium",
                    "user_location": {"type": "approximate", "country": "IN", "city": area[:60]}}],
            input=prompt,
            text={"format": {"type": "json_schema", "name": "web_leads", "schema": WEB_LEADS_SCHEMA, "strict": True}},
            max_output_tokens=12000,
            **({"reasoning": {"effort": settings.openai_reasoning_effort}} if settings.openai_reasoning_effort else {}),
        )
        data = json.loads(resp.output_text or "{}")
    except Exception as e:
        log.warning("web lead search failed: %s", e)
        return []
    out = []
    for b in data.get("businesses", []):
        if b.get("name") and b.get("buyer_type") in BUYERS:
            out.append(b)
    return out[:limit]


# ------------------------------------------------------------------ free-form advice
async def advise(b: dict[str, Any] | None, question: str) -> str:
    prof = (b or {}).get("profile") or {}
    prompt = (
        f"Owner's business: {prof.get('summary_hi') or (b or {}).get('biz_name') or 'unknown'}\n"
        f"Owner asks (may be Hindi or Hinglish): {question}\n"
        "Answer in at most 6 short lines of simple Hindi with concrete, low-cost steps for this week. "
        "If it needs a professional (tax, legal, loan), say so and suggest asking the JECP team. "
        "If the question is unrelated to their business, gently steer back."
    )
    text = await _ask(prompt, max_tokens=600)
    return text or ("अभी जवाब नहीं दे पा रहे। आप 'नए ग्राहक' दबाकर आज के ग्राहक देख सकते हैं, "
                    "या JECP टीम से सीधे बात कर सकते हैं।")
