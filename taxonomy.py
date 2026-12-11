"""Shared normalization for District 18 data: categories, phone, website, hours.

One canonical code per category, a Persian label and an English label.
`normalize_category` also repairs groups where OSM tags were ambiguous.
"""
import re

GROUPS = [
    "خوراک و نوشیدنی", "سلامت و درمان", "آموزش", "خرید و تجارت", "اقامت",
    "اداری و عمومی", "حمل‌ونقل", "خدمات شهری و مالی", "مذهبی", "گردشگری",
    "ورزش، تفریح و فرهنگ", "فضای سبز و کاربری زمین", "معابر و علائم ترافیکی",
    "ساختمان و عارضه", "سایر خدمات", "سایر",
]

# code -> Persian label
FA = {
    # food
    "restaurant": "رستوران", "fast_food": "فست‌فود", "cafe": "کافه",
    "food_court": "فودکورت", "ice_cream": "بستنی‌فروشی", "bar": "بار",
    "pub": "میخانه", "juice_bar": "آبمیوه‌بستنی", "canteen": "سلف‌سرویس",
    "bakery": "نانوایی", "confectionery": "قنادی", "pastry": "شیرینی‌فروشی",
    "dairy": "لبنیات‌فروشی", "butcher": "قصابی", "greengrocer": "میوه‌فروشی",
    "deli": "غذای آماده", "coffee": "قهوه‌فروشی", "nuts": "خشکبار",
    # health
    "pharmacy": "داروخانه", "hospital": "بیمارستان", "clinic": "درمانگاه",
    "dentist": "دندانپزشک", "doctors": "پزشک", "laboratory": "آزمایشگاه",
    "veterinary": "دامپزشک", "blood_bank": "بانک خون", "nursing_home": "خانه سالمندان",
    "physiotherapist": "فیزیوتراپی", "psychotherapist": "روان‌درمانگر",
    "occupational_therapist": "کاردرمانگر", "childcare": "مهدکودک",
    # education
    "school": "مدرسه", "school_building": "ساختمان مدرسه", "kindergarten": "مهدکودک",
    "college": "کالج", "university": "دانشگاه", "language_school": "آموزشگاه زبان",
    "driving_school": "آموزشگاه رانندگی", "music_school": "آموزشگاه موسیقی",
    "library": "کتابخانه", "training": "مرکز آموزشی", "research_institute": "پژوهشکده",
    "educational_institution": "موسسه آموزشی", "prep_school": "آموزشگاه کنکور",
    # stay
    "hotel": "هتل", "hostel": "هاستل", "guest_house": "مهمان‌خانه", "motel": "متل",
    "apartment": "آپارتمان مسافرتی", "camp_site": "کمپینگ",
    # tourism
    "attraction": "جاذبه گردشگری", "museum": "موزه", "artwork": "اثر هنری",
    "viewpoint": "چشم‌انداز", "gallery": "گالری", "zoo": "باغ‌وحش",
    "theme_park": "شهربازی", "aquarium": "آکواریوم", "picnic_site": "محوطه پیک‌نیک",
    "monument": "یادمان", "memorial": "یادبود", "archaeological_site": "محوطه باستانی",
    "information": "مرکز اطلاع‌رسانی", "park": "پارک", "garden": "باغ",
    # leisure
    "playground": "زمین بازی", "pitch": "زمین ورزشی", "sports_centre": "مجموعه ورزشی",
    "fitness_centre": "باشگاه بدنسازی", "stadium": "ورزشگاه", "swimming_pool": "استخر",
    "track": "پیست", "sports_hall": "سالن ورزشی", "dog_park": "پارک سگ",
    "water_park": "پارک آبی", "bowling_alley": "بولینگ", "horse_riding": "اسب‌سواری",
    "fitness_station": "ایستگاه ورزش", "bleachers": "جایگاه تماشاگر",
    "futsal": "زمین فوتسال", "body_building": "بدنسازی",
    # transport
    "parking": "پارکینگ", "parking_space": "جای پارک", "parking_entrance": "ورودی پارکینگ",
    "bus_station": "پایانه اتوبوس", "bus_stop": "ایستگاه اتوبوس", "platform": "سکوی ایستگاه",
    "station": "ایستگاه", "halt": "ایستگاه قطار", "rail": "ریل راه‌آهن",
    "taxi": "تاکسی", "fuel": "پمپ بنزین", "charging_station": "ایستگاه شارژ خودرو",
    "bicycle_parking": "پارک دوچرخه", "bicycle_rental": "اجاره دوچرخه",
    "subway_entrance": "ورودی مترو", "motorcycle_parking": "پارک موتورسیکلت",
    "stop_position": "محل توقف", "buffer_stop": "بافر ریل", "switch": "سوزن ریل",
    "level_crossing": "تقاطع راه‌آهن", "terminal": "پایانه", "helipad": "پد بالگرد",
    # services
    "bank": "بانک", "atm": "خودپرداز", "bureau_de_change": "صرافی",
    "post_office": "اداره پست", "post_depot": "مرکز پست", "post_box": "صندوق پست",
    "money_transfer": "حواله‌جات", "toilets": "سرویس بهداشتی",
    "drinking_water": "آب آشامیدنی", "car_wash": "کارواش", "car_repair": "تعمیرگاه خودرو",
    "car_rental": "اجاره خودرو", "marketplace": "بازار", "vending_machine": "فروشگاه خودکار",
    "telephone": "تلفن عمومی", "recycling": "بازیافت", "internet_cafe": "کافی‌نت",
    "laundry": "خشکشویی", "dry_cleaning": "خشکشویی", "travel_agency": "آژانس مسافرتی",
    "shelter": "پناهگاه", "bench": "نیمکت", "fountain": "فواره", "clock": "ساعت شهری",
    "waste_basket": "سطل زباله", "vehicle_inspection": "معاینه فنی",
    # public
    "townhall": "شهرداری", "police": "کلانتری", "fire_station": "آتش‌نشانی",
    "courthouse": "دادگاه", "embassy": "سفارت", "government": "سازمان دولتی",
    "government_office": "اداره", "ngo": "سازمان مردم‌نهاد", "prison": "زندان",
    "place_of_worship": "محل عبادت", "mosque": "مسجد", "church": "کلیسا",
    "synagogue": "کنیسه", "community_centre": "فرهنگسرا", "arts_centre": "مرکز هنری",
    "cinema": "سینما", "theatre": "تئاتر", "nightclub": "کلوب شبانه",
    "events_venue": "سالن رویداد", "stage": "صحنه",
    # shops
    "supermarket": "سوپرمارکت", "convenience": "بقالی", "clothes": "پوشاک",
    "shoes": "کیف و کفش", "electronics": "لوازم برقی", "mobile_phone": "موبایل",
    "hardware": "ابزارفروشی", "doityourself": "ابزار و یراق", "furniture": "مبلمان",
    "florist": "گل‌فروشی", "books": "کتاب‌فروشی", "stationery": "لوازم‌التحریر",
    "sports": "لوازم ورزشی", "jewelry": "طلا و جواهر", "beauty": "آرایشگاه زنانه",
    "hairdresser": "آرایشگاه", "car": "نمایشگاه خودرو", "car_parts": "لوازم یدکی",
    "optician": "عینک‌فروشی", "chemist": "شوینده و بهداشتی", "perfumery": "عطر و ادکلن",
    "pet": "لوازم حیوانات", "toys": "اسباب‌بازی", "copyshop": "کپی و پرینت",
    "wholesale": "عمده‌فروشی", "mall": "مرکز خرید", "department_store": "فروشگاه بزرگ",
    "variety_store": "فروشگاه متنوع", "kiosk": "کیوسک", "tailor": "خیاطی",
    "fabric": "پارچه‌فروشی", "houseware": "لوازم خانه", "kitchen": "لوازم آشپزخانه",
    "bed": "تشک و تخت", "carpet": "فرش", "curtain": "پرده", "paint": "رنگ‌فروشی",
    "photo": "عکاسی", "musical_instrument": "ساز", "appliance": "لوازم خانگی",
    "computer": "رایانه", "hifi": "صوتی و تصویری", "video_games": "بازی رایانه‌ای",
    "gift": "هدیه‌فروشی", "art": "هنر", "bag": "کیف", "watches": "ساعت",
    "tobacco": "تنباکو", "herbalist": "عطاری", "cosmetics": "لوازم آرایشی",
    "fashion_accessories": "اکسسوری", "interior_decoration": "دکوراسیون",
    "building_materials": "مصالح ساختمانی", "electrical": "لوازم برقی صنعتی",
    "trade": "فروشگاه صنعتی", "rental": "اجاره", "storage_rental": "انبار اجاره‌ای",
    "security": "خدمات امنیتی", "charity": "خیریه", "farm": "مزرعه",
    "metal_bending": "خم‌کاری فلز", "grinding_mill": "آسیاب",
    # offices
    "office": "دفتر", "company": "شرکت", "it": "فناوری اطلاعات",
    "estate_agent": "مشاور املاک", "lawyer": "وکیل", "accountant": "حسابدار",
    "engineer": "مهندس مشاور", "insurance": "بیمه", "financial": "مالی",
    "advertising_agency": "آژانس تبلیغات", "graphic_design": "طراحی گرافیک",
    "moving_company": "باربری", "telecommunication": "مخابرات",
    "water_utility": "آبفا", "notary": "دفترخانه",
    # landuse / natural / buildings
    "residential": "خیابان مسکونی", "commercial": "تجاری", "retail": "خرده‌فروشی",
    "industrial": "صناعتی", "yes": "ساختمان", "house": "خانه",
    "apartments": "مجتمع مسکونی", "tower": "برج", "warehouse": "انبار",
    "shed": "انبارک", "roof": "سقف", "carport": "سایبان خودرو",
    "construction": "در حال ساخت", "works": "کارگاه", "bridge": "پل",
    "water_tower": "برج آب", "antenna": "آنتن", "chimney": "دودکش",
    "substation": "پست برق", "transformer": "ترانس برق", "portal": "دروازه",
    "entrance": "ورودی", "wall": "دیوار", "fence": "حصار", "gate": "درب",
    "chain": "زنجیر", "kerb": "جدول", "line": "خط", "survey_point": "نقطه نقشه‌برداری",
    "flagpole": "پرچم", "grave_yard": "قبرستان", "cemetery": "قبرستان",
    "grass": "چمن", "grassland": "علفزار", "forest": "جنگل", "wood": "بیشه",
    "meadow": "مرغزار", "farmland": "زمین کشاورزی", "orchard": "باغ میوه",
    "vineyard": "تاکستان", "quarry": "معدن", "water": "آب", "tree": "درخت",
    "tree_row": "ردیف درخت", "recreation_ground": "زمین تفریحی",
    "military": "نظامی", "governmental": "دولتی", "parking_lot": "پارکینگ",
    # roads / barriers
    "primary": "خیابان اصلی", "secondary": "خیابان", "tertiary": "خیابان محلی",
    "primary_link": "رمپ خیابان اصلی", "secondary_link": "رمپ خیابان",
    "tertiary_link": "رمپ خیابان محلی", "trunk_link": "رمپ بزرگراه",
    "motorway_link": "رمپ آزادراه", "repair": "تعمیرات", "doctor": "پزشک",
    "square": "میدان", "ambulance_station": "اورژانس", "abandoned": "رهاشده",
    "amusement_arcade": "بازیگاه", "fitness": "تناسب اندام",
    "general": "فروشگاه عمومی", "plumbing": "لوله‌کشی",
    "pet_grooming": "آرایش حیوانات", "motorcycle": "موتورسیکلت",
    "frame": "قاب‌سازی", "surveillance": "دوربین مداربسته",
    "transportation": "حمل‌ونقل", "metalbending": "خم‌کاری فلز",
    "footway": "پیاده‌رو", "service": "راه دسترسی", "motorway": "بزرگراه",
    "trunk": "بزرگراه", "unclassified": "معبر", "living_street": "معبر آرام",
    "pedestrian": "گذر پیاده", "path": "مسیر", "cycleway": "مسیر دوچرخه",
    "busway": "مسیر اتوبوس", "steps": "پله", "crossing": "گذر عابر",
    "traffic_signals": "چراغ راهنمایی", "street_lamp": "چراغ خیابان",
    "speed_camera": "دوربین سرعت", "motorway_junction": "تقاطع بزرگراه",
    "mini_roundabout": "میدان کوچک", "traffic_island": "جزیره ترافیکی",
    "block": "بلوک", "rest_area": "استراحتگاه", "services": "خدمات بین‌راهی",
    "cycle_barrier": "مانع دوچرخه", "lift_gate": "بازشو", "bollard": "ستون مانع",
    # misc
    "neighbourhood": "محله (نقطه)", "quarter": "ناحیه (نقطه)", "suburb": "منطقه شهری",
    "city": "شهر", "county": "شهرستان", "district": "بخش", "locality": "آبادی",
    "hamlet": "روستا", "unknown": "نامشخص", "other": "سایر",
}

# codes that are not real categories
JUNK = {"1", "پارس فلز", "چاپ،طراحی،کارت_ویزیت_،_تراکت_،لیزر،حکاکی،برش_لیزر"}

# (group, code) -> corrected group
GROUP_FIX = {
    ("ساختمان و عارضه", "hospital"): "سلامت و درمان",
    ("ساختمان و عارضه", "school"): "آموزش",
    ("ساختمان و عارضه", "mosque"): "مذهبی",
    ("ساختمان و عارضه", "church"): "مذهبی",
    ("ساختمان و عارضه", "industrial"): "ساختمان و عارضه",
    ("معابر و علائم ترافیکی", "پارس فلز"): "سایر",
    ("خرید و تجارت", "1"): "سایر",
    ("معابر و علائم ترافیکی", "residential"): "معابر و علائم ترافیکی",
    ("ساختمان و عارضه", "residential"): "ساختمان و عارضه",
    ("فضای سبز و کاربری زمین", "residential"): "فضای سبز و کاربری زمین",
}

# (group, code) -> Persian label override
FA_FIX = {
    ("معابر و علائم ترافیکی", "residential"): "خیابان مسکونی",
    ("ساختمان و عارضه", "residential"): "ساختمان مسکونی",
    ("فضای سبز و کاربری زمین", "residential"): "زمین مسکونی",
    ("ساختمان و عارضه", "hospital"): "ساختمان بیمارستان",
    ("ساختمان و عارضه", "school"): "ساختمان مدرسه",
    ("ساختمان و عارضه", "commercial"): "ساختمان تجاری",
    ("ساختمان و عارضه", "industrial"): "ساختمان صناعتی",
    ("ساختمان و عارضه", "yes"): "ساختمان",
    ("خرید و تجارت", "trade"): "فروشگاه صنعتی",
    ("معابر و علائم ترافیکی", "block"): "بلوک شهری",
}

EN_FIX = {"atm": "ATM", "it": "IT office", "fuel": "Petrol station",
          "yes": "Building", "other": "Other", "unknown": "Unknown"}

_FA2CODE = {}
for _k, _v in FA.items():
    _FA2CODE.setdefault(_v, _k)


def normalize_category(raw, group):
    """Return (group_fa, code, label_fa, label_en)."""
    raw = (raw or "").strip()
    if raw and not raw.isascii():
        code = _FA2CODE.get(raw, "")
    else:
        code = raw
    if not code or code in JUNK:
        code = "other"
    if code == "other":
        return "سایر", "other", "نامشخص", "Other"
    g = GROUP_FIX.get((group, code), group)
    fa = FA_FIX.get((group, code)) or FA.get(code) or "نامشخص"
    en = EN_FIX.get(code) or code.replace("_", " ").replace("-", " ").title()
    return g, code, fa, en


# ------------------------------------------------------------------ contacts
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def norm_phone(*values):
    """Return one E.164-ish Iranian number, or ''."""
    for v in values:
        if not v:
            continue
        d = str(v).translate(_DIGITS)
        d = re.sub(r"[^\d+]", "", d)
        if not d:
            continue
        if d.startswith("00"):
            d = "+" + d[2:]
        if d.startswith("+98"):
            n = d[3:]
        elif d.startswith("98") and len(d) >= 12:
            n = d[2:]
        elif d.startswith("0"):
            n = d[1:]
        elif len(d) == 10 and d[0] == "9":
            n = d
        else:
            n = d
        n = re.sub(r"\D", "", n)
        if 9 <= len(n) <= 10:
            return "+98" + n[-10:]
        if len(n) > 10:
            return "+98" + n[-10:]
    return ""


def phone_ok(p):
    return bool(p) and len(p) == 13 and p.startswith("+98")


def norm_web(u):
    if not u:
        return ""
    u = str(u).strip()
    if not u or " " in u.strip():
        return ""
    if u.startswith("//"):
        return "https:" + u
    if not re.match(r"^https?://", u, re.I):
        if "." not in u.split("/")[0]:
            return ""
        u = "https://" + u
    return u


HOURS_RE = re.compile(
    r"^([A-Za-z]{2}(?:-[A-Za-z]{2})?(?:\s*,\s*[A-Za-z]{2}(?:-[A-Za-z]{2})?)*)\s+"
    r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})$")


def parse_hours(h):
    """Return (days, from, to, is_24_7) or ('', '', '', 0)."""
    if not h:
        return "", "", "", 0
    h = str(h).strip()
    if h in ("24/7", "24h", "24 hours"):
        return "همه روز", "00:00", "24:00", 1
    m = HOURS_RE.match(h)
    if m:
        return m.group(1), m.group(2), m.group(3), 0
    return "", "", "", 0
