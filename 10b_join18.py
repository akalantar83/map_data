"""Join every record to its zone and neighbourhood, then compute local analysis."""
import csv
import json
from collections import Counter, defaultdict

from pyproj import Transformer
from shapely.geometry import Point, shape
from shapely.ops import transform

csv.field_size_limit(10 ** 7)

POI = "out/region18_pois.csv"
STREET = "out/region18_streets.csv"
AREAS = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]

units = []
for f in AREAS:
    p = f["properties"]
    units.append({"name": p["name"], "level": p["level"], "osm_id": p["osm_id"],
                  "zone": p.get("zone", ""), "geom": shape(f["geometry"]),
                  "area": shape(f["geometry"]).area})
zones = [u for u in units if u["level"] == "10"]
nbs = [u for u in units if u["level"] == "11"]
print("zones", len(zones), "neighbourhoods", len(nbs))


def pick(pt, pool):
    """Smallest unit that contains the point, else nearest unit."""
    inside = [u for u in pool if u["geom"].contains(pt) or u["geom"].touches(pt)]
    if inside:
        return min(inside, key=lambda u: u["area"]), 0.0
    near = min(pool, key=lambda u: u["geom"].distance(pt))
    return near, near["geom"].distance(pt)


def locate(lat, lon):
    pt = Point(lon, lat)
    z, zd = pick(pt, zones)
    n, nd = pick(pt, nbs)
    return z["name"], n["name"], max(zd, nd)


# ------------------------------------------------------------------- points
rows = list(csv.DictReader(open(POI, encoding="utf-8-sig")))
fields = list(rows[0].keys())
if "zone" not in fields:
    i = fields.index("lon") + 1
    fields[i:i] = ["zone", "neighborhood"]
outside = []
for r in rows:
    z, n, dist = locate(float(r["lat"]), float(r["lon"]))
    r["zone"], r["neighborhood"] = z, n
    if dist > 0:
        outside.append((r["osm_id"], round(dist * 111000)))
with open(POI, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
print("pois", len(rows), "assigned by nearest (outside all polygons):", len(outside))

# ------------------------------------------------------------------ streets
srows = list(csv.DictReader(open(STREET, encoding="utf-8-sig")))
sfields = list(srows[0].keys())
if "zone" not in sfields:
    i = sfields.index("highway") + 1
    sfields[i:i] = ["zone", "neighborhood"]
for r in srows:
    z, n, _ = locate(float(r["lat"]), float(r["lon"]))
    r["zone"], r["neighborhood"] = z, n
with open(STREET, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=sfields, extrasaction="ignore")
    w.writeheader()
    w.writerows(srows)

# --------------------------------------------------------------- geo layers
feats = []
for r in rows:
    feats.append({"type": "Feature",
                  "geometry": {"type": "Point", "coordinates": [float(r["lon"]), float(r["lat"])]},
                  "properties": {k: r.get(k, "") for k in (
                      "name", "name_en", "group", "category", "category_en", "category_code",
                      "zone", "neighborhood", "phone_norm", "website_norm", "opening_hours",
                      "addr:street", "osm_id")}})
json.dump({"type": "FeatureCollection", "features": feats},
          open("out/region18_pois.geojson", "w"), ensure_ascii=False)

# ---------------------------------------------------------------- analysis
_TRANS = Transformer.from_crs("EPSG:4326", "EPSG:32639", always_xy=True)
TO_UTM = _TRANS.transform


def utm(g):
    return transform(TO_UTM, g)


SERVICES = {
    "pharmacy": ("داروخانه", {"pharmacy"}),
    "school": ("مدرسه", {"school", "school_building", "kindergarten"}),
    "clinic": ("درمانگاه و بیمارستان", {"clinic", "hospital", "doctors"}),
    "park": ("پارک و زمین بازی", {"park", "garden", "playground"}),
    "mosque": ("محل عبادت", {"mosque", "place_of_worship"}),
    "bank": ("بانک و خودپرداز", {"bank", "atm"}),
    "supermarket": ("سوپرمارکت و بقالی", {"supermarket", "convenience"}),
    "industrial": ("کاربری صناعتی", {"industrial"}),
}

pts_utm = {}
for r in rows:
    x, y = _TRANS.transform(float(r["lon"]), float(r["lat"]))
    pts_utm.setdefault(r["category_code"], []).append((x, y, r))


def nearest(px, py, code_set, limit=None):
    best, n = None, 0
    for code in code_set:
        for x, y, _r in pts_utm.get(code, []):
            d = ((x - px) ** 2 + (y - py) ** 2) ** 0.5
            if best is None or d < best:
                best = d
            if d <= 1000:
                n += 1
    return (round(best) if best is not None else "", n)


def stat_block(unit):
    g = utm(unit["geom"])
    cx, cy = g.representative_point().x, g.representative_point().y
    sub = [r for r in rows if r["neighborhood"] == unit["name"]] if unit["level"] == "11" \
        else [r for r in rows if r["zone"] == unit["name"]]
    named = sum(1 for r in sub if r["name"])
    out = {"name": unit["name"], "level_fa": "ناحیه" if unit["level"] == "10" else "محله",
           "zone": unit.get("zone", ""), "area_km2": round(abs(g.area) / 1e6, 3),
           "pois": len(sub), "named": named,
           "named_pct": round(named / len(sub) * 100, 1) if sub else 0,
           "pois_per_km2": round(len(sub) / (abs(g.area) / 1e6), 1) if g.area else 0}
    for key, (_fa, codes) in SERVICES.items():
        out[key] = sum(1 for r in sub if r["category_code"] in codes)
    out["nearest_school_m"], out["schools_1km"] = nearest(cx, cy, SERVICES["school"][1])
    out["nearest_pharmacy_m"], out["pharmacies_1km"] = nearest(cx, cy, SERVICES["pharmacy"][1])
    out["nearest_clinic_m"], out["clinics_1km"] = nearest(cx, cy, SERVICES["clinic"][1])
    return out


nb_stats = [stat_block(u) for u in nbs]
zone_stats = [stat_block(u) for u in zones]

nb_fields = ["name", "zone", "area_km2", "pois", "named", "named_pct", "pois_per_km2",
             "pharmacy", "school", "clinic", "park", "mosque", "bank", "supermarket",
             "industrial", "nearest_school_m", "schools_1km", "nearest_pharmacy_m",
             "pharmacies_1km", "nearest_clinic_m", "clinics_1km"]
zone_fields = ["name", "area_km2", "pois", "named", "named_pct", "pois_per_km2",
               "pharmacy", "school", "clinic", "park", "mosque", "bank", "supermarket",
               "industrial", "nearest_school_m", "schools_1km", "nearest_pharmacy_m",
               "pharmacies_1km", "nearest_clinic_m", "clinics_1km"]

with open("out/region18_neighborhood_stats.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=nb_fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(nb_stats)
with open("out/region18_zone_stats.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=zone_fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(zone_stats)

# by-neighbourhood category counts (for the report)
top_in_nb = {}
for n in nb_stats:
    c = Counter((r["group"], r["category"]) for r in rows if r["neighborhood"] == n["name"])
    top_in_nb[n["name"]] = c.most_common(5)

district = {
    "pois": len(rows), "pois_per_km2": round(len(rows) / 38.158, 1),
    "named": sum(1 for r in rows if r["name"]),
    "assigned_by_nearest": len(outside),
    "max_outside_m": max((d for _o, d in outside), default=0),
    "streets": len(srows),
    "with_zone": sum(1 for r in rows if r["zone"]),
    "with_neighborhood": sum(1 for r in rows if r["neighborhood"]),
    "neighborhoods": len(nbs), "zones": len(zones),
    "top_in_neighborhood": top_in_nb,
}
json.dump(district, open("data/analysis.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in district.items() if k != "top_in_neighborhood"},
                 ensure_ascii=False, indent=1))
