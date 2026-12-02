"""Purvanchal business seasons: which buyers to approach and what to prepare, month by month.

Pre-survey owners name "seasonal selling", "unsold stock" and "sales only in season" among their main problems.
Windows are month-level on purpose: exact festival dates vary by panchang (e.g. Holi 2027 is listed as
21–23 March by different calendars), so the bot never promises a date.
Sources: Drik Panchang via web search — 40 vivah muhurat dates from 21 Nov 2026 to 14 Mar 2027;
festival calendars for 2027 (Holi ~22 Mar, Diwali ~29 Oct, Makar Sankranti 14–15 Jan). Farm and school
seasons: general north-India pattern (our assumption, to be checked with JECP).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Season:
    id: str
    hi: str
    months: tuple[int, ...]
    buyers: tuple[str, ...]          # buyer types worth approaching now (lead ranking boost)
    btypes: tuple[str, ...]          # business types this matters most to
    tip_hi: str


SEASONS: list[Season] = [
    Season("wedding_winter", "शादी का सीज़न", (11, 12, 1, 2, 3),
           ("caterer", "hotel", "sweets", "clothes", "gift", "carpenter"),
           ("masala", "achar_papad", "dairy", "atta", "paper_plastic", "clothes_shoes", "furniture", "printing",
            "handicraft", "salon_service", "food_service", "sweets", "namkeen"),
           "शादियों का समय है: कैटरर, टेंट हाउस, होटल और मिठाई वालों से बड़े ऑर्डर की बात अभी करें।"),
    Season("wedding_summer", "गर्मी की शादियाँ", (4, 5, 6),
           ("caterer", "hotel", "sweets", "clothes"),
           ("masala", "dairy", "atta", "paper_plastic", "clothes_shoes", "printing", "furniture", "food_service"),
           "अप्रैल-जून में फिर शादियाँ: कैटरर और टेंट हाउस से पहले से रेट तय कर लें।"),
    Season("sankranti", "मकर संक्रांति / खिचड़ी", (1,),
           ("kirana", "sweets", "wholesaler", "puja"),
           ("gur", "atta", "namkeen", "masala", "agarbatti", "wholesale_retail"),
           "खिचड़ी-संक्रांति पर गुड़, तिल, चूड़ा, दाल की माँग: किराना और थोक वालों को पहले से माल दिखाएँ।"),
    Season("holi", "होली", (2, 3),
           ("kirana", "sweets", "cafe", "wholesaler", "clothes"),
           ("namkeen", "sweets", "masala", "achar_papad", "clothes_shoes", "dairy", "wholesale_retail", "paper_plastic"),
           "होली से 2-3 हफ्ते पहले नमकीन, मिठाई, कपड़े की माँग बढ़ती है: स्टॉक और ऑर्डर अभी पक्के करें।"),
    Season("school", "नया स्कूल सत्र", (3, 4, 7),
           ("school", "stationery", "office"),
           ("clothes_shoes", "printing", "furniture", "garments", "electronics"),
           "स्कूल सत्र शुरू: यूनिफ़ॉर्म, जूते, फ़र्नीचर, प्रिंटिंग के लिए स्कूल और हॉस्टल से बात करें।"),
    Season("harvest", "रबी की कटाई — किसानों के पास पैसा", (4, 5),
           ("vet_farm", "kirana", "wholesaler", "hardware"),
           ("agri_inputs", "hardware", "electronics", "furniture", "clothes_shoes"),
           "कटाई के बाद गाँवों में ख़रीदारी बढ़ती है: गाँव की दुकानों और पशु-आहार वालों तक पहुँचें।"),
    Season("monsoon", "बरसात", (7, 8, 9),
           ("kirana", "clinic", "hardware"),
           ("building_mat", "hardware", "furniture", "atta", "masala"),
           "बरसात में निर्माण धीमा होता है और नमी से माल ख़राब हो सकता है: स्टॉक कम रखें, पुराना उधार वसूलें।"),
    Season("kharif", "धान की रोपाई / खरीफ़", (6, 7),
           ("vet_farm", "kirana", "wholesaler"),
           ("agri_inputs",),
           "खरीफ़ बुआई का समय: खाद, बीज, पशु-आहार की माँग — गाँव के दुकानदारों से बात करें।"),
    Season("festive", "नवरात्रि-दिवाली-छठ", (9, 10, 11),
           ("kirana", "sweets", "puja", "gift", "clothes", "electronics", "wholesaler"),
           ("masala", "namkeen", "gur", "dairy", "agarbatti", "handicraft", "clothes_shoes", "electronics",
            "paper_plastic", "wholesale_retail", "printing"),
           "त्योहारों का सबसे बड़ा सीज़न: 3-4 हफ्ते पहले स्टॉक भरें, दुकानों से एडवांस ऑर्डर लें, उधार की सीमा तय रखें।"),
]


def current(d: date | None = None) -> list[Season]:
    d = d or date.today()
    return [s for s in SEASONS if d.month in s.months]


def upcoming(d: date | None = None) -> list[Season]:
    """Seasons starting next month (prepare stock now)."""
    d = d or date.today()
    nxt = d.month % 12 + 1
    return [s for s in SEASONS if nxt in s.months and d.month not in s.months]


def boosted_buyers(btype: str | None, d: date | None = None) -> set[str]:
    out: set[str] = set()
    for s in current(d):
        if not btype or btype in s.btypes or btype == "other":
            out.update(s.buyers)
    return out


def tip(btype: str | None, d: date | None = None) -> str | None:
    """One Hindi line for this business today (current season first, else what is coming)."""
    for s in current(d):
        if btype in s.btypes:
            return f"🗓️ {s.hi}: {s.tip_hi}"
    for s in upcoming(d):
        if btype in s.btypes:
            return f"🗓️ अगले महीने {s.hi}: अभी से तैयारी करें — {s.tip_hi}"
    return None
