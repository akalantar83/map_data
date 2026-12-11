"""Build final datasets for Tehran District 18 from OSM extract."""
import json
import math
import csv
import html
from collections import Counter, defaultdict
from shapely import wkt
from shapely.geometry import Point, mapping
from taxonomy import normalize_category, norm_phone, norm_web, parse_hours

poly = wkt.loads(open("data/boundary_18.wkt").read())
MINX, MINY, MAXX, MAXY = poly.bounds

# ---------------------------------------------------------------- categories
FOOD = {"restaurant", "fast_food", "cafe", "food_court", "ice_cream", "bar", "pub",
        "biergarten", "canteen", "juice_bar"}
HEALTH = {"pharmacy", "hospital", "clinic", "dentist", "doctors", "laboratory",
          "veterinary", "blood_bank", "nursing_home", "social_facility", "childcare"}
EDU = {"school", "kindergarten", "college", "university", "language_school",
       "driving_school", "music_school", "prep_school", "training", "library",
       "research_institute", "public_bookcase"}
STAY = {"hotel", "hostel", "guest_house", "motel", "apartment", "chalet",
        "camp_site", "caravan_site", "alpine_hut"}
TOUR = {"attraction", "museum", "artwork", "viewpoint", "gallery", "zoo",
        "theme_park", "aquarium", "information", "picnic_site", "monument",
        "memorial", "archaeological_site", "castle"}
TRANSPORT = {"parking", "parking_space", "parking_entrance", "bus_station", "taxi",
             "fuel", "charging_station", "bicycle_parking", "bicycle_rental",
             "car_sharing", "motorcycle_parking", "ferry_terminal", "subway_entrance"}
SERVICE = {"bank", "atm", "bureau_de_change", "post_office", "money_transfer",
           "post_depot", "car_wash", "car_rental", "car_repair", "marketplace",
           "vending_machine", "toilets", "drinking_water", "shelter", "bench",
           "fountain", "clock", "telephone", "recycling", "internet_cafe",
           "laundry", "photo", "travel_agency", "funeral_hall", "public_bath"}
PUBLIC = {"townhall", "police", "fire_station", "courthouse", "embassy",
          "government", "ranger_station", "prison", "customs", "diplomatic",
          "public_building", "register_office", "post_office"}
LEISURE = {"park", "garden", "playground", "pitch", "sports_centre", "fitness_centre",
           "stadium", "swimming_pool", "track", "dog_park", "nature_reserve",
           "water_park", "bowling_alley", "horse_riding", "golf_course", "ice_rink",
           "amusement_arcade", "escape_game", "trampoline_park", "sports_hall"}

LABELS = {
    # food
    "restaurant": "رستوران", "fast_food": "فست‌فود", "cafe": "کافه", "food_court": "فودکورت",
    "ice_cream": "بستنی‌فروشی", "bar": "بار", "pub": "میخانه", "juice_bar": "آبمیوه‌بستنی",
    "canteen": "سلف‌سرویس",
    # health
    "pharmacy": "داروخانه", "hospital": "بیمارستان", "clinic": "درمانگاه", "dentist": "دندانپزشک",
    "doctors": "پزشک", "laboratory": "آزمایشگاه", "veterinary": "دامپزشک",
    "blood_bank": "بانک خون", "nursing_home": "خانه سالمندان",
    # education
    "school": "مدرسه", "kindergarten": "مهدکودک", "college": "کالج", "university": "دانشگاه",
    "language_school": "آموزشگاه زبان", "driving_school": "آموزشگاه رانندگی",
    "library": "کتابخانه", "training": "مرکز آموزشی", "music_school": "آموزشگاه موسیقی",
    "research_institute": "پژوهشکده",
    # stay
    "hotel": "هتل", "hostel": "هاستل", "guest_house": "مهمان‌خانه", "motel": "متل",
    "apartment": "آپارتمان مسافرتی", "camp_site": "کمپینگ",
    # tourism
    "attraction": "جاذبه گردشگری", "museum": "موزه", "artwork": "اثر هنری",
    "viewpoint": "چشم‌انداز", "gallery": "گالری", "zoo": "باغ‌وحش", "theme_park": "شهربازی",
    "aquarium": "آکواریوم", "picnic_site": "محوطه پیک‌نیک", "monument": "یادمان",
    "memorial": "یادبود", "archaeological_site": "محوطه باستانی", "information": "مرکز اطلاع‌رسانی",
    # leisure
    "park": "پارک", "garden": "باغ", "playground": "زمین بازی", "pitch": "زمین ورزشی",
    "sports_centre": "مجموعه ورزشی", "fitness_centre": "باشگاه بدنسازی",
    "stadium": "ورزشگاه", "swimming_pool": "استخر", "track": "پیست",
    "sports_hall": "سالن ورزشی", "dog_park": "پارک سگ", "water_park": "پارک آبی",
    "bowling_alley": "بولینگ", "horse_riding": "اسب‌سواری",
    # transport
    "parking": "پارکینگ", "bus_station": "پایانه اتوبوس", "bus_stop": "ایستگاه اتوبوس",
    "taxi": "تاکسی", "fuel": "پمپ بنزین", "charging_station": "ایستگاه شارژ خودرو",
    "bicycle_parking": "پارک دوچرخه", "bicycle_rental": "اجاره دوچرخه",
    "subway_entrance": "ورودی مترو", "station": "ایستگاه", "halt": "ایستگاه قطار",
    "motorcycle_parking": "پارک موتورسیکلت",
    # services
    "bank": "بانک", "atm": "خودپرداز", "bureau_de_change": "صرافی",
    "post_office": "اداره پست", "money_transfer": "حواله‌جات", "toilets": "سرویس بهداشتی",
    "drinking_water": "آب آشامیدنی", "car_wash": "کارواش", "car_repair": "تعمیرگاه خودرو",
    "car_rental": "اجاره خودرو", "marketplace": "بازار", "vending_machine": "فروشگاه خودکار",
    "telephone": "تلفن عمومی", "recycling": "بازیافت", "internet_cafe": "کافی‌نت",
    "laundry": "خشکشویی", "travel_agency": "آژانس مسافرتی", "shelter": "پناهگاه",
    "bench": "نیمکت", "fountain": "فواره", "clock": "ساعت شهری",
    # public
    "townhall": "شهرداری", "police": "کلانتری", "fire_station": "آتش‌نشانی",
    "courthouse": "دادگاه", "embassy": "سفارت", "government": "سازمان دولتی",
    "place_of_worship": "محل عبادت", "community_centre": "فرهنگسرا",
    "arts_centre": "مرکز هنری", "cinema": "سینما", "theatre": "تئاتر",
    "nightclub": "کلوب شبانه", "casino": "کازینو", "events_venue": "سالن رویداد",
    # other
    "bakery": "نانوایی", "butcher": "قصابی", "greengrocer": "میوه‌فروشی",
    "supermarket": "سوپرمارکت", "convenience": "بقالی", "clothes": "پوشاک",
    "shoes": "کیف و کفش", "electronics": "لوازم برقی", "mobile_phone": "موبایل",
    "hardware": "ابزارفروشی", "furniture": "مبلمان", "florist": "گل‌فروشی",
    "books": "کتاب‌فروشی", "stationery": "لوازم‌التحریر", "sports": "لوازم ورزشی",
    "jewelry": "طلا و جواهر", "beauty": "آرایشگاه زنانه", "hairdresser": "آرایشگاه",
    "car": "نمایشگاه خودرو", "car_parts": "لوازم یدکی", "doityourself": "ابزار و یراق",
    "optician": "عینک‌فروشی", "chemist": "شوینده و بهداشتی", "deli": "غذای آماده",
    "perfumery": "عطر و ادکلن", "pet": "لوازم حیوانات", "toys": "اسباب‌بازی",
    "dry_cleaning": "خشکشویی", "laundry_shop": "لباسشویی", "copyshop": "کپی و پرینت",
    "travel_agent": "آژانس مسافرتی", "wholesale": "عمده‌فروشی",
    "residential": "مسکونی", "commercial": "تجاری", "retail": "خرده‌فروشی",
    "industrial": "صناعتی", "school_building": "ساختمان مدرسه",
    "yes": "ساختمان", "house": "خانه", "apartments": "مجتمع مسکونی",
    "mosque": "مسجد", "church": "کلیسا", "synagogue": "کنیسه",
    "islamic": "اسلامی", "christian": "مسیحی",
    "fuel_station": "پمپ بنزین", "gas_station": "پمپ بنزین",
    "primary": "خیابان اصلی", "secondary": "خیابان", "tertiary": "خیابان محلی",
    "residential_road": "کوچه", "footway": "پیاده‌رو", "service": "راه دسترسی",
    "motorway": "بزرگراه", "trunk": "بزرگراه", "unclassified": "معبر",
    "office": "دفتر", "company": "شرکت", "it": "فناوری اطلاعات",
    "estate_agent": "مشاور املاک", "lawyer": "وکیل", "accountant": "حسابدار",
    "engineer": "مهندس مشاور", "insurance": "بیمه", "financial": "مالی",
    "educational_institution": "موسسه آموزشی", "government_office": "اداره",
}

def lab(v):
    if v is None:
        return ""
    return LABELS.get(v, v)

def classify(t):
    a = t.get("amenity"); s = t.get("shop"); to = t.get("tourism")
    le = t.get("leisure"); of = t.get("office"); hc = t.get("healthcare")
    hi = t.get("historic"); sp = t.get("sport"); pt = t.get("public_transport")
    rw = t.get("railway"); aw = t.get("aeroway"); land = t.get("landuse")
    nat = t.get("natural"); hw = t.get("highway"); bl = t.get("building")
    mw = t.get("man_made"); em = t.get("emergency"); rl = t.get("religion")
    if a in FOOD:
        return "خوراک و نوشیدنی", a
    if hc or a in HEALTH:
        return "سلامت و درمان", hc or a
    if a in EDU:
        return "آموزش", a
    if s:
        return "خرید و تجارت", s
    if to in STAY:
        return "اقامت", to
    if a in PUBLIC or of or em in {"police", "fire_station", "ambulance_station"}:
        return "اداری و عمومی", a or of or em
    if a in TRANSPORT or pt in {"platform", "station", "stop_position"} or rw or hw == "bus_stop" or aw in {"aerodrome", "terminal", "helipad"}:
        return "حمل‌ونقل", a or pt or rw or aw
    if a in SERVICE:
        return "خدمات شهری و مالی", a
    if a == "place_of_worship" or rl:
        return "مذهبی", a or ("محل عبادت " + (rl or ""))
    if to in TOUR or hi:
        return "گردشگری", to or hi
    if le or sp or a in {"cinema", "theatre", "nightclub", "community_centre", "arts_centre", "events_venue"}:
        return "ورزش، تفریح و فرهنگ", a or le or sp
    if le in LEISURE or land or nat:
        return "فضای سبز و کاربری زمین", le or land or nat
    if hw or t.get("barrier"):
        return "معابر و علائم ترافیکی", hw or t.get("barrier")
    if bl or mw or t.get("power") or t.get("military") or t.get("place"):
        return "ساختمان و عارضه", bl or mw or t.get("power") or t.get("place")
    if a:
        return "سایر خدمات", a
    return "سایر", ""

def gname(t):
    return (t.get("name:fa") or t.get("name") or t.get("name:en")
            or t.get("official_name") or t.get("brand") or "").strip()

EXTRA_KEYS = ["name:en", "name:fa", "alt_name", "old_name", "addr:street", "addr:housenumber",
              "addr:city", "addr:district", "addr:subdistrict", "addr:postcode", "addr:place",
              "phone", "mobile", "contact:phone", "website", "contact:website", "contact:email",
              "email", "opening_hours", "operator", "brand", "brand:fa", "cuisine", "capacity",
              "wheelchair", "religion", "denomination", "healthcare:speciality", "beds",
              "description", "wikipedia", "wikidata", "internet_access", "payment:cash",
              "payment:cards", "smoking", "outdoor_seating", "takeaway", "delivery"]

def load(path):
    recs = []
    for line in open(path):
        t = json.loads(line)
        lon, lat = t.get("__lon"), t.get("__lat")
        if lon is None:
            continue
        if not (MINX - 0.001 <= lon <= MAXX + 0.001 and MINY - 0.001 <= lat <= MAXY + 0.001):
            continue
        if not poly.contains(Point(lon, lat)) and not poly.touches(Point(lon, lat)):
            continue
        if t.get("__osm") == "relation/6729503":
            continue
        recs.append(t)
    return recs

nodes = load("data/raw_nodes.jsonl")
ways = load("data/raw_ways.jsonl")
rels = load("data/raw_relations.jsonl")
allrecs = nodes + ways + rels
print("inside district:", len(allrecs), "nodes", len(nodes), "ways", len(ways), "rels", len(rels))

rows = []
for t in allrecs:
    group, sub = classify(t)
    name = gname(t)
    group, code, cat_fa, cat_en = normalize_category(sub, group)
    row = {
        "osm_id": t["__osm"],
        "name": name,
        "name_en": t.get("name:en", ""),
        "group": group,
        "category": cat_fa,
        "category_en": cat_en,
        "category_code": code,
        "category_raw": sub or "",
        "lat": round(t["__lat"], 7),
        "lon": round(t["__lon"], 7),
        "has_name": "بله" if name else "خیر",
    }
    for k in EXTRA_KEYS:
        if k in ("name:en", "name:fa"):
            continue
        row[k] = t.get(k, "")
    row["phone_norm"] = norm_phone(t.get("phone"), t.get("contact:phone"), t.get("mobile"))
    row["website_norm"] = norm_web(t.get("website") or t.get("contact:website"))
    h_days, h_from, h_to, h_247 = parse_hours(t.get("opening_hours"))
    row["hours_days"], row["hours_from"], row["hours_to"] = h_days, h_from, h_to
    row["hours_24_7"] = "بله" if h_247 else ""
    if "__area_m2" in t:
        row["area_m2"] = t["__area_m2"]
    else:
        row["area_m2"] = ""
    used = set(EXTRA_KEYS) | {"__osm", "__lon", "__lat", "__area_m2", "name"}
    row["other_tags"] = "; ".join(f"{k}={v}" for k, v in sorted(t.items()) if k not in used)
    rows.append(row)

# de-duplicate: same name + same category + within ~25 m
dedup = {}
for r in rows:
    if not r["name"]:
        key = (r["osm_id"],)
    else:
        key = (r["name"], r["category_raw"], round(r["lat"], 3), round(r["lon"], 3))
    prev = dedup.get(key)
    if prev is None:
        dedup[key] = r
    else:
        # keep the record with more tags, prefer relation > way > node
        rank = {"relation": 3, "way": 2, "node": 1}
        rk = rank.get(r["osm_id"].split("/")[0], 0)
        pk = rank.get(prev["osm_id"].split("/")[0], 0)
        if (len(r["other_tags"]), rk) > (len(prev["other_tags"]), pk):
            dedup[key] = r
rows = sorted(dedup.values(), key=lambda r: (r["group"], r["category"], r["name"]))
print("records after dedupe:", len(rows))

# streets
streets = []
for line in open("data/raw_roads.jsonl"):
    t = json.loads(line)
    pts = t.get("__coords") or []
    if not pts:
        continue
    mid = pts[len(pts) // 2]
    if not (MINX <= mid[0] <= MAXX and MINY <= mid[1] <= MAXY):
        continue
    ln = t.get("__length_m", 0)
    seg = Point(mid)
    if not poly.contains(seg):
        inside = sum(1 for p in pts if poly.contains(Point(p)))
        if inside == 0:
            continue
        ln = round(ln * inside / len(pts))
    streets.append({"name": t.get("name", ""), "name_en": t.get("name:en", ""),
                    "type": lab(t.get("highway", "")), "highway": t.get("highway", ""),
                    "length_m": ln, "lanes": t.get("lanes", ""), "surface": t.get("surface", ""),
                    "oneway": t.get("oneway", ""), "maxspeed": t.get("maxspeed", ""),
                    "bridge": t.get("bridge", ""), "tunnel": t.get("tunnel", ""),
                    "osm_id": t["__osm"], "lat": round(mid[1], 7), "lon": round(mid[0], 7),
                    "coords": pts})
streets.sort(key=lambda s: -s["length_m"])
print("street segments:", len(streets))

gcount = Counter(r["group"] for r in rows)
ccount = Counter((r["group"], r["category"]) for r in rows)
slen = defaultdict(int)
scnt = Counter()
for s in streets:
    slen[s["name"]] += s["length_m"]
    scnt[s["name"]] += 1

TOP = ["name", "name_en", "group", "category", "category_en", "category_code", "category_raw",
       "lat", "lon", "has_name",
       "addr:street", "addr:housenumber", "addr:postcode", "phone", "mobile",
       "contact:phone", "phone_norm", "website", "contact:website", "website_norm",
       "email", "contact:email",
       "opening_hours", "hours_days", "hours_from", "hours_to", "hours_24_7", "operator", "brand", "cuisine", "capacity", "wheelchair",
       "religion", "denomination", "healthcare:speciality", "beds", "description",
       "wikipedia", "wikidata", "internet_access", "outdoor_seating", "takeaway",
       "delivery", "area_m2", "osm_id", "other_tags"]

with open("out/region18_pois.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=TOP, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)

with open("out/region18_streets.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["name", "name_en", "type", "highway", "length_m",
                                      "lanes", "surface", "oneway", "maxspeed", "bridge",
                                      "tunnel", "lat", "lon", "osm_id"],
                       extrasaction="ignore")
    w.writeheader()
    for s in streets:
        w.writerow(s)

# GeoJSON
feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
          "properties": {k: r.get(k, "") for k in ("name", "name_en", "group", "category",
                                                   "category_en", "category_code", "category_raw",
                                                   "phone_norm", "website_norm", "opening_hours",
                                                   "osm_id")}}
         for r in rows]
feats.append({"type": "Feature",
              "geometry": {"type": "Polygon", "coordinates": [list(map(list, poly.exterior.coords))]},
              "properties": {"name": "منطقه ۱۸ تهران", "kind": "boundary"}})
json.dump({"type": "FeatureCollection", "features": feats},
          open("out/region18_pois.geojson", "w"), ensure_ascii=False)

stats = {
    "total": len(rows),
    "named": sum(1 for r in rows if r["name"]),
    "groups": dict(gcount.most_common()),
    "cats": [{"group": g, "cat": c, "n": n} for (g, c), n in ccount.most_common()],
    "streets": len(streets),
    "street_names": len(slen),
    "top_streets": sorted(slen.items(), key=lambda x: -x[1])[:25],
    "with_phone": sum(1 for r in rows if r.get("phone") or r.get("contact:phone") or r.get("mobile")),
    "with_phone_valid": sum(1 for r in rows if r.get("phone_norm")),
    "with_web": sum(1 for r in rows if r.get("website") or r.get("contact:website")),
    "with_web_valid": sum(1 for r in rows if r.get("website_norm")),
    "with_hours": sum(1 for r in rows if r.get("opening_hours")),
    "with_hours_parsed": sum(1 for r in rows if r.get("hours_from")),
    "with_247": sum(1 for r in rows if r.get("hours_24_7")),
    "with_addr": sum(1 for r in rows if r.get("addr:street")),
    "unnamed": sum(1 for r in rows if not r["name"]),
    "categories": len({r["category_code"] for r in rows}),
}
json.dump(stats, open("out/stats.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in stats.items() if k not in ("cats", "top_streets")}, ensure_ascii=False, indent=1))
