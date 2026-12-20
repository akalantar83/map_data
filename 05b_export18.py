"""Exports: Excel workbook, interactive Leaflet map, Persian HTML report, taxonomy."""
import csv
import json
import os
from collections import Counter, defaultdict
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

rows = list(csv.DictReader(open("out/region18_pois.csv", encoding="utf-8-sig")))
streets = list(csv.DictReader(open("out/region18_streets.csv", encoding="utf-8-sig")))
stats = json.load(open("out/stats.json"))
analysis = json.load(open("data/analysis.json", encoding="utf-8"))
NB = list(csv.DictReader(open("out/region18_neighborhood_stats.csv", encoding="utf-8-sig")))
ZS = list(csv.DictReader(open("out/region18_zone_stats.csv", encoding="utf-8-sig")))
AREAS = json.load(open("data/areas_18_meta.json", encoding="utf-8"))
ACCESS = list(csv.DictReader(open("out/region18_access.csv", encoding="utf-8-sig")))
ACC = json.load(open("data/access18.json", encoding="utf-8"))
CORR = json.load(open("out/region18_corridors.geojson", encoding="utf-8"))["features"]
CELLS = json.load(open("out/region18_heat_cells.geojson", encoding="utf-8"))
DEAD = json.load(open("out/region18_dead_ends.geojson", encoding="utf-8"))
NIGHT = json.load(open("out/region18_night_cells_fine.geojson", encoding="utf-8"))
LISA = json.load(open("out/region18_night_lisa.geojson", encoding="utf-8"))
ACC_BY = {a["name"]: a for a in ACCESS}
TRANSIT_JSON = "out/region18_transit.geojson"
if os.path.exists(TRANSIT_JSON):
    # merged layer: OSM stops plus the official municipality bus stops (13b_extra18.py)
    TRANSIT = [[f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0],
                f["properties"]["name"], f["properties"]["kind"],
                f["properties"]["src"], f["properties"].get("code", "")]
               for f in json.load(open(TRANSIT_JSON, encoding="utf-8"))["features"]]
else:
    TRANSIT = [[float(r["lat"]), float(r["lon"]), r["name"] or r["category"], r["category"],
                "OSM", r["osm_id"]]
               for r in rows if r["category_code"] in ("bus_stop", "bus_station", "platform",
                                                       "station", "subway_entrance", "taxi")]
TR_OSM = [t for t in TRANSIT if t[4] != "شهرداری"]
TR_OFF = [t for t in TRANSIT if t[4] == "شهرداری"]

DISTRICT_KM2 = 38.158

HDR = {
    "name": "نام", "name_en": "نام لاتین", "group": "گروه", "category": "نوع",
    "category_en": "نوع (انگلیسی)", "category_code": "کد نوع", "category_raw": "برچسب خام OSM",
    "lat": "عرض جغرافیایی", "lon": "طول جغرافیایی", "zone": "ناحیه", "neighborhood": "محله",
    "has_name": "دارای نام", "addr:street": "خیابان", "addr:housenumber": "پلاک",
    "addr:postcode": "کد پستی", "phone": "تلفن", "mobile": "موبایل",
    "contact:phone": "تلفن تماس", "phone_norm": "تلفن یکسان‌شده",
    "website": "وبگاه", "contact:website": "وبگاه تماس", "website_norm": "وبگاه یکسان‌شده",
    "email": "ایمیل", "contact:email": "ایمیل تماس", "opening_hours": "ساعت کاری",
    "hours_days": "روزهای کاری", "hours_from": "از ساعت", "hours_to": "تا ساعت",
    "hours_24_7": "۲۴ ساعته", "operator": "بهره‌بردار", "brand": "برند",
    "cuisine": "نوع آشپزی", "capacity": "ظرفیت", "wheelchair": "دسترسی ویلچر",
    "religion": "دین", "denomination": "شاخه", "healthcare:speciality": "تخصص",
    "beds": "تعداد تخت", "description": "توضیح", "wikipedia": "ویکی‌پدیا",
    "wikidata": "ویکی‌داده", "internet_access": "اینترنت", "outdoor_seating": "فضای باز",
    "takeaway": "بیرون‌بر", "delivery": "ارسال", "area_m2": "مساحت (مترمربع)",
    "osm_id": "شناسه OSM", "other_tags": "سایر برچسب‌ها",
    "type": "نوع معبر", "highway": "کد معبر", "length_m": "طول (متر)", "lanes": "تعداد خط",
    "surface": "روسازی", "oneway": "یک‌طرفه", "maxspeed": "سرعت مجاز", "bridge": "پل",
    "tunnel": "تونل",
}

COLS = ["name", "name_en", "category", "category_en", "category_code", "lat", "lon",
        "zone", "neighborhood", "addr:street", "addr:housenumber", "phone_norm", "phone",
        "website_norm", "email", "opening_hours", "hours_days", "hours_from", "hours_to",
        "hours_24_7", "operator", "brand", "cuisine", "wheelchair", "area_m2",
        "description", "wikipedia", "wikidata", "osm_id", "other_tags"]
SCOLS = ["name", "name_en", "type", "highway", "length_m", "lanes", "surface", "oneway",
         "maxspeed", "bridge", "tunnel", "lat", "lon", "zone", "neighborhood", "osm_id"]

HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=11)
NUMERIC = {"lat", "lon", "area_m2", "length_m", "pois", "named", "named_pct", "pois_per_km2",
           "pharmacy", "school", "clinic", "park", "mosque", "bank", "supermarket",
           "industrial", "nearest_school_m", "schools_1km", "nearest_pharmacy_m",
           "pharmacies_1km", "nearest_clinic_m", "clinics_1km", "area_km2", "count",
           "population", "pop_density", "services", "services_per_km2", "key_services",
           "key_per_1000", "cov400", "cov800", "gap_index", "walk5", "walk10", "walk15",
           "walk_min_avg", "foot_km", "foot_pct", "intersections", "inter_per_km2",
           "dead_ends", "dead_per_km2", "walk_score", "transit_count", "transit_400",
           "transit_800", "phone_pct",
           "hours_pct", "contact_pct", "access_deficit", "capacity_deficit",
           "equity_score", "priority_rank", "length_km", "per_km", "rank"}


def sheet(wb, title, cols, data, headers=None):
    ws = wb.create_sheet(title[:31])
    ws.sheet_view.rightToLeft = True
    ws.freeze_panes = "A2"
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=1, column=i, value=(headers or HDR).get(c, c))
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = 30 if c in (
            "name", "other_tags", "description", "category_en") else 15
    for r_i, rec in enumerate(data, 2):
        for c_i, c in enumerate(cols, 1):
            v = rec.get(c, "")
            if c in NUMERIC and v not in ("", None):
                try:
                    v = float(v)
                except ValueError:
                    pass
            ws.cell(row=r_i, column=c_i, value=v)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(data) + 1}"
    return ws


wb = Workbook()
wb.remove(wb.active)

# ---------------------------------------------------------------- summary
ws = wb.create_sheet("خلاصه")
ws.sheet_view.rightToLeft = True
ws.column_dimensions["A"].width = 46
ws.column_dimensions["B"].width = 26
ws["A1"] = "داده‌های منطقه ۱۸ شهرداری تهران"
ws["A1"].font = Font(bold=True, size=16, color="1F4E78")
ws.merge_cells("A1:B1")
meta = [
    ("مساحت محدوده (کیلومترمربع)", DISTRICT_KM2),
    ("مرکز تقریبی", "۳۵٫۶۵۶۲ شمالی، ۵۱٫۲۹۸۶ شرقی"),
    ("تاریخ استخراج", date.today().isoformat()),
    ("منبع داده", "OpenStreetMap (پایگاه داده آزاد) — مجوز ODbL"),
    ("تعداد کل رکوردها", stats["total"]),
    ("رکوردهای دارای نام", stats["named"]),
    ("رکوردهای بدون نام", stats["unnamed"]),
    ("تعداد قطعه خیابان", stats["streets"]),
    ("تعداد نام خیابان یکتا", stats["street_names"]),
    ("نواحی", analysis["zones"]),
    ("محله‌ها", analysis["neighborhoods"]),
    ("رکوردهای متصل به محله", analysis["with_neighborhood"]),
    ("رکوردهای دارای تلفن معتبر", stats["with_phone_valid"]),
    ("رکوردهای دارای وبگاه معتبر", stats["with_web_valid"]),
    ("ساعت کاری قابل تجزیه", stats["with_hours_parsed"]),
    ("رکوردهای ۲۴ ساعته", stats["with_247"]),
]
ws.cell(row=3, column=1, value="مشخصات کلی").font = Font(bold=True, size=12)
for i, (k, v) in enumerate(meta, 4):
    ws.cell(row=i, column=1, value=k).font = Font(bold=True)
    ws.cell(row=i, column=2, value=v)

start = 4 + len(meta) + 2
ws.cell(row=start, column=1, value="تعداد رکورد به تفکیک گروه").font = Font(bold=True, size=12)
ws.cell(row=start + 1, column=1, value="گروه")
ws.cell(row=start + 1, column=2, value="تعداد")
for c in ("A", "B"):
    ws[f"{c}{start + 1}"].fill = HEAD_FILL
    ws[f"{c}{start + 1}"].font = HEAD_FONT
for i, (g, n) in enumerate(stats["groups"].items(), start + 2):
    ws.cell(row=i, column=1, value=g)
    ws.cell(row=i, column=2, value=n)

start2 = start + len(stats["groups"]) + 4
ws.cell(row=start2, column=1, value="پرتکرارترین انواع").font = Font(bold=True, size=12)
for j, h in enumerate(["گروه", "نوع", "تعداد"], 1):
    ws.cell(row=start2 + 1, column=j, value=h).fill = HEAD_FILL
    ws.cell(row=start2 + 1, column=j, value=h).font = HEAD_FONT
for i, c in enumerate(stats["cats"][:20], start2 + 2):
    ws.cell(row=i, column=1, value=c["group"])
    ws.cell(row=i, column=2, value=c["cat"])
    ws.cell(row=i, column=3, value=c["n"])

# ---------------------------------------------------------------- data
by_group = defaultdict(list)
for r in rows:
    by_group[r["group"]].append(r)
for g in stats["groups"]:
    if by_group.get(g):
        sheet(wb, g, COLS, by_group[g])
sheet(wb, "همه رکوردها", COLS, rows)
sheet(wb, "خیابان‌ها", SCOLS, streets)

NBF = ["name", "zone", "area_km2", "pois", "named", "named_pct", "pois_per_km2",
       "pharmacy", "school", "clinic", "park", "mosque", "bank", "supermarket", "industrial",
       "nearest_school_m", "schools_1km", "nearest_pharmacy_m", "pharmacies_1km",
       "nearest_clinic_m", "clinics_1km"]
NBH = {"area_km2": "مساحت (کیلومترمربع)", "pois": "تعداد رکورد", "named": "دارای نام",
       "named_pct": "درصد دارای نام", "pois_per_km2": "رکورد در کیلومترمربع",
       "pharmacy": "داروخانه", "school": "مدرسه", "clinic": "درمانگاه/بیمارستان",
       "park": "پارک و زمین بازی", "mosque": "محل عبادت", "bank": "بانک و خودپرداز",
       "supermarket": "سوپرمارکت و بقالی", "industrial": "کاربری صناعتی",
       "nearest_school_m": "فاصله تا نزدیک‌ترین مدرسه (متر)",
       "schools_1km": "مدرسه در شعاع ۱ کیلومتر",
       "nearest_pharmacy_m": "فاصله تا نزدیک‌ترین داروخانه (متر)",
       "pharmacies_1km": "داروخانه در شعاع ۱ کیلومتر",
       "nearest_clinic_m": "فاصله تا نزدیک‌ترین درمانگاه (متر)",
       "clinics_1km": "درمانگاه در شعاع ۱ کیلومتر", "name": "محله", "zone": "ناحیه"}
sheet(wb, "آمار محله‌ها", NBF, NB, NBH)
ZBF = ["name"] + NBF[2:]
ZBH = dict(NBH, name="ناحیه")
sheet(wb, "آمار نواحی", ZBF, ZS, ZBH)

# ---------------------------------------------------------------- taxonomy
tax = Counter()
for r in rows:
    tax[(r["group"], r["category_code"], r["category"], r["category_en"])] += 1
tax_rows = [{"group": g, "category_code": c, "fa": fa, "en": en, "count": n}
            for (g, c, fa, en), n in tax.most_common()]
with open("out/region18_taxonomy.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["group", "category_code", "fa", "en", "count"])
    w.writeheader()
    w.writerows(tax_rows)
sheet(wb, "فهرست انواع", ["group", "category_code", "fa", "en", "count"], tax_rows,
      {"group": "گروه", "category_code": "کد", "fa": "نام فارسی", "en": "نام انگلیسی",
       "count": "تعداد"})

# ---------------------------------------------------------- access sheets
ACF = ["name", "zone", "area_km2", "population", "pop_density", "services",
       "services_per_km2", "key_services", "key_per_1000", "cov400", "cov800", "gap",
       "pharm400", "pharm800", "care400", "care800", "pharm_n", "care_n",
       "gap_index", "walk5", "walk10", "walk15", "walk_min_avg", "foot_pct",
       "inter_per_km2", "dead_per_km2", "walk_score", "transit_count", "transit_400",
       "transit_800",
       "phone_pct", "hours_pct", "contact_pct", "access_deficit", "capacity_deficit",
       "equity_score", "priority_rank"]
ACH = {"name": "محله", "zone": "ناحیه", "area_km2": "مساحت (کیلومترمربع)",
       "population": "جمعیت (سرشماری)", "pop_density": "تراکم نفر در کیلومترمربع",
       "services": "امکانات و خدمات", "services_per_km2": "خدمت در کیلومترمربع",
       "key_services": "خدمات کلیدی", "key_per_1000": "خدمت کلیدی به‌ازای ۱۰۰۰ نفر",
       "cov400": "پوشش ۴۰۰ متر (درصد)", "cov800": "پوشش ۸۰۰ متر (درصد)",
              "gap": "وضعیت شکاف", "gap_index": "شاخص شکاف (۱۰۰ − پوشش ۸۰۰)",
              "pharm400": "پوشش داروخانه ۴۰۰ متر (درصد)", "pharm800": "پوشش داروخانه ۸۰۰ متر (درصد)",
              "care400": "پوشش درمانگاه/بیمارستان ۴۰۰ متر (درصد)",
              "care800": "پوشش درمانگاه/بیمارستان ۸۰۰ متر (درصد)",
              "pharm_n": "شمار داروخانه", "care_n": "شمار درمانگاه و بیمارستان",
       "pharm400": "پوشش داروخانه ۴۰۰ متر (درصد)", "pharm800": "پوشش داروخانه ۸۰۰ متر (درصد)",
       "care400": "پوشش درمانگاه/بیمارستان ۴۰۰ متر (درصد)",
       "care800": "پوشش درمانگاه/بیمارستان ۸۰۰ متر (درصد)",
       "pharm_n": "شمار داروخانه", "care_n": "شمار درمانگاه و بیمارستان",
       "walk5": "پوشش ۵ دقیقه پیاده (درصد)", "walk10": "پوشش ۱۰ دقیقه (درصد)",
       "walk15": "پوشش ۱۵ دقیقه (درصد)", "walk_min_avg": "میانگین زمان پیاده تا خدمت (دقیقه)",
       "foot_pct": "سهم معابر پیاده (درصد)", "inter_per_km2": "تقاطع در کیلومترمربع",
       "dead_per_km2": "بن‌بست در کیلومترمربع",
       "walk_score": "شاخص پیاده‌روی (۰ تا ۱۰۰)", "transit_count": "ایستگاه حمل‌ونقل عمومی",
       "transit_400": "پوشش ایستگاه ۴۰۰ متر (درصد)",
       "transit_800": "پوشش ایستگاه ۸۰۰ متر (درصد)",
       "phone_pct": "سهم دارای تلفن (درصد)", "hours_pct": "سهم دارای ساعت کاری (درصد)",
       "contact_pct": "سهم دارای تلفن یا ساعت (درصد)",
       "access_deficit": "کمبود دسترسی (۰ تا ۱)", "capacity_deficit": "کمبود ظرفیت (۰ تا ۱)",
       "equity_score": "شاخص عدالت دسترسی (۰ تا ۱۰۰)", "priority_rank": "رتبه اولویت"}
sheet(wb, "تحلیل دسترسی", ACF, sorted(ACCESS, key=lambda a: float(a["priority_rank"])), ACH)
corr_rows = [f["properties"] for f in CORR]
sheet(wb, "خوشه‌های تجاری", ["rank", "name", "length_km", "services", "per_km"], corr_rows,
      {"rank": "رتبه", "name": "خیابان", "length_km": "طول (کیلومتر)",
       "services": "خدمت در ۶۰ متری", "per_km": "خدمت در کیلومتر"})

# ---------------------------------------------------------- night sheets
NL = list(csv.DictReader(open("out/region18_nightlights.csv", encoding="utf-8-sig")))
NLF = list(csv.DictReader(open("out/region18_nightlights_fine.csv", encoding="utf-8-sig")))
NCL = list(csv.DictReader(open("out/region18_night_clusters.csv", encoding="utf-8-sig")))
NDEEP = list(csv.DictReader(open("out/region18_night_deep18.csv", encoding="utf-8-sig")))
ND = json.load(open("data/night18_deep.json", encoding="utf-8"))
NF = json.load(open("data/night18_fine.json", encoding="utf-8"))
N500 = json.load(open("data/night18.json", encoding="utf-8"))

NLH = {"neighborhood": "محله", "zone": "ناحیه", "cells_500m": "پیکسل ۵۰۰ متری",
       "rad_mean_2014": "میانگین نور ۲۰۱۴", "rad_max_2014": "بیشینه ۲۰۱۴",
       "lit_2014": "درصد روشن ۲۰۱۴", "rad_mean_2019": "میانگین نور ۲۰۱۹",
       "rad_max_2019": "بیشینه ۲۰۱۹", "lit_2019": "درصد روشن ۲۰۱۹",
       "rad_mean_2024": "میانگین نور ۲۰۲۴", "rad_max_2024": "بیشینه ۲۰۲۴",
       "lit_2024": "درصد روشن ۲۰۲۴", "rad_median_2024": "میانه ۲۰۲۴",
       "rad_p90_2024": "صدک ۹۰ نور ۲۰۲۴", "bright_2024": "درصد بسیار روشن ۲۰۲۴",
       "dim_2024": "درصد کم‌نور ۲۰۲۴", "rad_sum_2024": "مجموع نور ۲۰۲۴",
       "gini_2024": "ضریب جینی ۲۰۲۴", "rad_change": "تغییر نور ۲۰۱۴ تا ۲۰۲۴",
       "rad_change_pct": "درصد تغییر نور", "lit_change": "تغییر درصد روشن",
       "population": "جمعیت", "pop_density": "تراکم جمعیت",
       "density_built": "تراکم ساخت", "key_per_1000": "خدمت کلیدی به‌ازای ۱۰۰۰ نفر",
       "walk15": "پوشش ۱۵ دقیقه پیاده (درصد)", "transit_800": "پوشش ایستگاه ۸۰۰ متر (درصد)",
       "care800": "پوشش درمان ۸۰۰ متر (درصد)", "rad_per_1000pop": "نور به‌ازای ۱۰۰۰ نفر"}
NLF_H = {"neighborhood": "محله", "zone": "ناحیه", "cells_137m": "سلول ۱۳۷ متری",
         "area_km2": "مساحت (کیلومترمربع)", "rad_mean_2025": "میانگین نور ۲۰۲۵",
         "rad_median_2025": "میانه نور ۲۰۲۵", "rad_p90_2025": "صدک ۹۰ نور ۲۰۲۵",
         "rad_max_2025": "بیشینه نور ۲۰۲۵", "rad_std_2025": "انحراف معیار نور ۲۰۲۵",
         "lit_pct_2025": "درصد روشن ۲۰۲۵", "bright_pct_2025": "درصد بسیار روشن ۲۰۲۵",
         "dim_pct_2025": "درصد کم‌نور ۲۰۲۵", "dark_pct_2025": "درصد تاریک ۲۰۲۵",
         "rad_sum_2025": "مجموع نور ۲۰۲۵", "gini_2025": "ضریب جینی ۲۰۲۵",
         "top10_share_2025": "سهم ۱۰ درصد روشن‌ترین سلول‌ها (درصد)",
         "population": "جمعیت", "pop_density": "تراکم جمعیت",
         "density_built": "تراکم ساخت", "key_per_1000": "خدمت کلیدی به‌ازای ۱۰۰۰ نفر",
         "walk15": "پوشش ۱۵ دقیقه پیاده (درصد)", "transit_800": "پوشش ایستگاه ۸۰۰ متر (درصد)",
         "care800": "پوشش درمان ۸۰۰ متر (درصد)", "rad_per_1000pop": "نور به‌ازای ۱۰۰۰ نفر",
         "rad_mean_500m_2024": "میانگین نور ۵۰۰ متری ۲۰۲۴",
         "fine_vs_coarse_pct": "اختلاف با لایه ۵۰۰ متری (درصد)",
         "rank_lit_2025": "رتبه روشنایی ۱۳۷ متری", "rank_500m_2024": "رتبه روشنایی ۵۰۰ متری",
         "rank_move": "تغییر رتبه"}
NCLH = {"kind": "نوع خوشه", "cells": "تعداد سلول", "area_ha": "مساحت (هکتار)",
        "nbhd": "محله اصلی", "nbhd_mix": "ترکیب محله‌ها", "lon": "طول جغرافیایی",
        "lat": "عرض جغرافیایی", "rad_mean": "میانگین نور", "rad_min": "کمینه نور",
        "rad_max": "بیشینه نور", "built_mean": "میانگین درصد ساخت (GHSL)",
        "near_poi": "نزدیک‌ترین مکان دیدنی", "poi_dist_m": "فاصله تا آن (متر)",
        "near_poi2": "مکان دیدنی دوم", "poi2_dist_m": "فاصله تا آن (متر)"}
NDH = {"neighborhood": "محله", "zone": "ناحیه", "cells": "سلول ۱۳۷ متری",
       "rad_mean_2025": "میانگین نور ۲۰۲۵", "rad_sum": "مجموع نور ۲۰۲۵",
       "share_of_district_rad_pct": "سهم از نور منطقه (درصد)", "built_cells": "سلول ساخته‌شده",
       "built_share_pct": "درصد ساخته‌شده", "built_dim_cells": "سلول ساخته‌شده کم‌نور",
       "built_dim_share_pct": "درصد ساخته‌شده کم‌نور", "built_dim_ha": "مساحت ساخته‌شده کم‌نور (هکتار)",
       "built_bright_share_pct": "درصد ساخته‌شده پرنور",
       "nonbuilt_bright_cells": "سلول ساخته‌نشده پرنور",
       "nonbuilt_bright_ha": "مساحت ساخته‌نشده پرنور (هکتار)",
       "lisa_HH": "خوشه پرنور (HH)", "lisa_LL": "خوشه کم‌نور (LL)",
       "lisa_HL": "پرنور کنار کم‌نور (HL)", "lisa_LH": "کم‌نور کنار پرنور (LH)",
       "dist_street_mean_m": "میانگین فاصله تا معبر (متر)",
       "rad_vs_dist_street_r": "همبستگی نور با فاصله تا معبر",
       "street_km": "طول معبر (کیلومتر)", "street_dark_km": "معبر تاریک (کیلومتر)",
       "street_dark_pct": "درصد معبر تاریک", "viirs_2014_nw": "نور VIIRS ۲۰۱۴",
       "viirs_2019_nw": "نور VIIRS ۲۰۱۹", "viirs_2024_nw": "نور VIIRS ۲۰۲۴",
       "viirs_change_14_24_pct": "درصد تغییر VIIRS", "population": "جمعیت",
       "pop_density": "تراکم جمعیت", "density_built": "تراکم ساخت",
       "key_per_1000": "خدمت کلیدی به‌ازای ۱۰۰۰ نفر", "walk15": "پوشش ۱۵ دقیقه پیاده (درصد)",
       "care800": "پوشش درمان ۸۰۰ متر (درصد)", "rad_per_1000pop": "نور به‌ازای ۱۰۰۰ نفر",
       "gini_2025": "ضریب جینی ۲۰۲۵", "top10_share_2025": "سهم ۱۰ درصد روشن‌ترین (درصد)",
       "bright_pct_2025": "درصد بسیار روشن ۲۰۲۵", "rank_rad": "رتبه روشنایی",
       "rank_built_dim": "رتبه ساخته‌شده کم‌نور", "rank_gini": "رتبه نابرابری نور"}
NUMERIC.update({"cells_500m", "cells_137m", "area_ha", "area_km2", "rad_mean", "rad_min",
                "rad_max", "rad_median", "rad_p90", "rad_std", "rad_sum", "lit_pct",
                "bright_pct", "dim_pct", "dark_pct", "gini", "top10_share", "rank_lit",
                "rank_500m", "fine_vs_coarse_pct", "built_mean", "poi_dist_m", "poi2_dist_m",
                "share_of_district_rad_pct", "built_share_pct", "built_dim_share_pct",
                "built_dim_ha", "built_bright_share_pct", "nonbuilt_bright_cells",
                "nonbuilt_bright_ha", "lisa_HH", "lisa_LL", "lisa_HL", "lisa_LH",
                "dist_street_mean_m", "rad_vs_dist_street_r", "street_km", "street_dark_km",
                "street_dark_pct", "viirs_2014_nw", "viirs_2019_nw", "viirs_2024_nw",
                "viirs_change_14_24_pct", "rank_rad", "rank_built_dim", "rank_gini",
                "lit_2014", "lit_2019", "lit_2024", "lit_change", "rank_move",
                "rad_per_1000pop", "density_built", "key_per_1000", "walk15",
                "transit_800", "care800", "built_cells", "built_dim_cells",
                "rad_change", "rad_change_pct", "dim_2024", "bright_2024"})
TEXT_NIGHT = {"neighborhood", "zone", "nbhd", "nbhd_mix", "near_poi", "near_poi2",
              "kind", "name", "highway", "lisa"}
NUMERIC.update({k for k in set(NLH) | set(NLF_H) | set(NDH) | set(NCLH) if k not in TEXT_NIGHT})

# summary sheet for the night work: method, global LISA result, thresholds, limits
ws = wb.create_sheet("خلاصه نور شب")
ws.sheet_view.rightToLeft = True
ws.column_dimensions["A"].width = 46
ws.column_dimensions["B"].width = 60
ws["A1"] = "تحلیل نور شب منطقه ۱۸"
ws["A1"].font = Font(bold=True, size=16, color="1F4E78")
ws.merge_cells("A1:B1")
nmeta = [
    ("منبع نور ۵۰۰ متری", "VIIRS V2 سالانه، ۲۰۱۴، ۲۰۱۹ و ۲۰۲۴ (Zenodo 17294744، CC BY 4.0)"),
    ("منبع نور ۱۳۷ متری", "SUPR-NTL ۲۰۲۵ (مدل GAN روی VIIRS و Sentinel-2، CC BY 4.0)"),
    ("مقیاس نور", "nW/cm²/sr؛ سقف محصول ۱۳۷ متری ۲۰۰"),
    ("سلول‌های ۱۳۷ متری", ND["cells"]),
    ("مساحت هر سلول (هکتار)", ND["cell_area_ha"]),
    ("میانگین نور منطقه ۲۰۱۴ (۵۰۰ متری)", N500["district_rad_mean"]["2014"]),
    ("میانگین نور منطقه ۲۰۲۴ (۵۰۰ متری)", N500["district_rad_mean"]["2024"]),
    ("میانگین نور ۱۳۷ متری منطقه ۲۰۲۵", NF["district_rad_mean_2025"]),
    ("درصد سلول بسیار روشن ۲۰۲۵", NF["district_bright_pct_2025"]),
    ("ضریب جینی نور ۱۳۷ متری ۲۰۲۵", NF["district_gini_2025"]),
    ("شاخص موران فضایی (Moran I)", ND["morans_I_137m"]),
    ("p مقدار جایگشتی", ND["morans_I_p_perm"]),
    ("تعداد جایگشت", 199),
    ("خوشه پرنور (HH) — سلول", ND["lisa_counts"]["HH"]),
    ("خوشه پرنور (HH) — هکتار", ND["lisa_area_ha"]["HH"]),
    ("خوشه کم‌نور (LL) — سلول", ND["lisa_counts"]["LL"]),
    ("خوشه کم‌نور (LL) — هکتار", ND["lisa_area_ha"]["LL"]),
    ("سلول HL", ND["lisa_counts"].get("HL", 0)),
    ("سلول LH", ND["lisa_counts"].get("LH", 0)),
    ("آستانه کم‌نور در بافت ساخته‌شده", ND["clusters"]["dim_built_threshold_rad"]),
    ("سلول ساخته‌شده کم‌نور", ND["clusters"]["dark_built_cells"]),
    ("مساحت ساخته‌شده کم‌نور (هکتار)", ND["clusters"]["dark_built_ha"]),
    ("سلول ساخته‌نشده پرنور", ND["clusters"]["bright_nonbuilt_cells"]),
    ("مساحت ساخته‌نشده پرنور (هکتار)", ND["clusters"]["bright_nonbuilt_ha"]),
    ("همبستگی لایه ۱۳۷ متری با VIIRS ۲۰۲۴", NF["validation_fine_vs_viirs2024_500m"]["pearson_r"]),
    ("نسبت نور ۱۳۷ متری به ۵۰۰ متری", NF["validation_fine_vs_viirs2024_500m"]["ratio_fine_to_viirs"]),
    ("همبستگی نور با درصد ساخت", NF["cell_level_r_rad_vs_ghsl_built"]),
    ("محدودیت", NF["limits"]),
]
for i, (k, v) in enumerate(nmeta, 3):
    c = ws.cell(row=i, column=1, value=k)
    c.font = Font(bold=True)
    c.alignment = Alignment(vertical="top")
    vc = ws.cell(row=i, column=2, value=v)
    vc.alignment = Alignment(wrap_text=True, vertical="top")

sheet(wb, "نور شب محله", list(NL[0]), NL, NLH)
sheet(wb, "نور شب ۱۳۷ متری", list(NLF[0]), NLF, NLF_H)
sheet(wb, "تحلیل نور شب", list(NDEEP[0]), NDEEP, NDH)
sheet(wb, "خوشه‌های نور شب", list(NCL[0]), NCL, NCLH)
lisa_rows = []
for f in LISA["features"]:
    p = f["properties"]
    ring = f["geometry"]["coordinates"][0]
    lon = sum(p[0] for p in ring[:-1]) / (len(ring) - 1)
    lat = sum(p[1] for p in ring[:-1]) / (len(ring) - 1)
    lisa_rows.append({"lisa": p["lisa"], "nbhd": p.get("nbhd", ""),
                      "rad_2025": p.get("rad_2025", ""), "built_pct": p.get("built_pct", ""),
                      "lon": lon, "lat": lat})
sheet(wb, "خوشه‌های LISA", ["lisa", "nbhd", "rad_2025", "built_pct", "lon", "lat"],
      sorted(lisa_rows, key=lambda r: (r["lisa"], r["nbhd"])),
      {"lisa": "نوع خوشه", "nbhd": "محله", "rad_2025": "نور ۲۰۲۵",
       "built_pct": "درصد ساخت", "lon": "طول جغرافیایی", "lat": "عرض جغرافیایی"})

wb.save("out/region18_pois.xlsx")
print("xlsx sheets:", len(wb.sheetnames), wb.sheetnames)

# ---------------------------------------------------------------- areas csv
with open("out/region18_areas.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["name", "level_fa", "area_km2", "zone", "lat", "lon",
                                      "osm_id", "place", "nbhd_count", "nbhd_list", "note",
                                      "population", "key_per_1000", "cov800", "walk_score",
                                      "equity_score", "priority_rank"],
                       extrasaction="ignore")
    w.writeheader()
    for a in AREAS:
        acc = ACC_BY.get(a["name"], {})
        w.writerow({"name": a["name"], "level_fa": a["level_fa"], "area_km2": a["area_km2"],
                    "zone": a.get("zone", ""), "lat": a["centroid"][1], "lon": a["centroid"][0],
                    "osm_id": a["osm_id"], "place": a.get("place", ""),
                    "nbhd_count": a.get("nbhd_count", ""), "nbhd_list": a.get("nbhd_list", ""),
                    "note": a.get("note", ""),
                    "population": acc.get("population", ""),
                    "key_per_1000": acc.get("key_per_1000", ""),
                    "cov800": acc.get("cov800", ""), "walk_score": acc.get("walk_score", ""),
                    "equity_score": acc.get("equity_score", ""),
                    "priority_rank": acc.get("priority_rank", "")})
import shutil
shutil.copyfile("data/areas_18.geojson", "out/region18_areas.geojson")

# ---------------------------------------------------------------- map
pts = [[float(r["lat"]), float(r["lon"]), r["name"] or "(بدون نام)", r["category"],
        r["group"], r["phone_norm"], r["website_norm"], r["osm_id"],
        r["zone"], r["neighborhood"]] for r in rows]
groups = list(stats["groups"])
colors = ["#e6194b", "#3cb44b", "#ffe119", "#4363d8", "#f58231", "#911eb4", "#46f0f0",
          "#f032e6", "#bcf60c", "#fabebe", "#008080", "#e6beff", "#9a6324", "#fffac8",
          "#800000", "#aaffc3", "#808000", "#ffd8b1", "#000075", "#808080"]
cmap = {g: colors[i % len(colors)] for i, g in enumerate(groups)}
boundary = json.load(open("data/boundary_18.geojson"))
areas_gj = json.load(open("data/areas_18.geojson", encoding="utf-8"))

map_html = """<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>نقشه داده‌های منطقه ۱۸ تهران</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css">
<style>
body{margin:0;font-family:Tahoma,sans-serif;background:#f5f6f8}
#head{padding:10px 16px;background:#1f4e78;color:#fff}
#head b{font-size:17px}
#legend{position:absolute;bottom:42px;left:12px;z-index:800;background:#fff;padding:8px 10px;
  font-size:11px;border-radius:5px;box-shadow:0 1px 5px rgba(0,0,0,.3);line-height:1.7;max-width:330px}
#legend i{display:inline-block;width:14px;height:10px;margin-left:4px}
#bar{padding:8px 16px;background:#fff;border-bottom:1px solid #ddd;font-size:12px;max-height:132px;overflow:auto}
#bar label{display:inline-block;margin:2px 0 2px 14px;white-space:nowrap;cursor:pointer}
#map{height:calc(100vh - 180px)}
.dot{display:inline-block;width:11px;height:11px;border-radius:50%;margin-left:5px}
.pop{font-size:12px;line-height:1.7}
.pop b{font-size:13px}
</style></head><body>
<div id="head"><b>داده‌های منطقه ۱۸ شهرداری تهران</b> &nbsp;|&nbsp; __N__ رکورد &nbsp;|&nbsp; منبع: OpenStreetMap &nbsp;|&nbsp; مرز محله‌ها: خط چین آبی</div>
<div id="bar"></div><div id="map"></div>
<div id="legend"><b>لایهٔ حرارتی امکانات</b><br>
<i style="background:#b30000"></i>بسیار زیاد <i style="background:#fc8d59"></i>متوسط 
<i style="background:#fff7ec;border:1px solid #ccc"></i>کم<br>
<b>زمان پیاده تا نزدیک‌ترین خدمت</b><br>
<i style="background:#1a9850"></i>تا ۵ دقیقه <i style="background:#fee08b"></i>تا ۱۵ دقیقه 
<i style="background:#d73027"></i>بیشتر از ۱۵ دقیقه<br>
<b>بن‌بست</b><br><i style="background:#ce93d8;border-radius:50%"></i>بن‌بست واقعی معبر<br>
<b>حمل‌ونقل عمومی</b><br><i style="background:#00bcd4;border-radius:50%"></i>ایستگاه OSM <i style="background:#f5a623;border-radius:50%"></i>ایستگاه شهرداری<br>
<b>نور شب ۱۴۰۴ (۱۳۷ متری)</b><br><i style="background:#1b0c41"></i>کم <i style="background:#7a1f6b"></i>متوسط <i style="background:#e3597a"></i>زیاد <i style="background:#f0f921"></i>بسیار زیاد<br>
<b>خوشه‌های فضایی (LISA)</b><br><i style="background:#ff6e1e"></i>خوشهٔ پرنور (HH) <i style="background:#2878ff"></i>خوشهٔ کم‌نور (LL) <i style="background:#ff28a0"></i>HL <i style="background:#00dcdc"></i>LH</div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>
<script>
var DATA=__DATA__, COL=__COL__, BD=__BD__, AR=__AR__;
var CELLS=__CELLS__, CORR=__CORR__, TR=__TR__, DEAD=__DEAD__;
var NIGHT=__NIGHT__, LISA=__LISA__;
var TR_OSM=TR.filter(function(t){return t[4]!=='شهرداری';});
var TR_OFF=TR.filter(function(t){return t[4]==='شهرداری';});
var map=L.map('map').setView([35.6562,51.2986],13);
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:19,attribution:'Tiles &copy; Esri'}).addTo(map);
var bd=L.geoJSON(BD,{style:{color:'#c0392b',weight:3,fill:false,dashArray:'6 4'}}).addTo(map);
map.fitBounds(bd.getBounds());
var ar=L.geoJSON(AR,{style:function(f){return f.properties.level==='10'?
  {color:'#1f4e78',weight:2,fill:false}:
  {color:'#5b8db8',weight:1,dashArray:'4 3',fill:false};},
  onEachFeature:function(f,l){l.bindTooltip(f.properties.name+(f.properties.zone?' ('+f.properties.zone+')':''),{sticky:true});}}).addTo(map);
function heatCol(v){return v>=80?'#b30000':v>=60?'#e34a33':v>=40?'#fc8d59':v>=20?'#fdbb84':v>=10?'#fee8c8':'#fff7ec';}
function timeCol(m){return m==null?'#bdbdbd':m<=5?'#1a9850':m<=10?'#91cf60':m<=15?'#fee08b':'#d73027';}
var heat=L.geoJSON(CELLS,{style:function(f){return{color:'#fff',weight:0,fillColor:heatCol(f.properties.heat),fillOpacity:0.85};},
  onEachFeature:function(f,l){var p=f.properties;l.bindTooltip('امکانات در ۴۰۰ متر: '+p.amen400+'<br>زمان پیاده: '+(p.walk_min!=null?p.walk_min+' دقیقه':'بیش از ۱۵ دقیقه')+'<br>'+(p.nbhd||''),{sticky:true});}});
var time=L.geoJSON(CELLS,{style:function(f){return{color:'#fff',weight:0,fillColor:timeCol(f.properties.walk_min),fillOpacity:0.7};},
  onEachFeature:function(f,l){l.bindTooltip((f.properties.walk_min!=null?f.properties.walk_min+' دقیقه پیاده':'بیش از ۱۵ دقیقه')+'<br>'+(f.properties.nbhd||''),{sticky:true});}});
var corr=L.geoJSON(CORR,{style:{color:'#e67e22',weight:4,opacity:0.85},
  onEachFeature:function(f,l){l.bindTooltip(f.properties.name+' — '+f.properties.services+' خدمت در ۶۰ متری',{sticky:true});}});
function stopDot(t,fill){
  return L.circleMarker([t[0],t[1]],{radius:t[4]==='شهرداری'?6:5,color:'#000',weight:1,
    fillColor:fill,fillOpacity:0.95}).bindPopup('<b>'+(t[2]||'ایستگاه')+'</b><br>'+t[3]+
    '<br>منبع: '+t[4]+(t[5]?'<br>کد: '+t[5].replace('شهرداری ','').replace(/^,+|,+$/g,''):''));}
var transit=L.layerGroup(TR_OSM.map(function(t){return stopDot(t,'#00bcd4');}));
var transitOff=L.layerGroup(TR_OFF.map(function(t){return stopDot(t,'#f5a623');}));
var dead=L.geoJSON(DEAD,{pointToLayer:function(f,ll){return L.circleMarker(ll,{radius:3,color:'#4a148c',weight:1,fillColor:'#ce93d8',fillOpacity:0.9});},
  onEachFeature:function(f,l){l.bindTooltip('بن‌بست — '+(f.properties.nbhd||''),{sticky:true});}});
function nightCol(v){return v>=80?'#f0f921':v>=55?'#e3597a':v>=35?'#7a1f6b':'#1b0c41';}
var night=L.geoJSON(NIGHT,{style:function(f){return{color:'#fff',weight:0,fillColor:nightCol(f.properties.rad_2025),fillOpacity:0.78};},
  onEachFeature:function(f,l){var p=f.properties;l.bindTooltip('نور شب ۱۴۰۴ (۱۳۷ متری): '+p.rad_2025+' nW/cm²/sr<br>زمین ساخته‌شده: '+p.built_pct+'٪<br>'+(p.nbhd||''),{sticky:true});}});
function lisaCol(q){return q==='HH'?'#ff6e1e':q==='LL'?'#2878ff':q==='HL'?'#ff28a0':q==='LH'?'#00dcdc':'#999';}
function lisaFa(q){return q==='HH'?'خوشهٔ پرنور (HH)':q==='LL'?'خوشهٔ کم‌نور (LL)':q==='HL'?'سلول پرنور کنار کم‌نور (HL)':'سلول کم‌نور کنار پرنور (LH)';}
var lisa=L.geoJSON(LISA,{style:function(f){return{color:'#fff',weight:0.4,opacity:0.55,fillColor:lisaCol(f.properties.lisa),fillOpacity:0.38};},
  onEachFeature:function(f,l){var p=f.properties;l.bindTooltip(lisaFa(p.lisa)+'<br>نور: '+p.rad_2025+' nW/cm²/sr<br>ساخته‌شده: '+p.built_pct+'٪<br>'+(p.nbhd||''),{sticky:true});}});
heat.addTo(map);
transit.addTo(map);
transitOff.addTo(map);
night.addTo(map);
lisa.addTo(map);
L.control.layers(null,{"لایه حرارتی امکانات":heat,"زمان پیاده تا خدمت":time,"خوشه‌های تجاری":corr,"حمل‌ونقل عمومی (OSM)":transit,"ایستگاه‌های شهرداری":transitOff,"بن‌بست‌ها":dead,"نور شب ۱۴۰۴ (۱۳۷ متری)":night,"خوشه‌های فضایی LISA":lisa},{collapsed:false,position:'topright'}).addTo(map);
var cluster=L.markerClusterGroup({chunkedLoading:true,maxClusterRadius:48});
map.addLayer(cluster);
var markers={}, active={};
var bar=document.getElementById('bar');
Object.keys(COL).forEach(function(g){
  active[g]=true;
  var l=document.createElement('label');
  l.innerHTML='<input type="checkbox" checked data-g="'+g+'"><span class="dot" style="background:'+COL[g]+'"></span>'+g;
  l.querySelector('input').onchange=function(e){active[g]=e.target.checked;draw();};
  bar.appendChild(l);
});
DATA.forEach(function(d,i){
  var m=L.circleMarker([d[0],d[1]],{radius:3,color:COL[d[4]],weight:1,fillColor:COL[d[4]],fillOpacity:.8});
  m.bindPopup('<div class="pop"><b>'+(d[2]||'(بدون نام)')+'</b><br>'+d[3]+' — '+d[4]+
    '<br>محله: '+(d[9]||'?')+' | ناحیه: '+(d[8]||'?')+
    (d[5]?'<br>تلفن: '+d[5]:'')+(d[6]?'<br>وبگاه: '+d[6]:'')+'<br>'+d[7]+'</div>');
  markers[i]=m; m._g=d[4];
});
function draw(){
  cluster.clearLayers();
  for(var i in markers){ if(active[markers[i]._g]) cluster.addLayer(markers[i]); }
}
draw();
</script></body></html>"""
map_html = (map_html.replace("__DATA__", json.dumps(pts, ensure_ascii=False))
            .replace("__COL__", json.dumps(cmap, ensure_ascii=False))
            .replace("__BD__", json.dumps(boundary, ensure_ascii=False))
            .replace("__AR__", json.dumps(areas_gj, ensure_ascii=False))
            .replace("__CELLS__", json.dumps(CELLS, ensure_ascii=False, separators=(",", ":")))
            .replace("__CORR__", json.dumps({"type": "FeatureCollection", "features": CORR},
                                            ensure_ascii=False, separators=(",", ":")))
            .replace("__TR__", json.dumps(TRANSIT, ensure_ascii=False, separators=(",", ":")))
            .replace("__DEAD__", json.dumps(DEAD, ensure_ascii=False, separators=(",", ":")))
            .replace("__NIGHT__", json.dumps(NIGHT, ensure_ascii=False, separators=(",", ":")))
            .replace("__LISA__", json.dumps(LISA, ensure_ascii=False, separators=(",", ":")))
            .replace("__N__", format(len(pts), ",")))
open("out/region18_map.html", "w", encoding="utf-8").write(map_html)

# ---------------------------------------------------------------- report
def bar_css(n, mx):
    return (f'<div style="background:#1f4e78;height:14px;width:'
            f'{max(2, round(n / mx * 100))}%;border-radius:3px"></div>')


gmax = max(stats["groups"].values())
grows = "".join(f"<tr><td>{g}</td><td>{n:,}</td><td style='width:38%'>{bar_css(n, gmax)}</td></tr>"
                for g, n in stats["groups"].items())
cmax = stats["cats"][0]["n"]
crows = "".join(f"<tr><td>{c['group']}</td><td>{c['cat']}</td><td>{c['n']:,}</td>"
                f"<td style='width:28%'>{bar_css(c['n'], cmax)}</td></tr>" for c in stats["cats"][:30])
smax = stats["top_streets"][0][1] if stats["top_streets"] else 1
srows = "".join(f"<tr><td>{i}</td><td>{n}</td><td>{round(l / 1000, 2)}</td>"
                f"<td style='width:28%'>{bar_css(l, smax)}</td></tr>"
                for i, (n, l) in enumerate(stats["top_streets"][:20], 1))

arearows = "".join(
    f"<tr><td>{a['name']}</td><td>{a['level_fa']}</td><td>{a['area_km2']}</td>"
    f"<td>{a.get('zone', '—') or '—'}</td></tr>" for a in AREAS)
nrows = "".join(
    f"<tr><td>{n['name']}</td><td>{n['zone']}</td><td>{n['area_km2']}</td><td>{n['pois']}</td>"
    f"<td>{n['pois_per_km2']}</td><td>{n['named_pct']}٪</td><td>{n['pharmacy']}</td>"
    f"<td>{n['school']}</td><td>{n['nearest_pharmacy_m'] or '—'}</td>"
    f"<td>{n['nearest_school_m'] or '—'}</td></tr>" for n in NB)

worst_named = sorted(NB, key=lambda n: float(n["named_pct"]))[:3]
best_density = sorted(NB, key=lambda n: -float(n["pois_per_km2"]))[:3]
far_pharmacy = sorted([n for n in NB if n["nearest_pharmacy_m"]],
                      key=lambda n: -float(n["nearest_pharmacy_m"]))[:3]
industrial_top = sorted(NB, key=lambda n: -float(n["industrial"]))[:3]


def names(lst, key):
    return "، ".join(f"{x['name']} ({x[key]})" for x in lst)


# --------------------------------------------------- access report tables
gap_top = sorted(ACCESS, key=lambda a: (float(a["cov800"]), float(a["cov400"])))[:8]
gaprows = "".join(
    f"<tr><td>{a['name']}</td><td>{a['zone']}</td><td>{a['cov400']}٪</td>"
    f"<td>{a['cov800']}٪</td><td>{a['key_services']}</td><td>{a['key_per_1000']}</td>"
    f"<td>{a['gap']}</td></tr>" for a in gap_top)
poprows = "".join(
    f"<tr><td>{a['name']}</td><td>{int(a['population']):,}</td>"
    f"<td>{int(a['pop_density']):,}</td><td>{a['services']}</td>"
    f"<td>{a['key_services']}</td><td>{a['key_per_1000']}</td></tr>"
    for a in sorted(ACCESS, key=lambda a: -float(a["key_per_1000"])))
walkrows = "".join(
    f"<tr><td>{a['name']}</td><td>{a['walk_score']}</td><td>{a['foot_pct']}٪</td>"
    f"<td>{a['inter_per_km2']}</td><td>{a['dead_per_km2']}</td>"
    f"<td>{a['walk_min_avg']}</td></tr>"
    for a in sorted(ACCESS, key=lambda a: -float(a["walk_score"])))
timerows = "".join(
    f"<tr><td>{a['name']}</td><td>{a['walk5']}٪</td><td>{a['walk10']}٪</td>"
    f"<td>{a['walk15']}٪</td><td>{a['walk_min_avg']}</td></tr>"
    for a in sorted(ACCESS, key=lambda a: -float(a["walk15"])))
eqrows = "".join(
    f"<tr><td>{a['priority_rank']}</td><td>{a['name']}</td><td>{int(a['population']):,}</td>"
    f"<td>{a['cov800']}٪</td><td>{a['key_per_1000']}</td><td>{a['equity_score']}</td></tr>"
    for a in sorted(ACCESS, key=lambda a: int(a["priority_rank"])))
corrrows = "".join(
    f"<tr><td>{f['properties']['rank']}</td><td>{f['properties']['name']}</td>"
    f"<td>{f['properties']['length_km']}</td><td>{f['properties']['services']}</td>"
    f"<td>{f['properties']['per_km']}</td></tr>" for f in CORR)
trrows = "".join(
    f"<tr><td>{a['name']}</td><td>{a['transit_count']}</td><td>{a['transit_400']}٪</td>"
    f"<td>{a['transit_800']}٪</td></tr>"
    for a in sorted(ACCESS, key=lambda a: -int(a["transit_count"])))


report = f"""<!DOCTYPE html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
<title>گزارش داده‌های منطقه ۱۸ تهران</title>
<style>
body{{font-family:Tahoma,sans-serif;max-width:1000px;margin:0 auto;padding:24px;line-height:1.9;color:#222}}
h1{{color:#1f4e78;border-bottom:3px solid #1f4e78;padding-bottom:8px}}
h2{{color:#1f4e78;margin-top:32px}}
table{{width:100%;border-collapse:collapse;font-size:13px;margin:12px 0}}
th{{background:#1f4e78;color:#fff;padding:7px;text-align:right}}
td{{padding:6px 7px;border-bottom:1px solid #e3e3e3}}
tr:nth-child(even){{background:#f7f9fc}}
.kpi{{display:flex;flex-wrap:wrap;gap:12px;margin:18px 0}}
.kpi div{{background:#eef3f9;border-right:4px solid #1f4e78;padding:10px 14px;border-radius:4px;min-width:140px}}
.kpi b{{display:block;font-size:22px;color:#1f4e78}}
.note{{background:#fff8e1;border-right:4px solid #f0ad4e;padding:12px 16px;border-radius:4px}}
.ok{{background:#eef8ef;border-right:4px solid #3cb44b;padding:12px 16px;border-radius:4px}}
</style></head><body>
<h1>داده‌های منطقه ۱۸ شهرداری تهران</h1>
<p>تاریخ تهیه: {date.today().isoformat()} — منبع: OpenStreetMap (مجوز ODbL)</p>
<div class="kpi">
<div><b>{stats['total']:,}</b>رکورد</div>
<div><b>{stats['named']:,}</b>دارای نام</div>
<div><b>{stats['streets']:,}</b>قطعه خیابان</div>
<div><b>{analysis['zones']}</b>ناحیه</div>
<div><b>{analysis['neighborhoods']}</b>محله</div>
<div><b>{DISTRICT_KM2}</b>کیلومترمربع</div>
</div>
<h2>۱. روش کار</h2>
<p>داده‌ها از پایگاه داده آزاد OpenStreetMap گرفته شده‌اند. مرز منطقه ۱۸ از رابطه اداری ۶۷۲۹۵۰۳
استخراج شد و همه عوارض نقطه‌ای، خطی و سطحی که داخل این چندضلعی هستند انتخاب شدند.
سپس داده‌ها پاک‌سازی، یکسان‌سازی و دسته‌بندی شدند.</p>
<div class="ok"><b>اتصال مکانی:</b> هر {stats['total']:,} رکورد با پیوند نقطه‌در‌چندضلعی به
ناحیه و محله وصل شد ({analysis['with_neighborhood']:,} رکورد). هیچ رکوردی بی‌محله نماند.</div>
<h2>۲. تعداد رکورد به تفکیک گروه</h2>
<table><tr><th>گروه</th><th>تعداد</th><th>سهم</th></tr>{grows}</table>
<h2>۳. پرتکرارترین انواع</h2>
<table><tr><th>گروه</th><th>نوع</th><th>تعداد</th><th>نمودار</th></tr>{crows}</table>
<h2>۴. خیابان‌های اصلی</h2>
<table><tr><th>#</th><th>نام خیابان</th><th>طول (کیلومتر)</th><th></th></tr>{srows}</table>
<h2>۵. نواحی و محله‌ها</h2>
<table><tr><th>نام</th><th>سطح</th><th>مساحت (کیلومترمربع)</th><th>ناحیه</th></tr>{arearows}</table>
<h2>۶. تحلیل محله‌ها</h2>
<table><tr><th>محله</th><th>ناحیه</th><th>مساحت</th><th>رکورد</th><th>رکورد در کیلومترمربع</th>
<th>دارای نام</th><th>داروخانه</th><th>مدرسه</th><th>فاصله تا داروخانه (متر)</th>
<th>فاصله تا مدرسه (متر)</th></tr>{nrows}</table>
<p><b>بیشترین تراکم رکورد:</b> {names(best_density, 'pois_per_km2')}.</p>
<p><b>کمترین سهم رکوردهای دارای نام:</b> {names(worst_named, 'named_pct')}.</p>
<p><b>دورترین محله از داروخانه:</b> {names(far_pharmacy, 'nearest_pharmacy_m')}.</p>
<p><b>بیشترین کاربری صناعتی:</b> {names(industrial_top, 'industrial')}. ناحیه ۵ (غرب منطقه) قطب صناعتی است.</p>
<h2>۷. تحلیل شکاف خدمات</h2>
<p>فاصلهٔ هر نقطه از محله تا نزدیک‌ترین «خدمت کلیدی» سنجیده شد: مدرسه، داروخانه/درمانگاه/بیمارستان،
پارک/زمین بازی، سوپرمارکت/بقالی، بانک/خودپرداز و محل عبادت. نمونه‌ها روی شبکهٔ ۱۰۰ متری داخل
هر محله گرفته شدند و فاصله مستقیم است. پوشش ۸۰۰ متر برای کل منطقه {ACC['district_cov800']}٪ است.</p>
<table><tr><th>محله</th><th>ناحیه</th><th>پوشش ۴۰۰ متر</th><th>پوشش ۸۰۰ متر</th>
<th>خدمت کلیدی</th><th>به‌ازای ۱۰۰۰ نفر</th><th>وضعیت</th></tr>{gaprows}</table>
<p><b>آستانه:</b> شکاف شدید یعنی پوشش ۸۰۰ متر کمتر از ۷۵٪. شکاف متوسط یعنی پوشش ۸۰۰ متر کمتر
از ۹۰٪ یا پوشش ۴۰۰ متر کمتر از ۷۵٪. بقیه بدون شکاف.</p>
<h2>۸. تراکم به‌ازای جمعیت</h2>
<p>جمعیت هر محله از جدول محلات شهرداری تهران گرفته شد (نزدیک سرشماری ۱۳۹۵، منبع data.tehran.ir).
جمع ۱۵ محله {ACC['population']:,} نفر است. مرکز آمار برای کل منطقه در ۱۳۹۵ عدد ۴۱۹٬۸۸۲ نفر را
داده است. میانگین منطقه {ACC['key_per_1000']} خدمت کلیدی به‌ازای ۱۰۰۰ نفر است.</p>
<table><tr><th>محله</th><th>جمعیت</th><th>نفر در کیلومترمربع</th><th>همهٔ امکانات</th>
<th>خدمات کلیدی</th><th>خدمت کلیدی به‌ازای ۱۰۰۰ نفر</th></tr>{poprows}</table>
<h2>۹. شاخص پیاده‌روی</h2>
<p>شاخص از سه جزء ساخته شد: دسترسی شبکه‌ای به خدمت (وزن ۰٫۴)، تراکم تقاطع سه‌راه و بیشتر
(وزن ۰٫۳، هدف ۸۰ تقاطع در کیلومترمربع) و سهم طول معابر پیاده (وزن ۰٫۳، هدف ۱۵٪).</p>
<p>بن‌بست یعنی گره انتهایی معبر که به هیچ معبر دیگری وصل نیست. گرافی که ساخته شد همهٔ راه‌های
OSM را دارد، هم نام‌دار و هم بی‌نام. گره‌هایی که فقط یک اتصال دارند ولی به معبر دیگری نزدیک‌تر
از ۶ متر هستند (تقاطع ثبت‌نشده)، گره‌های با قطعهٔ کوتاه‌تر از ۱۰ متر، راه‌های پارکینگ و راه‌های
بریده‌شده شمرده نمی‌شوند. از {ACC['dead_ends']['raw_one_link_nodes']:,} گره با یک اتصال،
{ACC['dead_ends']['real_dead_ends']:,} بن‌بست واقعی ماند. فقط
{ACC['dead_ends']['near_neighborhood_boundary']} مورد نزدیک مرز محله است، پس گره‌های مرزی
سبب شمار زیاد نبودند.</p>
<table><tr><th>محله</th><th>شاخص (۰ تا ۱۰۰)</th><th>سهم معابر پیاده</th>
<th>تقاطع در کیلومترمربع</th><th>بن‌بست در کیلومترمربع</th>
<th>میانگین زمان پیاده (دقیقه)</th></tr>{walkrows}</table>
<h2>۱۰. محدودهٔ دسترسی زمانی</h2>
<p>زمان پیاده روی شبکهٔ معابر با سرعت ۸۰ متر در دقیقه محاسبه شد (دایکسترا از همهٔ خدمات کلیدی).
درصد مساحت محله که در ۵، ۱۰ و ۱۵ دقیقه به یک خدمت کلیدی می‌رسد:</p>
<table><tr><th>محله</th><th>۵ دقیقه</th><th>۱۰ دقیقه</th><th>۱۵ دقیقه</th>
<th>میانگین زمان (دقیقه)</th></tr>{timerows}</table>
<h2>۱۱. شاخص عدالت دسترسی</h2>
<p>این شاخص کمبود دسترسی (۰٫۵)، کمبود ظرفیت خدمت به‌ازای جمعیت (۰٫۳) و اندازهٔ جمعیت (۰٫۲)
را ترکیب می‌کند. عدد بزرگ‌تر یعنی اولویت بیشتر برای تخصیص منابع.</p>
<table><tr><th>رتبه</th><th>محله</th><th>جمعیت</th><th>پوشش ۸۰۰ متر</th>
<th>خدمت به‌ازای ۱۰۰۰ نفر</th><th>شاخص عدالت</th></tr>{eqrows}</table>
<h2>۱۲. خوشه‌های تجاری</h2>
<p>برای هر خیابان نام‌دار، شمار امکانات و خدمات در ۶۰ متری و تراکم آن در کیلومتر محاسبه شد.
{len(CORR)} خیابان برتر:</p>
<table><tr><th>رتبه</th><th>خیابان</th><th>طول (کیلومتر)</th><th>خدمت در ۶۰ متری</th>
<th>خدمت در کیلومتر</th></tr>{corrrows}</table>
<h2>۱۳. حمل‌ونقل عمومی</h2>
<p>در OpenStreetMap این منطقه {ACC['transit_points']} نقطهٔ حمل‌ونقل عمومی دارد. بیشتر آن‌ها
ایستگاه اتوبوس با برچسب <code>public_transport=platform</code> هستند. ایستگاه مترو «نعمت آباد»
در محلهٔ شهید رجایی است.</p>
<table><tr><th>محله</th><th>تعداد ایستگاه</th><th>پوشش ۴۰۰ متر</th><th>پوشش ۸۰۰ متر</th></tr>{trrows}</table>
<h2>۱۴. لایهٔ حرارتی امکانات</h2>
<p>منطقه به {ACC['cells']} سلول ۲۰۰ متری تقسیم شد. برای هر سلول، همهٔ امکانات و خدمات در ۶۰۰ متری
با وزن گروه و کرنل گاوسی (سیگما ۳۰۰ متر) جمع شدند. نتیجه به ۰ تا ۱۰۰ مقیاس شد.
همین سلول‌ها زمان پیاده تا نزدیک‌ترین خدمت را هم دارند. هر دو لایه در
<code>region18_map.html</code> با کلید لایه قابل نمایش است.</p>
<h2>۱۵. کیفیت داده</h2>
<table>
<tr><th>شاخص</th><th>تعداد</th></tr>
<tr><td>دارای نام</td><td>{stats['named']:,} از {stats['total']:,}</td></tr>
<tr><td>بدون نام</td><td>{stats['unnamed']:,}</td></tr>
<tr><td>تلفن خام</td><td>{stats['with_phone']:,}</td></tr>
<tr><td>تلفن یکسان‌شده و معتبر</td><td>{stats['with_phone_valid']:,}</td></tr>
<tr><td>وبگاه خام</td><td>{stats['with_web']:,}</td></tr>
<tr><td>وبگاه معتبر</td><td>{stats['with_web_valid']:,}</td></tr>
<tr><td>ساعت کاری خام</td><td>{stats['with_hours']:,}</td></tr>
<tr><td>ساعت کاری قابل تجزیه</td><td>{stats['with_hours_parsed']:,}</td></tr>
<tr><td>رکورد ۲۴ ساعته</td><td>{stats['with_247']:,}</td></tr>
<tr><td>آدرس خیابان</td><td>{stats['with_addr']:,}</td></tr>
<tr><td>نوع یکتای دسته‌بندی</td><td>{stats['categories']}</td></tr>
</table>
<h2>۱۶. محدودیت‌ها</h2>
<div class="note">
<p><b>این داده از گوگل مپ نیست.</b> استخراج انبوه از Google Maps با شرایط استفاده گوگل مغایر است و
فقط با Places API و هزینه پرداختی انجام می‌شود. داده بالا از OpenStreetMap است که آزاد است.</p>
<p>پوشش OpenStreetMap در تهران کامل نیست: {stats['with_phone_valid']:,} رکورد از {stats['total']:,}
شماره تلفن دارد.
ناحیه ۵ در OSM یک محله دارد (خلیج فارس)، پس مرز ناحیه و محله یکی است؛ این بررسی
در `data/areas_18_clean_report.json` ثبت شده است.
محله اسماعیل آباد بیرون از مرز منطقه افتاده و در لایه محله‌ها نیست.</p>
<p>جمعیت محله‌ها از جدول شهرداری («نزدیک سال ۹۵») است، نه سرشماری نقطه‌به‌نقطه. جمع آن با
عدد مرکز آمار ۱۳۹۵ حدود ۶۳۳ نفر اختلاف دارد. در OSM محلهٔ «حسینی» سه محلهٔ شهرداری
(فردوس، نوروزآباد، یافت آباد شمالی) را در یک چندضلعی دارد؛ جمعیت آن‌ها با هم جمع شده است.
همین موضوع برای «خلیج فارس» (شمالی و جنوبی) هم هست.</p>
<p>زمان پیاده روی شبکهٔ معابر OSM محاسبه شده است. اگر پیاده‌رو در OSM ثبت نشده باشد، مسیر
کمی بلندتر می‌شود. فاصلهٔ ۴۰۰/۸۰۰ متر خط مستقیم است، نه مسیر شبکه.</p>
<p>ایستگاه اتوبوس در OSM کامل نیست و بیشتر با برچسب platform آمده است. پس پوشش حمل‌ونقل
عمومی کم‌برآورد است و برای برنامه‌ریزی باید با دادهٔ شرکت واحد جایگزین شود.</p>
<p>جمعیت در مقیاس ساختمان محاسبه نشد: در OSM این منطقه تعداد کمی ساختمان با مساحت دارد و
تعداد طبقه ثبت نشده است.</p>
</div>
<h2>۱۷. فایل‌های خروجی</h2>
<table>
<tr><th>فایل</th><th>محتوا</th></tr>
<tr><td>region18_pois.xlsx</td><td>کاربرگ اکسل: خلاصه، شیت هر گروه، محله‌ها، نواحی، فهرست انواع</td></tr>
<tr><td>region18_pois.csv</td><td>همه رکوردها با ناحیه و محله</td></tr>
<tr><td>region18_streets.csv</td><td>قطعات خیابان با طول، ناحیه و محله</td></tr>
<tr><td>region18_pois.geojson</td><td>لایه نقطه‌ای برای GIS</td></tr>
<tr><td>region18_areas.geojson</td><td>مرز نواحی و محله‌ها</td></tr>
<tr><td>region18_neighborhood_stats.csv</td><td>آمار و فاصله خدمات هر محله</td></tr>
<tr><td>region18_access.csv</td><td>جمعیت، شکاف خدمات، پیاده‌روی، عدالت دسترسی و کیفیت تماس هر محله</td></tr>
<tr><td>region18_heat_cells.geojson</td><td>سلول‌های ۲۰۰ متری حرارتی و زمان پیاده</td></tr>
<tr><td>region18_corridors.geojson</td><td>کریدورهای تجاری (خطوط خیابان)</td></tr>
<tr><td>region18_zone_stats.csv</td><td>آمار هر ناحیه</td></tr>
<tr><td>region18_taxonomy.csv</td><td>فهرست دوزبانه انواع</td></tr>
<tr><td>region18_map.html</td><td>نقشه تعاملی با فیلتر گروه و مرز محله‌ها</td></tr>
<tr><td>region18.gpkg</td><td>پایگاه GIS با پنج لایه</td></tr>
<tr><td>shp/</td><td>Shapefile لایه‌ها</td></tr>
</table>
</body></html>"""
open("out/region18_report.html", "w", encoding="utf-8").write(report)
print("report + map written; taxonomy rows:", len(tax_rows))
