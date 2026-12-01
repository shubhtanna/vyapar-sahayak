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
    b2c: bool = False  # sells mostly to the public: growth = being found + repeat customers, plus bulk buyers


# Buyer types added after reading Jagriti's pre-survey (105 owners: hardware, paint, electrical, furniture,
# clothes, shoes, salons, printing, medicine, cattle feed...)
BUYERS.update({b.id: b for b in [
    BuyerType("contractor", "ठेकेदार / बिल्डर", (("craft", "builder"), ("office", "construction_company")),
              "building contractor", "सही रेट, समय पर माल, उधार की साफ़ शर्तें"),
    BuyerType("electrician", "इलेक्ट्रीशियन / प्लंबर", (("craft", "electrician"), ("craft", "plumber")),
              "electrician", "पक्का माल, अच्छा कमीशन/मार्जिन, तुरंत उपलब्धता"),
    BuyerType("carpenter", "बढ़ई / फ़र्नीचर कारीगर", (("craft", "carpenter"), ("shop", "furniture")),
              "carpenter furniture shop", "सही नाप-साइज़, थोक रेट"),
    BuyerType("office", "दफ़्तर / बैंक / संस्था", (("office", "company"), ("office", "government"), ("amenity", "bank")),
              "office", "बिल, समय पर सप्लाई, साल भर का रेट"),
    BuyerType("clinic", "अस्पताल / क्लिनिक / मेडिकल", (("amenity", "clinic"), ("amenity", "hospital"),
                                                     ("amenity", "doctors"), ("amenity", "pharmacy")),
              "clinic hospital", "साफ़-सफ़ाई, भरोसेमंद ब्रांड, बिल"),
    BuyerType("vet_farm", "पशु डॉक्टर / डेयरी फ़ार्म", (("amenity", "veterinary"), ("shop", "agrarian"), ("shop", "farm")),
              "veterinary dairy farm", "पशुओं के लिए भरोसेमंद माल, घर तक डिलीवरी"),
    BuyerType("electronics", "मोबाइल / इलेक्ट्रॉनिक्स दुकान", (("shop", "electronics"), ("shop", "mobile_phone"),
                                                          ("shop", "computer")),
              "electronics mobile shop", "नए मॉडल, थोक रेट, वारंटी"),
    BuyerType("building", "बिल्डिंग मटेरियल / पेंट दुकान", (("shop", "paint"), ("shop", "trade"), ("shop", "tiles")),
              "building material paint shop", "थोक रेट, समय पर डिलीवरी"),
    BuyerType("salon", "सैलून / ब्यूटी पार्लर", (("shop", "hairdresser"), ("shop", "beauty")),
              "salon beauty parlour", "अच्छी क्वालिटी, छोटे पैक, नियमित सप्लाई"),
    BuyerType("stationery", "स्टेशनरी / प्रिंटिंग दुकान", (("shop", "stationery"), ("shop", "copyshop")),
              "stationery shop", "थोक रेट, जल्दी डिलीवरी"),
]})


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
    # --- from the pre-survey's real mix (trading 40%, retail 30%, manufacturing 19%)
    BusinessType("hardware", "हार्डवेयर / बिजली / पेंट / सेनेटरी", ("contractor", "electrician", "hardware", "building",
                                                                 "office", "school"),
                 "वायर, स्विच, पेंट, पाइप, फिटिंग"),
    BusinessType("building_mat", "टाइल्स / सीमेंट / लकड़ी (बिल्डिंग मटेरियल)", ("contractor", "carpenter", "building",
                                                                           "hardware"),
                 "टाइल्स, सीमेंट, प्लाई, पाइन वुड"),
    BusinessType("furniture", "फ़र्नीचर / अलमारी / गद्दे", ("hotel", "school", "office", "clinic", "carpenter", "caterer"),
                 "सोफ़ा, बेड, अलमारी, ट्रंक, गद्दे"),
    BusinessType("clothes_shoes", "कपड़े / जूते (दुकान)", ("school", "office", "hotel", "clinic", "clothes"),
                 "कपड़े, साड़ी, जूते, यूनिफ़ॉर्म", b2c=True),
    BusinessType("electronics", "मोबाइल / इलेक्ट्रॉनिक्स / CCTV", ("office", "school", "clinic", "hotel", "electronics",
                                                                "kirana"),
                 "मोबाइल, CCTV, बैटरी, कंप्यूटर"),
    BusinessType("medicine", "दवा / पशु-दवा की दुकान", ("clinic", "vet_farm", "school", "dairy"),
                 "दवाइयाँ, पशु-दवा", b2c=True),
    BusinessType("printing", "प्रिंटिंग / फ़्लेक्स / टी-शर्ट", ("school", "office", "hotel", "caterer", "clinic",
                                                              "stationery"),
                 "फ़्लेक्स, बैनर, ID कार्ड, टी-शर्ट प्रिंटिंग"),
    BusinessType("agri_inputs", "पशु आहार / खाद / कृषि सामान", ("vet_farm", "dairy", "kirana", "wholesaler"),
                 "पशु आहार, खाद, बीज, वर्मी कम्पोस्ट"),
    BusinessType("paper_plastic", "पेपर प्लेट / प्लास्टिक / पैकेजिंग", ("caterer", "sweets", "cafe", "dhaba", "kirana",
                                                                   "wholesaler"),
                 "पेपर प्लेट, दोना, प्लास्टिक का सामान"),
    BusinessType("salon_service", "सैलून / सर्विस / रिपेयर / ट्यूशन", ("hotel", "caterer", "school", "office"),
                 "हेयरकट, ब्यूटी, रिपेयर", b2c=True),
    BusinessType("food_service", "कैफ़े / रेस्टोरेंट / ढाबा", ("office", "school", "clinic", "caterer"),
                 "खाना, नाश्ता, चाय", b2c=True),
    BusinessType("other", "कुछ और", ("kirana", "wholesaler", "hotel"), ""),
]}


def buyers_for(btype_id: str) -> list[BuyerType]:
    bt = BUSINESS_TYPES.get(btype_id, BUSINESS_TYPES["other"])
    return [BUYERS[b] for b in bt.buyers if b in BUYERS]
