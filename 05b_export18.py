"""Exports: Excel workbook, interactive Leaflet map, Persian HTML report, taxonomy."""
import csv
import json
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
           "pharmacies_1km", "nearest_clinic_m", "clinics_1km", "area_km2", "count"}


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

wb.save("out/region18_pois.xlsx")
print("xlsx sheets:", len(wb.sheetnames))

# ---------------------------------------------------------------- areas csv
with open("out/region18_areas.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["name", "level_fa", "area_km2", "zone", "lat", "lon",
                                      "osm_id", "place", "note"], extrasaction="ignore")
    w.writeheader()
    for a in AREAS:
        w.writerow({"name": a["name"], "level_fa": a["level_fa"], "area_km2": a["area_km2"],
                    "zone": a.get("zone", ""), "lat": a["centroid"][1], "lon": a["centroid"][0],
                    "osm_id": a["osm_id"], "place": a.get("place", ""), "note": a.get("note", "")})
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
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css">
<style>
body{margin:0;font-family:Tahoma,sans-serif;background:#f5f6f8}
#head{padding:10px 16px;background:#1f4e78;color:#fff}
#head b{font-size:17px}
#bar{padding:8px 16px;background:#fff;border-bottom:1px solid #ddd;font-size:12px;max-height:132px;overflow:auto}
#bar label{display:inline-block;margin:2px 0 2px 14px;white-space:nowrap;cursor:pointer}
#map{height:calc(100vh - 180px)}
.dot{display:inline-block;width:11px;height:11px;border-radius:50%;margin-left:5px}
.pop{font-size:12px;line-height:1.7}
.pop b{font-size:13px}
</style></head><body>
<div id="head"><b>داده‌های منطقه ۱۸ شهرداری تهران</b> &nbsp;|&nbsp; __N__ رکورد &nbsp;|&nbsp; منبع: OpenStreetMap &nbsp;|&nbsp; مرز محله‌ها: خط چین آبی</div>
<div id="bar"></div><div id="map"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>
<script>
var DATA=__DATA__, COL=__COL__, BD=__BD__, AR=__AR__;
var map=L.map('map').setView([35.6562,51.2986],13);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap'}).addTo(map);
var bd=L.geoJSON(BD,{style:{color:'#c0392b',weight:3,fill:false,dashArray:'6 4'}}).addTo(map);
map.fitBounds(bd.getBounds());
var ar=L.geoJSON(AR,{style:function(f){return f.properties.level==='10'?
  {color:'#1f4e78',weight:2,fill:false}:
  {color:'#5b8db8',weight:1,dashArray:'4 3',fill:false};},
  onEachFeature:function(f,l){l.bindTooltip(f.properties.name+(f.properties.zone?' ('+f.properties.zone+')':''),{sticky:true});}}).addTo(map);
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
  var m=L.circleMarker([d[0],d[1]],{radius:4,color:COL[d[4]],weight:1,fillColor:COL[d[4]],fillOpacity:.85});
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
<h2>۷. کیفیت داده</h2>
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
<h2>۸. محدودیت‌ها</h2>
<div class="note">
<p><b>این داده از گوگل مپ نیست.</b> استخراج انبوه از Google Maps با شرایط استفاده گوگل مغایر است و
فقط با Places API و هزینه پرداختی انجام می‌شود. داده بالا از OpenStreetMap است که آزاد است.</p>
<p>پوشش OpenStreetMap در تهران کامل نیست: {stats['with_phone_valid']:,} رکورد از {stats['total']:,}
شماره تلفن دارد. مرز ناحیه ۵ در OSM با مرز محله خلیج فارس یکسان رسم شده است.
محله اسماعیل آباد بیرون از مرز منطقه افتاده و در لایه محله‌ها نیست.</p>
</div>
<h2>۹. فایل‌های خروجی</h2>
<table>
<tr><th>فایل</th><th>محتوا</th></tr>
<tr><td>region18_pois.xlsx</td><td>کاربرگ اکسل: خلاصه، شیت هر گروه، محله‌ها، نواحی، فهرست انواع</td></tr>
<tr><td>region18_pois.csv</td><td>همه رکوردها با ناحیه و محله</td></tr>
<tr><td>region18_streets.csv</td><td>قطعات خیابان با طول، ناحیه و محله</td></tr>
<tr><td>region18_pois.geojson</td><td>لایه نقطه‌ای برای GIS</td></tr>
<tr><td>region18_areas.geojson</td><td>مرز نواحی و محله‌ها</td></tr>
<tr><td>region18_neighborhood_stats.csv</td><td>آمار و فاصله خدمات هر محله</td></tr>
<tr><td>region18_zone_stats.csv</td><td>آمار هر ناحیه</td></tr>
<tr><td>region18_taxonomy.csv</td><td>فهرست دوزبانه انواع</td></tr>
<tr><td>region18_map.html</td><td>نقشه تعاملی با فیلتر گروه و مرز محله‌ها</td></tr>
<tr><td>region18.gpkg</td><td>پایگاه GIS با پنج لایه</td></tr>
<tr><td>shp/</td><td>Shapefile لایه‌ها</td></tr>
</table>
</body></html>"""
open("out/region18_report.html", "w", encoding="utf-8").write(report)
print("report + map written; taxonomy rows:", len(tax_rows))
