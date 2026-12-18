"""School/civic correction for District 18 (2026-12), after the health fix.

Evidence (full re-scan of data/iran.osm.pbf, 2026-12)
----------------------------------------------------
Schools: 102 amenity=school objects + 33 building=school ways inside the
boundary. 31 of the building=school polygons lie 100% inside an
amenity=school compound (polygon containment, same test as the hospital
fix in 10b_fix18.py); they are building parts, not schools. The POI table
counted every part: 134 "school" rows for 103 real schools (102 amenity +
1 standalone building=school way/965044744 in حسینی). The 31 parts are
dropped here (they stay in the land-use layer as buildings) and excluded
in 12b_access18.py / 13b_extra18.py via SCHOOL_BUILDING_DUP. The corrected
count is still a lower bound: kindergartens are 0 rows in OSM here and
private schools are only partly mapped; no independent free school layer
covers the district (aminkalan education-center adds only 16 polygons,
a subset, already reflected in OSM counts).

Civic: 5 amenity=townhall ways exist in the PBF, but the POI table kept 4;
way/547187636 «شهرداری منطقه ۱۸» (the district office) was missing and is
added here. police=10, fire_station=5, post_office=1 match the scan
exactly; post_office=1 is certainly an undercount of real postal service
points, so civic counts stay a documented lower bound.

Bank / bakery: the scan finds exactly the POI counts (46 bank, 21 atm,
32 bakery; no tagged object missing from the POI table, no extra POI
row). Two bank-name nodes are closed branches (disused:amenity=bank:
بانک صادرات node/2484981345, بانک ملی node/2585456128) and one «بانک سپه»
node/11883820446 is a bus stop 45 m from the real branch; none is a live
facility, so counts do not change. That proves only "OSM has no more",
not "the district really has only these": small bakeries and some
branches/ATMs are unmapped in OSM, and no independent free layer covers
them (aminkalan has no bank/bakery layer). Bank and bakery counts stay a
documented lower bound; see README.

What it does
------------
1. Rewrites out/region18_pois.csv: drops the 31 school building parts,
   appends the missing district townhall way/547187636
   (zone/neighbourhood from the area polygons).
2. Rewrites out/region18_pois.geojson with the same rows.
3. Prints before/after counts. Idempotent; respects 10b_fix18.py edits.

Run 12b_access18.py afterwards (school coverage, equity), then
05b_export18.py, 11b_gis.py and 13b_extra18.py.
"""
import csv
import json
from collections import Counter
from shapely.geometry import Point, shape

POIS = "out/region18_pois.csv"

# building=school polygons fully inside an amenity=school compound
# (containment frac=1.00 verified 2026-12, tmp_school_contain.py).
SCHOOL_BUILDING_DUP = {
    "way/506080550", "way/506101685", "way/506101686", "way/506101688",
    "way/506101691", "way/506184189", "way/506184190", "way/506184191",
    "way/506184192", "way/506184194", "way/600888927", "way/796343538",
    "way/965044746", "way/965044747", "way/965044748", "way/965044757",
    "way/965044758", "way/1032984519", "way/1032984520", "way/1125271606",
    "way/1161055471", "way/1161395715", "way/1207408524", "way/1207410779",
    "way/1207410781", "way/1260679848", "way/1384136670", "way/1384136674",
    "way/1384136675", "way/1431238011", "way/1431238013",
}

ADD = [{
    "osm_id": "way/547187636", "name": "شهرداری منطقه ۱۸",
    "group": "اداری و عمومی", "category": "شهرداری",
    "category_en": "Townhall", "category_code": "townhall",
    "category_raw": "townhall", "lat": "35.6495231", "lon": "51.3489756",
    "other_tags": "amenity=townhall",
}]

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
before = Counter(r["category_code"] for r in rows)
rows = [r for r in rows if r["osm_id"] not in SCHOOL_BUILDING_DUP]
print("school rows %d -> %d (dropped %d building parts)" % (
    before["school"],
    sum(1 for r in rows if r["category_code"] == "school"),
    before["school"] - sum(1 for r in rows if r["category_code"] == "school")))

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

for code in ("school", "kindergarten", "bank", "atm", "bakery",
             "post_office", "police", "fire_station", "townhall"):
    n = sum(1 for r in rows if r["category_code"] == code)
    print("%-14s %d -> %d" % (code, before[code], n))
print("school per zone:", Counter(r["zone"] for r in rows
      if r["category_code"] == "school"))
print("total rows:", len(rows))
