"""Business types and the buyer types each one sells to.

This is the "brain" that works even without AI: for each kind of small business
common in Purvanchal we know who usually buys from it, how to find those buyers
on public maps, and what to say to them.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class BuyerType:
    id: str
    hi: str  # Hindi label shown to the owner
    osm: tuple[tuple[str, str], ...]  # OpenStreetMap tag filters (key, value)
    google_query: str  # text search phrase for Google Places
    pitch_hint: str  # what this buyer cares about (used in pitch messages)


BUYERS: dict[str, BuyerType] = {b.id: b for b in [
    BuyerType("kirana", "किराना / जनरल स्टोर",
              (("shop", "convenience"), ("shop", "supermarket"), ("shop", "general"), ("shop", "grocery"),
               ("shop", "variety_store")),
              "kirana store", "अच्छा मार्जिन, समय पर सप्लाई, कम मात्रा में भी माल"),
    BuyerType("wholesaler", "थोक विक्रेता (होलसेल)",
              (("shop", "wholesale"), ("wholesale", "yes")),
              "wholesale shop", "थोक रेट, नियमित सप्लाई, आगे बेचने लायक पैकिंग"),
    BuyerType("dhaba", "ढाबा / रेस्टोरेंट",
              (("amenity", "restaurant"), ("amenity", "fast_food"), ("amenity", "food_court")),
              "dhaba restaurant", "ताज़ा माल, एक जैसा स्वाद, रोज़/हफ्ते की डिलीवरी"),
    BuyerType("hotel", "होटल / गेस्ट हाउस",
              (("tourism", "hotel"), ("tourism", "guest_house")),
              "hotel", "भरोसेमंद क्वालिटी, बिल के साथ सप्लाई"),
    BuyerType("sweets", "मिठाई की दुकान",
              (("shop", "confectionery"), ("shop", "pastry")),
              "sweet shop", "शुद्धता, त्योहार के समय पक्की सप्लाई"),
    BuyerType("bakery", "बेकरी",
              (("shop", "bakery"),),
              "bakery", "रोज़ की ताज़ा सप्लाई, सही रेट"),
    BuyerType("cafe", "चाय / नाश्ते की दुकान",
              (("amenity", "cafe"),),
              "tea stall cafe", "छोटे पैक, रोज़ बिकने वाला माल"),
    BuyerType("caterer", "कैटरर / टेंट हाउस",
              (("craft", "caterer"),),
              "caterers", "बड़ी मात्रा, शादी के सीज़न में पक्का माल"),
    BuyerType("school", "स्कूल / हॉस्टल / कॉलेज",
              (("amenity", "school"), ("amenity", "college")),
              "school hostel", "साफ़-सफ़ाई, बिल, महीने का कॉन्ट्रैक्ट"),
    BuyerType("gift", "गिफ्ट / हैंडीक्राफ्ट दुकान",
              (("shop", "gift"), ("shop", "craft"), ("shop", "art")),
              "gift shop handicraft", "अलग डिज़ाइन, लोकल पहचान, अच्छा मार्जिन"),
    BuyerType("puja", "पूजा सामग्री दुकान",
              (("shop", "religion"),),
              "puja samagri store", "त्योहारों पर पक्की सप्लाई, अच्छी खुशबू/क्वालिटी"),
    BuyerType("clothes", "कपड़े की दुकान",
              (("shop", "clothes"), ("shop", "fabric"), ("shop", "tailor")),
              "cloth shop", "नए डिज़ाइन, सही रेट, कम मात्रा में भी ऑर्डर"),
    BuyerType("hardware", "हार्डवेयर / बर्तन दुकान",
              (("shop", "hardware"), ("shop", "doityourself"), ("shop", "houseware")),
              "hardware store", "टिकाऊ माल, थोक रेट"),
    BuyerType("dairy", "डेयरी / दूध की दुकान",
              (("shop", "dairy"),),
              "dairy shop", "रोज़ ताज़ा माल, ठंडा रखने की व्यवस्था"),
]}


@dataclass(frozen=True)
class BusinessType:
    id: str
    hi: str
    buyers: tuple[str, ...]  # ordered: most likely buyer first
    example_products: str = ""
    extra_growth: tuple[str, ...] = field(default_factory=tuple)


BUSINESS_TYPES: dict[str, BusinessType] = {t.id: t for t in [
    BusinessType("masala", "मसाला बनाना / पैकिंग", ("kirana", "wholesaler", "dhaba", "hotel", "caterer"),
                 "हल्दी, मिर्च, धनिया, गरम मसाला"),
    BusinessType("namkeen", "नमकीन / स्नैक्स", ("kirana", "sweets", "cafe", "wholesaler", "school"),
                 "भुजिया, मिक्सचर, चिप्स"),
    BusinessType("achar_papad", "अचार / पापड़", ("kirana", "dhaba", "hotel", "caterer", "wholesaler"),
                 "आम का अचार, पापड़"),
    BusinessType("agarbatti", "अगरबत्ती / धूपबत्ती", ("puja", "kirana", "wholesaler", "gift"),
                 "अगरबत्ती, धूप, कपूर"),
    BusinessType("bakery", "बेकरी", ("kirana", "cafe", "sweets", "school", "hotel"),
                 "ब्रेड, रस्क, बिस्किट, केक"),
    BusinessType("gur", "गुड़ / खांडसारी", ("kirana", "sweets", "wholesaler", "dairy"),
                 "गुड़, शक्कर"),
    BusinessType("dairy", "दूध / पनीर / घी", ("sweets", "dhaba", "hotel", "caterer", "dairy"),
                 "पनीर, घी, खोया"),
    BusinessType("atta", "आटा / बेसन / तेल मिल", ("kirana", "wholesaler", "dhaba", "sweets", "bakery"),
                 "आटा, बेसन, सरसों का तेल"),
    BusinessType("handicraft", "हैंडीक्राफ्ट / टेराकोटा", ("gift", "hotel", "puja", "clothes"),
                 "टेराकोटा, सजावटी सामान"),
    BusinessType("garments", "कपड़े / सिलाई", ("clothes", "school", "hotel"),
                 "यूनिफॉर्म, कुर्ते, साड़ी"),
    BusinessType("broom", "झाड़ू / सफ़ाई का सामान", ("kirana", "hardware", "hotel", "school", "wholesaler"),
                 "झाड़ू, पोछा, फिनाइल"),
    BusinessType("wholesale_retail", "थोक-फुटकर दुकान (ज़िला स्तर)", ("kirana", "dhaba", "cafe", "hotel"),
                 "किराना का सामान"),
    BusinessType("other", "कुछ और", ("kirana", "wholesaler", "hotel"), ""),
]}


def buyers_for(btype_id: str) -> list[BuyerType]:
    bt = BUSINESS_TYPES.get(btype_id, BUSINESS_TYPES["other"])
    return [BUYERS[b] for b in bt.buyers if b in BUYERS]
