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

# ---------------------------------------------------------------- number words -> digits
_HI_1_99 = ("एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
            "इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस "
            "छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस "
            "अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ "
            "तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर "
            "छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी "
            "नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे").split()
NUM_WORDS: dict[str, float] = {w: i + 1 for i, w in enumerate(_HI_1_99)}
NUM_WORDS.update({  # spelling variants and Hinglish
    "पांच": 5, "छः": 6, "छे": 6, "छह": 6, "पन्द्रह": 15, "सत्तरह": 17, "अठ्ठारह": 18, "पचीस": 25,
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "chhah": 6,
    "che": 6, "saat": 7, "sat": 7, "aath": 8, "aat": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "baarah": 12,
    "terah": 13, "chaudah": 14, "pandrah": 15, "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19, "bees": 20,
    "pachees": 25, "pachchis": 25, "tees": 30, "pentees": 35, "chalees": 40, "chalis": 40, "pachaas": 50,
    "pachas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
})
FRACTIONS = {"डेढ़": 1.5, "डेढ": 1.5, "dedh": 1.5, "ढाई": 2.5, "dhai": 2.5, "आधा": 0.5, "आधी": 0.5, "aadha": 0.5,
             "adha": 0.5, "aadhi": 0.5}
MODIFIERS = {"साढ़े": 0.5, "साढे": 0.5, "sadhe": 0.5, "saadhe": 0.5, "सवा": 0.25, "sawa": 0.25, "पौने": -0.25,
             "paune": -0.25}
MULTIPLIERS = {"सौ": 100, "sau": 100, "हज़ार": 1000, "हजार": 1000, "hazar": 1000, "hazaar": 1000, "hajar": 1000,
               "लाख": 100000, "lakh": 100000, "lac": 100000, "करोड़": 10_000_000, "crore": 10_000_000}
# words that are also everyday verbs/words: only numbers when a multiplier, unit or number follows
AMBIGUOUS = {"दो", "do", "एक", "ek", "saath", "sat", "tin", "che", "aat", "das"}


def words_to_digits(text: str) -> str:
    """'दो हज़ार पाँच सौ' -> '2500', 'साढ़े तीन सौ' -> '350', 'डेढ़ किलो' -> '1.5 किलो', 'do hazaar' -> '2000'.
    Digits mixed with words work too: '5 हज़ार' -> '5000'."""
    toks = text.split()
    out: list[str] = []
    i = 0

    def is_numeric(tok: str) -> bool:
        t = tok.lower().strip(",.।")
        return t in NUM_WORDS or t in MULTIPLIERS or t in FRACTIONS or t in MODIFIERS or \
            bool(re.fullmatch(r"\d+(\.\d+)?", t))

    while i < len(toks):
        t = toks[i].lower().strip(",.।")
        nxt = toks[i + 1].lower().strip(",.।") if i + 1 < len(toks) else ""
        starts = t in FRACTIONS or t in MODIFIERS or \
            (t in NUM_WORDS and (t not in AMBIGUOUS or is_numeric(nxt) or re.match(UNIT_HINT, nxt or "x"))) or \
            (re.fullmatch(r"\d+(\.\d+)?", t) is not None and nxt in MULTIPLIERS)
        if not starts:
            out.append(toks[i])
            i += 1
            continue
        total, cur, mod, used = 0.0, 0.0, 0.0, False
        while i < len(toks):
            t = toks[i].lower().strip(",.।")
            if t in MODIFIERS and not used:
                mod = MODIFIERS[t]
            elif t in FRACTIONS and cur == 0:
                cur, used = FRACTIONS[t], True
            elif t in NUM_WORDS and (cur == 0 or cur >= 100):
                cur, used = cur + NUM_WORDS[t] + mod, True
                mod = 0.0
            elif re.fullmatch(r"\d+(\.\d+)?", t) and cur == 0 and not used:
                cur, used = float(t), True
            elif t in MULTIPLIERS and (used or mod):
                m = MULTIPLIERS[t]
                if cur == 0 and mod:  # "सवा सौ" = 1.25 x 100
                    cur, mod = 1 + mod, 0.0
                if m == 100:
                    cur = (cur or 1) * 100
                else:
                    total += (cur or 1) * m
                    cur = 0.0
                used = True
            else:
                break
            i += 1
        n = total + cur
        out.append(str(int(n)) if n == int(n) else f"{n:g}")
    return " ".join(out)


UNITS = [
    ("kg", r"kg|kgs|किलो|के\.?जी\.?|kilo|kilogram"),
    ("quintal", r"quintal|क्विंटल|कुंतल|kuntal"),
    ("ton", r"tons?|tonne|टन"),
    ("gram", r"grams?|gm|ग्राम"),
    ("packet", r"packets?|pkts?|पैकेट|पेकेट|पाकेट"),
    ("bori", r"bori|बोरी|बोरा|bags?|बैग|bora"),
    ("box", r"box(?:es)?|डिब्बा|डिब्बे|डब्बा|डब्बे|dibba|dibbe|carton|कार्टन|peti|पेटी"),
    ("piece", r"pieces?|pcs|nos|पीस|नग|piece"),
    ("dozen", r"dozen|दर्जन|darjan"),
    ("pair", r"pairs?|जोड़ी|जोड़े|jodi|jode"),
    ("set", r"sets?|सेट"),
    ("litre", r"litres?|liters?|ltr|लीटर"),
    ("bottle", r"bottles?|बोतल|botal"),
    ("tin", r"tins?|टीन|कनस्तर"),
    ("meter", r"meters?|metres?|mtr|मीटर"),
    ("feet", r"feet|ft|foot|फीट|फुट"),
    ("sqft", r"sq\.?\s?ft|sqft|वर्ग\s?फीट"),
    ("roll", r"rolls?|रोल"),
    ("sheet", r"sheets?|शीट"),
    ("bundle", r"bundles?|बंडल|गट्ठर|gatthar"),
]
UNIT_HINT = r"^(?:" + "|".join(p for _, p in UNITS) + r"|दिन|din|रुपये|rupaye|rs|₹)"
UNIT_RE = "|".join(f"(?P<u_{k}>{p})" for k, p in UNITS)
END = r"(?=$|[\s,।.!?])"

KW = {
    "udhaar": r"उधार|उधारी|udhaa?r|udhari|baaki|बाकी|बकाया|credit",
    "paid": r"दिए|दिया|दी|जमा|वापस|लौटाए|लौटाया|चुकाए|चुकाया|मिल\s*गए|मिले|diye|diya|jama|wapas|wapis|vapas|"
            r"lautaye|chukaye|chukaya|paid|mil\s*gaye|mile",
    "taken": r"लिया|लिए|उठाया|उठाए|liya|liye|lia|uthaya|uthaye",
    "sale": r"बेचा|बेचे|बेची|बिका|बिके|बिकी|बिक्री|becha|beche|bechi|bika|bike|biki|sold|sale",
    "stock_in": r"बनाया|बनाए|बनाई|बना|बने|आया|आए|आई|आयी|खरीदा|खरीदे|लाया|लाए|मंगाया|मँगाया|तैयार|पिसा|पीसा|banaya|banaye|taiyar|pisa|"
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


HONORIFIC = r"(?:जी|ji|भाई|bhai|भैया|bhaiya|साहब|sahab|बाबू|babu)"
_NOT_NAME = re.compile(r"^(?:\d.*|" + "|".join(p for _, p in UNITS) + r")$", re.I)


def _party_before(marker: str, t: str) -> tuple[str | None, str]:
    """Customer name before को/ने/से: up to two words plus an honorific ('रामू ठेकेदार', 'गुप्ता जी',
    'Sita Store'), never a number, unit, item or filler word."""
    m = re.search(rf"((?:[^\s\d,।]+\s+){{0,2}}[^\s\d,।]+)\s+(?:{marker}){END}", t, re.I)
    if not m:
        return None, t
    words = m.group(1).split()
    hon = words[-1] if re.fullmatch(HONORIFIC, words[-1], re.I) else None
    core = words[:-1] if hon else words
    keep: list[str] = []
    for w in reversed(core):
        lw = w.lower()
        if len(keep) == 2 or lw in STOP or lw in ITEM_ALIASES or w in ITEM_ALIASES.values() or _NOT_NAME.match(w) \
                or any(re.fullmatch(p, lw, re.I) for p in KW.values()):
            break
        keep.insert(0, w)
    if not keep:
        return None, t
    name = " ".join(keep + ([hon] if hon else []))
    start = m.start() + m.group(1).rfind(keep[0])
    return name, t[:start] + " " + t[m.end():]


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
    if amount is None and (_has("sale", t) or _has("stock_in", t)):
        # "3 सेट सोफा बेचा 45000" — a second plain number in a sale/purchase is its price
        m = re.search(r"(?<![\d.])(\d[\d,]*)" + END, t)
        if m:
            amount, t = int(_num(m.group(1))), t[:m.start()] + " " + t[m.end():]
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
    text = text.translate(HI_DIGITS)
    # split on commas too, except inside numbers like 1,500
    parts = re.split(r"\n|[;।]|(?<!\d),|,(?!\d{2,3}(?!\d))|\s(?:और|aur|tatha|फिर|phir)\s", text)
    out: list[dict[str, Any]] = []
    for p in parts:
        if p.strip():
            out += parse_clause(words_to_digits(p), opening=opening)
    return out


def looks_like_entry(text: str) -> bool:
    t = " " + words_to_digits(text.translate(HI_DIGITS)) + " "
    return bool(re.search(r"\d", t)) and any(_has(k, t) for k in ("udhaar", "sale", "stock_in")) or \
        (bool(re.search(r"\d", t)) and _has("paid", t) and re.search(r"\s(?:ने|ne)\s", t, re.I) is not None)
