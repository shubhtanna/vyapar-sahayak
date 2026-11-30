"""Rule-based reader for everyday Hindi / Hinglish hisaab lines (no AI needed).

Handles the common shapes, e.g.
    "रमेश को 2000 उधार 30 दिन"          -> udhaar_given
    "Ramesh ne 1000 wapas diye"          -> udhaar_paid
    "20 पैकेट हल्दी बेचा 1200 रुपये"       -> sale
    "aaj 50 kg mirch banaya"             -> stock_in
    "शर्मा जी से 5000 उधार लिया"          -> udhaar_taken
    opening mode: "हल्दी 40 पैकेट, मिर्च 25 पैकेट" -> opening_stock
The AI path (ai.parse_entries) handles messier speech; this is the fallback and the fast path.
"""
from __future__ import annotations

import re
from typing import Any

from .leads import normalize_phone

HI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

UNITS = [
    ("kg", r"kg|kgs|किलो|के\.?जी\.?|kilo"),
    ("packet", r"packets?|pkts?|पैकेट|पेकेट|पाकेट"),
    ("bori", r"bori|बोरी|बोरा|bag"),
    ("piece", r"pieces?|pcs|पीस|नग"),
    ("dozen", r"dozen|दर्जन"),
    ("litre", r"litres?|liters?|ltr|लीटर"),
    ("gram", r"grams?|gm|ग्राम"),
]
UNIT_RE = "|".join(f"(?P<u_{k}>{p})" for k, p in UNITS)
END = r"(?=$|[\s,।.!?])"

KW = {
    "udhaar": r"उधार|उधारी|udhaa?r|udhari|baaki|बाकी|बकाया|credit",
    "paid": r"दिए|दिया|दी|जमा|वापस|लौटाए|लौटाया|चुकाए|चुकाया|मिल\s*गए|मिले|diye|diya|jama|wapas|wapis|vapas|"
            r"lautaye|chukaye|chukaya|paid|mil\s*gaye|mile",
    "taken": r"लिया|लिए|liya|liye|lia",
    "sale": r"बेचा|बेचे|बेची|बिका|बिके|बिकी|बिक्री|becha|beche|bechi|bika|bike|biki|sold|sale",
    "stock_in": r"बनाया|बनाए|बनाई|बना|बने|आया|आए|आई|आयी|खरीदा|खरीदे|लाया|लाए|मंगाया|मँगाया|banaya|banaye|"
                r"banai|bana|bane|aaya|aaye|aya|kharida|kharide|laya|laye|mangaya|bought|made",
}
STOP = set("""आज कल का की के में से और ने को है था थे हैं भी तो एक माल रुपये रुपए रु वापस उधार दिन दिए दिया
              aaj kal ka ki ke me mein se aur ne ko hai tha the bhi to ek maal rupaye rupay rs din diye diya ji जी""".split())

ITEM_ALIASES = {
    "haldi": "हल्दी", "mirch": "मिर्च", "mirchi": "मिर्च", "dhaniya": "धनिया", "jeera": "जीरा", "masala": "मसाला",
    "garam masala": "गरम मसाला", "namkeen": "नमकीन", "bhujia": "भुजिया", "papad": "पापड़", "achar": "अचार",
    "atta": "आटा", "besan": "बेसन", "gur": "गुड़", "ghee": "घी", "paneer": "पनीर", "khoya": "खोया",
    "agarbatti": "अगरबत्ती", "dhoop": "धूप", "bread": "ब्रेड", "rusk": "रस्क", "biscuit": "बिस्किट",
    "chips": "चिप्स", "tel": "तेल", "sarso tel": "सरसों तेल", "jhadu": "झाड़ू", "chini": "चीनी", "chawal": "चावल",
    "dal": "दाल",
}


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _amount(t: str) -> tuple[int | None, str]:
    m = re.search(r"(?:₹|rs\.?|रु\.?)\s*(\d[\d,]*)|(\d[\d,]*)\s*(?:₹|rs\.?|rupa?ye?|रुपये|रुपए|रुपया|रु\.?|/-)" + END, t,
                  re.I)
    if not m:
        return None, t
    return int(_num(m.group(1) or m.group(2))), t[:m.start()] + " " + t[m.end():]


def _days(t: str) -> tuple[int | None, str]:
    m = re.search(r"(\d+)\s*(?:दिन|din|days?)" + END, t, re.I)
    if not m:
        return None, t
    return int(m.group(1)), t[:m.start()] + " " + t[m.end():]


def _qty(t: str) -> tuple[float | None, str, str]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:" + UNIT_RE + ")" + END, t, re.I)
    if m:
        unit = next(k for k, _ in UNITS if m.group(f"u_{k}"))
        return _num(m.group(1)), unit, t[:m.start()] + " " + t[m.end():]
    return None, "", t


def _phone(t: str) -> tuple[str | None, str]:
    m = re.search(r"(?:\+?91[\s-]?)?0?[6-9]\d{4}[\s-]?\d{5}", t)
    if not m:
        return None, t
    return normalize_phone(m.group()), t[:m.start()] + " " + t[m.end():]


def _has(key: str, t: str) -> bool:
    return re.search(rf"(?:^|\s)(?:{KW[key]}){END}", t, re.I) is not None


def _strip_kw(t: str) -> str:
    for p in KW.values():
        t = re.sub(rf"(?:^|\s)(?:{p}){END}", " ", t, flags=re.I)
    return t


def _words(t: str) -> list[str]:
    return [w for w in re.split(r"[\s,।.!?]+", t) if w and w.lower() not in STOP and not re.fullmatch(r"\d+", w)]


def _item_name(t: str) -> str | None:
    words = _words(_strip_kw(t))
    if not words:
        return None
    name = " ".join(words[:3])
    return ITEM_ALIASES.get(name.lower(), ITEM_ALIASES.get(words[0].lower(), name))


def _party_before(marker: str, t: str) -> tuple[str | None, str]:
    m = re.search(rf"([^\s\d,।]+(?:\s+(?:जी|ji|भाई|bhai|भैया|bhaiya))?)\s+(?:{marker}){END}", t, re.I)
    if not m:
        return None, t
    return m.group(1).strip(), t[:m.start()] + " " + t[m.end():]


def parse_clause(text: str, opening: bool = False) -> list[dict[str, Any]]:
    t = " " + text.translate(HI_DIGITS).strip() + " "
    phone, t = _phone(t)
    amount, t = _amount(t)
    days, t = _days(t)
    qty, unit, t = _qty(t)

    if _has("udhaar", t) or (_has("paid", t) and re.search(r"\s(?:ने|ne)\s", t, re.I)):
        if _has("udhaar", t) and _has("taken", t):  # "Sharma ji se 5000 udhaar liya"
            party, _ = _party_before("से|se", t)
            if amount is None:
                m = re.search(r"\d[\d,]*", t)
                amount = int(_num(m.group())) if m else None
            return [{"kind": "udhaar_taken", "party": party, "amount": amount, "phone": phone}]
        if _has("paid", t) and re.search(r"\s(?:ने|ne)\s", t, re.I):
            party, rest = _party_before("ने|ne", t)
            if amount is None:
                m = re.search(r"\d[\d,]*", rest)
                amount = int(_num(m.group())) if m else None
            return [{"kind": "udhaar_paid", "party": party, "amount": amount, "phone": phone}]
        party, rest = _party_before("को|ko", t)
        out = []
        if qty is not None and _has("sale", rest):  # "Ramesh ko 10 packet haldi udhaar becha 500 rs"
            out.append({"kind": "sale", "item": _item_name(rest), "qty": qty, "unit": unit, "party": party,
                        "amount": amount})
        if amount is None and qty is None:
            m = re.search(r"\d[\d,]*", rest)
            amount = int(_num(m.group())) if m else None
        out.append({"kind": "udhaar_given", "party": party, "amount": amount, "days": days, "phone": phone})
        return out

    if qty is None:  # "हल्दी 40" without a unit
        m = re.search(r"(\d+(?:\.\d+)?)" + END, t)
        if m and (opening or _has("sale", t) or _has("stock_in", t)):
            qty, t = _num(m.group(1)), t[:m.start()] + " " + t[m.end():]
    if qty is None:
        return []
    if _has("sale", t):
        party, t2 = _party_before("को|ko", t)
        return [{"kind": "sale", "item": _item_name(t2), "qty": qty, "unit": unit, "party": party, "amount": amount}]
    if _has("stock_in", t):
        return [{"kind": "stock_in", "item": _item_name(t), "qty": qty, "unit": unit, "amount": amount}]
    if opening:
        return [{"kind": "opening_stock", "item": _item_name(t), "qty": qty, "unit": unit}]
    return []


def parse(text: str, opening: bool = False) -> list[dict[str, Any]]:
    """Split a message into clauses and read each."""
    # split on commas too, except inside numbers like 1,500
    parts = re.split(r"\n|[;।]|(?<!\d),|,(?!\d{2,3}(?!\d))|\s(?:और|aur|tatha|फिर|phir)\s", text)
    out: list[dict[str, Any]] = []
    for p in parts:
        if p.strip():
            out += parse_clause(p, opening=opening)
    return out


def looks_like_entry(text: str) -> bool:
    t = " " + text.translate(HI_DIGITS) + " "
    return bool(re.search(r"\d", t)) and any(_has(k, t) for k in ("udhaar", "sale", "stock_in")) or \
        (bool(re.search(r"\d", t)) and _has("paid", t) and re.search(r"\s(?:ने|ne)\s", t, re.I) is not None)
