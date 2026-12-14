"""Health-count correction for District 18 (2026-12).

Why
---
- 13 POI rows carry category_code "hospital", but 8 are building=hospital
  polygons inside the 5 real hospital compounds (Fayyaz Bakhsh x6, Imam Ali
  x1, Hakim Children x1, verified by polygon containment against the
  amenity=hospital ways). They double-count one facility and inflate zone 5
  "درمان" by 7 and zone 2 by 1.
- 1 dentist (node/11974057578) present in the PBF was missing from the POI
  table; added by 10b_fix18.py. A second candidate, clinic way/640595294
  (کلینیک تامین اجتماعی), centroid-read from the PBF handler, lies ~500 m
  north of the district boundary (outside every neighbourhood polygon),
  so it is NOT added: it is a neighbouring-district facility. Facilities
  just outside the border are not counted anywhere in this dataset.
- A full re-scan of data/iran.osm.pbf (amenity/healthcare pharmacy, clinic,
  hospital, doctors, dentist; building=hospital; Persian name search) finds
  no further health facilities inside the boundary: OSM really has only
  20 pharmacies and 10 clinics here. No independent free source is more
  complete (HOT/Iran Healthsites are OSM exports; aminkalan medical-area
  adds 3 duplicate hospital polygons; data.tehran.ir has no such layer),
  so the corrected counts stay a documented lower bound.

What it does
------------
1. Rewrites out/region18_pois.csv: drops the 8 building parts, appends the
   dentist (zone/neighbourhood from the area polygons).
2. Rewrites out/region18_pois.geojson with the same rows.
3. Prints before/after health counts per zone.

Run 12b_access18.py afterwards to rebuild cov400/cov800, equity_score and
priority_rank, and 13b_extra18.py for the service audit. 11b_gis.py then
rebuilds the GPKG/Shapefile layers (services.shp loses the 8 building parts).
The 8 dropped OSM ways stay in the land-use layer as buildings.
"""
import csv
import json
from shapely.geometry import Point, shape

POIS = "out/region18_pois.csv"
DUP = {"way/750777569", "way/970866688", "way/1080926048", "way/1080926050",
       "way/1080926051", "way/1080929059", "way/1080929060", "way/1152629908"}

areas = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]
NB = [(f["properties"]["name"], f["properties"].get("zone", ""), 11,
       shape(f["geometry"])) for f in areas if f["properties"]["level"] == "11"]
ZN = [(f["properties"]["name"], shape(f["geometry"])) for f in areas
      if f["properties"]["level"] == "10"]


def where(lon, lat):
    p = Point(lon, lat)
    nb = zn = ""
    for name, zone, _lvl, g in NB:
        if g.contains(p):
            nb, zn = name, zone
            break
    if not zn:
        for name, g in ZN:
            if g.contains(p):
                zn = name
                break
    return zn, nb


rows = list(csv.DictReader(open(POIS, encoding="utf-8-sig")))
fields = list(rows[0].keys())
before = sum(1 for r in rows if r["category_code"] == "hospital")
rows = [r for r in rows if r["osm_id"] not in DUP]
print("hospital rows %d -> %d (dropped %d building parts)"
      % (before, sum(1 for r in rows if r["category_code"] == "hospital"),
         before - sum(1 for r in rows if r["category_code"] == "hospital")))

ADD = [
    {"name": "دندانپزشکی درنیکا", "group": "سلامت و درمان",
     "category": "دندانپزشک", "category_en": "Dentist", "category_code": "dentist",
     "category_raw": "dentist", "lat": "35.6609972", "lon": "51.3400592",
     "osm_id": "node/11974057578", "other_tags": "amenity=dentist"},
]
have = {r["osm_id"] for r in rows}
for a in ADD:
    if a["osm_id"] in have:
        print("already present, skipped:", a["osm_id"])
        continue
    zn, nb = where(float(a["lon"]), float(a["lat"]))
    rec = {k: "" for k in fields}
    rec.update(a)
    rec["zone"], rec["neighborhood"] = zn, nb
    rec["has_name"] = "بله"
    rows.append(rec)
    print("added %s -> %s / %s" % (a["osm_id"], zn, nb))

with open(POIS, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fields)
    w.writeheader()
    w.writerows(rows)

feats = []
for r in rows:
    feats.append({"type": "Feature",
                  "properties": {k: r[k] for k in fields if k not in ("lat", "lon")},
                  "geometry": {"type": "Point",
                               "coordinates": [float(r["lon"]), float(r["lat"])]}})
json.dump({"type": "FeatureCollection", "features": feats},
          open("out/region18_pois.geojson", "w", encoding="utf-8"),
          ensure_ascii=False)

for code in ("pharmacy", "clinic", "hospital", "doctors", "dentist"):
    n = sum(1 for r in rows if r["category_code"] == code)
    print("%-10s %d" % (code, n))
from collections import Counter
print("health per zone:", Counter(r["zone"] for r in rows
      if r["category_code"] in ("pharmacy", "clinic", "hospital", "doctors")))
print("total rows:", len(rows))
