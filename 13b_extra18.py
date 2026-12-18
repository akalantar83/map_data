"""Built-up density, transit stops and key-service audit for District 18.

Outputs
  data/raw_landuse.jsonl           landuse/building polygons read from the PBF
  out/region18_landuse.geojson     built-up and open-space polygons
  out/region18_density.csv         density on built-up land per neighbourhood
  out/region18_transit.geojson     bus, metro and rail stops
  out/shp/transit_stops.shp        same stops as Shapefile
  out/region18_transit.csv         stops and 400 m coverage per neighbourhood
  data/tehran_bus/                 official municipality bus-stop layer
  out/region18_service_audit.csv   key services per zone against population

Method
  - Land use comes from OSM (landuse, natural, leisure, aeroway, building) inside
    the district bbox. Closed ways only; multipolygon relations are not used.
  - Built-up = mapped land that holds people or work. Open space = park, farm,
    wood, water. Area with no landuse tag stays "unmapped" and is reported.
  - Transit stops = nodes or closed ways tagged as platform, bus stop, station,
    tram stop, halt, subway entrance or bus station, merged at 30 m.
  - Official bus stops come from the Tehran municipality G06_Buss_Station layer,
    which is published on data.tehran.ir. The layer is read from a free mirror
    (github.com/mttaherpoor/Tehran-gdbs) and downloaded on first run.
  - Official stops stay in the list when no OSM stop is within 30 m. They carry
    source "شهرداری" and the municipality station code.
  - Coverage is straight-line distance on a 100 m grid, like the access analysis.
"""
import csv
import glob
import json
import math
import os
import urllib.request
import zipfile
from collections import Counter, defaultdict

import fiona
import osmium
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import from_bounds as win_from_bounds, transform as win_transform
from shapely import STRtree
from shapely.geometry import Point, Polygon, mapping, shape
from shapely.ops import transform as sh_transform
from shapely import union_all
from pyproj import Transformer

WGS = "EPSG:4326"
UTM = "EPSG:32639"
FWD = Transformer.from_crs(WGS, UTM, always_xy=True)
BACK = Transformer.from_crs(UTM, WGS, always_xy=True)

# Official bus stops: Tehran municipality layer G06_Buss_Station from data.tehran.ir.
# The site is not reachable from every network, so the mirror below is used.
BUS_URL = ("https://raw.githubusercontent.com/mttaherpoor/Tehran-gdbs/main/"
           "From%20Data.Tehran.ir.gdb.zip")
BUS_DIR = "data/tehran_bus/From Data.Tehran.ir.gdb"
SAMPLE_M = 100.0

BUILT_LU = {"residential", "commercial", "industrial", "retail", "institutional",
            "education", "military", "railway", "garages", "construction", "landfill",
            "quarry", "religious", "depot", "port", "brownfield"}
OPEN_LU = {"forest", "meadow", "farmland", "orchard", "grass", "recreation_ground",
           "village_green", "allotments", "cemetery", "greenfield", "conservation"}
OPEN_NAT = {"wood", "scrub", "grassland", "water", "wetland", "bare_rock", "sand",
            "beach", "heath", "glacier"}
OPEN_LEI = {"park", "pitch", "garden", "golf_course", "nature_reserve", "common"}

TRANSIT_TAGS = {
    ("public_transport", "platform"): "سکو",
    ("public_transport", "station"): "ایستگاه",
    ("public_transport", "stop_position"): "محل توقف",
    ("highway", "bus_stop"): "ایستگاه اتوبوس",
    ("railway", "station"): "ایستگاه راه‌آهن",
    ("railway", "halt"): "ایستگاه راه‌آهن",
    ("railway", "tram_stop"): "ایستگاه تراموا",
    ("railway", "platform"): "سکو",
    ("amenity", "bus_station"): "پایانه اتوبوس",
}

BBOX = json.load(open("data/bbox.json", encoding="utf-8"))
M = 0.002
MINLON, MINLAT = BBOX["minlon"] - M, BBOX["minlat"] - M
MAXLON, MAXLAT = BBOX["maxlon"] + M, BBOX["maxlat"] + M

# ------------------------------------------------------------------- pbf read
landuse, transit = [], []
lu_count = Counter()


def kind_of(tags):
    lu = tags.get("landuse")
    if lu in BUILT_LU:
        return "built"
    if lu in OPEN_LU:
        return "open"
    if tags.get("natural") in OPEN_NAT:
        return "open"
    if tags.get("leisure") in OPEN_LEI:
        return "open"
    if tags.get("aeroway") in ("aerodrome", "apron", "terminal"):
        return "built"
    if "building" in tags:
        return "built"
    return None


class H(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.bad = 0

    def node(self, n):
        if not (MINLON <= n.location.lon <= MAXLON and MINLAT <= n.location.lat <= MAXLAT):
            return
        for (k, v), fa in TRANSIT_TAGS.items():
            if n.tags.get(k) == v:
                transit.append({"name": n.tags.get("name", ""), "kind": fa,
                                "code": v, "osm_id": f"node/{n.id}",
                                "lon": n.location.lon, "lat": n.location.lat})
                return

    def way(self, t):
        tags = dict(t.tags)
        cls = kind_of(tags)
        if not cls:
            return
        try:
            coords = [(n.lon, n.lat) for n in t.nodes]
        except osmium.InvalidLocationError:
            self.bad += 1
            return
        if len(coords) < 4:
            return
        if not (MINLON <= coords[0][0] <= MAXLON and MINLAT <= coords[0][1] <= MAXLAT):
            return
        if coords[0] != coords[-1]:
            if tags.get("public_transport") == "platform" or tags.get("railway") == "platform":
                xs = [c[0] for c in coords]
                ys = [c[1] for c in coords]
                transit.append({"name": tags.get("name", ""), "kind": "سکو",
                                "code": "platform", "osm_id": f"way/{t.id}",
                                "lon": sum(xs) / len(xs), "lat": sum(ys) / len(ys)})
            return
        poly = Polygon(coords)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if poly.is_empty:
            return
        rec = {"osm_id": f"way/{t.id}", "class": cls, "name": tags.get("name", ""),
               "landuse": tags.get("landuse", ""), "building": tags.get("building", ""),
               "natural": tags.get("natural", ""), "leisure": tags.get("leisure", ""),
               "geometry": mapping(poly)}
        landuse.append(rec)
        lu_count[(cls, tags.get("landuse") or tags.get("building") or
                  tags.get("natural") or tags.get("leisure") or tags.get("aeroway"))] += 1


h = H()
h.apply_file("data/iran.osm.pbf", locations=True)
print("landuse ways:", len(landuse), "| unreadable locations:", h.bad,
      "| transit:", len(transit))

with open("data/raw_landuse.jsonl", "w", encoding="utf-8") as f:
    for r in landuse:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
json.dump({"type": "FeatureCollection",
           "features": [{"type": "Feature", "properties": {k: v for k, v in r.items()
                                                           if k != "geometry"},
                         "geometry": r["geometry"]} for r in landuse]},
          open("out/region18_landuse.geojson", "w", encoding="utf-8"), ensure_ascii=False)

# --------------------------------------------------------------- areas + pop
areas = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]
_dj = json.load(open("data/boundary_18.geojson", encoding="utf-8"))
DGEOM = shape(_dj["features"][0]["geometry"] if "features" in _dj else _dj["geometry"])


def official_bus(geom):
    """Bus stops of the Tehran municipality layer inside the district."""
    if not os.path.isdir(BUS_DIR):
        os.makedirs("data/tehran_bus", exist_ok=True)
        pack = "data/tehran_bus/source.zip"
        print("downloading official bus layer ...")
        urllib.request.urlretrieve(BUS_URL, pack)
        with zipfile.ZipFile(pack) as z:
            z.extractall("data/tehran_bus")
        os.remove(pack)
    stops = []
    with fiona.open(BUS_DIR, layer="G06_Buss_Station") as src:
        for f in src:
            g = shape(f["geometry"])
            lon, lat = BACK.transform(g.x, g.y)
            if not geom.contains(Point(lon, lat)):
                continue
            p = f["properties"]
            stops.append({"name": (p.get("NAME") or "").strip(),
                          "kind": "ایستگاه اتوبوس",
                          "code": str(p.get("STATIONCOD") or ""),
                          "lines": (p.get("LINESTATIO") or "").strip(),
                          "brt": (p.get("BRT") or "").strip(),
                          "lon": lon, "lat": lat})
    return stops
access = {r["name"]: r for r in
          csv.DictReader(open("out/region18_access.csv", encoding="utf-8-sig"))}
nbs = []
for f in areas:
    p = f["properties"]
    if p["level"] != "11":
        continue
    g = shape(f["geometry"])
    nbs.append({"name": p["name"], "zone": p.get("zone", ""), "wgs": g,
                "utm": sh_transform(FWD.transform, g), "area_km2": p["area_km2"],
                "pop": int(float(access[p["name"]]["population"] or 0))})

built_polys, open_polys = [], []
for r in landuse:
    g = sh_transform(FWD.transform, shape(r["geometry"]))
    (built_polys if r["class"] == "built" else open_polys).append(g)
BUILT_U = union_all(built_polys) if built_polys else None
OPEN_U = union_all(open_polys) if open_polys else None
if BUILT_U and OPEN_U:
    OPEN_U = OPEN_U.difference(BUILT_U)

# GHSL built-up surface: each 100 m cell holds the built area in square metres.
# It covers the whole district, so it is the base for built-up density.
DSETS = [rasterio.open(p) for p in sorted(glob.glob("data/ghsl/*.tif"))]
if not DSETS:
    raise SystemExit("no GHSL tile in data/ghsl/")


def ghsl_of(geom):
    built_m2, settled_m2, cell_m2 = 0.0, 0.0, None
    gb = geom.bounds
    for ds in DSETS:
        b = ds.bounds
        if gb[2] < b.left or gb[0] > b.right or gb[3] < b.bottom or gb[1] > b.top:
            continue
        win = win_from_bounds(*gb, transform=ds.transform).round_offsets().round_lengths()
        arr = ds.read(1, window=win, boundless=True, fill_value=0)
        tr = win_transform(win, ds.transform)
        m = geometry_mask([mapping(geom)], out_shape=arr.shape, transform=tr, invert=True)
        vals = arr[m]
        vals = vals[vals != 65535].astype("float64")
        built_m2 += float(vals.sum())
        if cell_m2 is None:
            lat = (gb[1] + gb[3]) / 2
            cell_m2 = abs(tr.a) * 111320 * math.cos(math.radians(lat)) * abs(tr.e) * 110574
        settled_m2 += float((vals > 0).sum()) * (cell_m2 or 0)
    return built_m2 / 1e6, settled_m2 / 1e6, cell_m2


rows, tot = [], defaultdict(float)
for n in nbs:
    a = n["utm"].area / 1e6
    b = (n["utm"].intersection(BUILT_U).area / 1e6) if BUILT_U else 0.0
    o = (n["utm"].intersection(OPEN_U).area / 1e6) if OPEN_U else 0.0
    b, o = min(b, a), min(o, max(0.0, a - b))
    gb, gs, cell = ghsl_of(n["wgs"])
    rows.append({"neighborhood": n["name"], "zone": n["zone"], "area_km2": round(a, 3),
                 "pop": n["pop"], "pop_density": round(n["pop"] / a, 1) if a else 0,
                 "osm_built_km2": round(b, 3),
                 "osm_built_share": round(100 * b / a, 1) if a else 0,
                 "osm_unmapped_share": round(100 * max(0.0, a - b - o) / a, 1) if a else 0,
                 "ghsl_built_km2": round(gb, 3),
                 "ghsl_built_share": round(100 * gb / a, 1) if a else 0,
                 "ghsl_settled_km2": round(gs, 3),
                 "ghsl_cell_m2": round(cell, 1) if cell else None,
                 "density_built": round(n["pop"] / gb, 1) if gb > 0.01 else None})
    for k in ("area_km2", "pop", "ghsl_built_km2"):
        tot[k] += rows[-1][k]

rows.sort(key=lambda r: r["zone"])
for key, col in (("pop_density", "rank_density_raw"),
                 ("density_built", "rank_density_built")):
    order = sorted([r for r in rows if r[key] is not None], key=lambda z: -z[key])
    for i, r in enumerate(order, 1):
        r[col] = i
COLS = ["neighborhood", "zone", "area_km2", "pop", "pop_density", "osm_built_km2",
        "osm_built_share", "osm_unmapped_share", "ghsl_built_km2", "ghsl_built_share",
        "ghsl_settled_km2", "ghsl_cell_m2", "density_built", "rank_density_raw",
        "rank_density_built"]
with open("out/region18_density.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, COLS)
    w.writeheader()
    w.writerows(rows)

print("landuse by class:", lu_count.most_common(8))
print("district: GHSL built %.2f km2 of %.2f km2 (%.1f%%)" %
      (tot["ghsl_built_km2"], tot["area_km2"],
       100 * tot["ghsl_built_km2"] / tot["area_km2"]))
print("%-18s %8s %8s %7s %9s %9s" %
      ("neighborhood", "area", "ghsl_b", "bld%", "dens_raw", "dens_built"))
for r in rows:
    print("%-18s %8.2f %8.2f %6.1f%% %9.0f %9s" %
          (r["neighborhood"], r["area_km2"], r["ghsl_built_km2"],
           r["ghsl_built_share"], r["pop_density"], r["density_built"]))

# ------------------------------------------------------------------- transit
# merge stops of the same place (platform + stop_position pairs sit close)
merged = []
tree = None
for t in transit:
    x, y = FWD.transform(t["lon"], t["lat"])
    p = Point(x, y)
    if tree is not None:
        hit = tree.query(p, predicate="dwithin", distance=30)
        if len(hit):
            i = int(hit[0])
            merged[i]["codes"].add(t["code"])
            if t["kind"] == "ایستگاه اتوبوس":
                merged[i]["kind"] = t["kind"]
            continue
    merged.append({"x": x, "y": y, "lon": t["lon"], "lat": t["lat"],
                   "name": t["name"], "kind": t["kind"], "codes": {t["code"]},
                   "osm_id": t["osm_id"], "src": "OSM"})
    tree = STRtree([Point(m["x"], m["y"]) for m in merged])
print("transit stops:", len(transit), "-> merged:", len(merged))

def kind_name(m):
    c = m["codes"]
    if "station" in c or "halt" in c:
        return "مترو یا راه‌آهن"
    if "bus_station" in c:
        return "پایانه اتوبوس"
    if "bus_stop" in c:
        return "ایستگاه اتوبوس"
    if "subway_entrance" in c or "tram_stop" in c:
        return "ورودی مترو یا تراموا"
    return "سکو"

for m in merged:
    m["kind"] = kind_name(m)
# drop stops that the bbox margin pulled in from neighbouring districts
merged = [m for m in merged if DGEOM.contains(Point(m["lon"], m["lat"]))]
print("OSM transit inside district:", len(merged),
      Counter(m["kind"] for m in merged).most_common())

# add the official municipality stops that OSM does not have
bus = official_bus(DGEOM)
print("official bus stops inside district:", len(bus))
osm_tree = STRtree([Point(m["x"], m["y"]) for m in merged]) if merged else None
new_off = []
for b in bus:
    x, y = FWD.transform(b["lon"], b["lat"])
    p = Point(x, y)
    if osm_tree is not None and len(osm_tree.query(p, predicate="dwithin", distance=30)):
        continue
    if new_off and len(STRtree([Point(m["x"], m["y"]) for m in new_off]).query(
            p, predicate="dwithin", distance=15)):
        continue
    new_off.append({"x": x, "y": y, "lon": b["lon"], "lat": b["lat"],
                    "name": b["name"], "kind": "ایستگاه اتوبوس",
                    "codes": {f"شهرداری {b['code']}".strip()}, "osm_id": "",
                    "src": "شهرداری"})
merged += new_off
print("added official stops:", len(new_off), "| stops total:", len(merged))
print("by source:", Counter(m["src"] for m in merged).most_common())

json.dump({"type": "FeatureCollection",
           "features": [{"type": "Feature",
                         "properties": {"name": m["name"], "kind": m["kind"],
                                        "src": m["src"], "osm_id": m["osm_id"],
                                        "code": ",".join(sorted(m["codes"]))},
                         "geometry": {"type": "Point", "coordinates": [m["lon"], m["lat"]]}}
                        for m in merged]},
          open("out/region18_transit.geojson", "w", encoding="utf-8"), ensure_ascii=False)

# the Shapefile and GeoPackage layers are built by 11b_gis.py from this GeoJSON

STOPS = [Point(m["x"], m["y"]) for m in merged]
STREE = STRtree(STOPS) if STOPS else None
trows = []
for n in nbs:
    minx, miny, maxx, maxy = n["utm"].bounds
    pts, inside, inside_off = [], 0, 0
    for m in merged:
        if minx <= m["x"] <= maxx and miny <= m["y"] <= maxy:
            if n["utm"].contains(Point(m["x"], m["y"])):
                inside += 1
                if m["src"] == "شهرداری":
                    inside_off += 1
    step = SAMPLE_M
    y = miny + step / 2
    while y < maxy:
        x = minx + step / 2
        while x < maxx:
            p = Point(x, y)
            if n["utm"].contains(p):
                pts.append(p)
            x += step
        y += step
    near = 0
    if STREE is not None:
        near = sum(1 for p in pts if len(STREE.query(p, predicate="dwithin", distance=400)))
    trows.append({"neighborhood": n["name"], "zone": n["zone"], "pop": n["pop"],
                  "stops": inside, "stops_official": inside_off,
                  "stops_per_1000": round(inside / n["pop"] * 1000, 3) if n["pop"] else 0,
                  "cov400_pct": round(100 * near / len(pts), 1) if pts else 0})
trows.sort(key=lambda r: r["zone"])
with open("out/region18_transit.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, ["neighborhood", "zone", "pop", "stops", "stops_official",
                           "stops_per_1000", "cov400_pct"])
    w.writeheader()
    w.writerows(trows)
for r in trows:
    print("%-18s stops %3d (official %3d)  per1000 %5.2f  cov400 %5.1f%%" %
          (r["neighborhood"], r["stops"], r["stops_official"], r["stops_per_1000"],
           r["cov400_pct"]))

# ------------------------------------------------------- key service audit
SERVICE_GROUPS = {"سلامت و درمان", "آموزش", "خرید و تجارت", "خدمات شهری و مالی", "مذهبی",
                  "ورزش، تفریح و فرهنگ", "خوراک و نوشیدنی", "اداری و عمومی",
                  "حمل‌ونقل", "گردشگری", "اقامت", "سایر خدمات"}
INFRA = {"rail", "switch", "buffer_stop", "level_crossing", "stop_position", "parking",
         "parking_space", "parking_entrance", "motorcycle_parking", "bicycle_parking",
         "fuel", "charging_station"}
# Health is split, as in 12b_access18.py and 10b_fix18.py: pharmacies are
# reported on their own, and clinics/hospitals/doctors under care. The old
# single "درمان" column (pharmacy + clinic + hospital + doctors) hid a
# pharmacy desert behind a nearby hospital, and must not come back.
# School / bank / bakery / civic are also OSM lower bounds (full PBF re-scan,
# 2026-12; see 10c_fix18.py and 12b_access18.py docstrings). Schools were
# corrected from 134 rows to 103 distinct facilities: 31 building=school
# parts inside amenity=school compounds are dropped below, exactly like the
# hospital building parts. Bank (46) and ATM (21) match the PBF scan; two
# closed branches (disused:amenity=bank) do not count. Bakery = 32 (scan ==
# POI) but small bakeries are partly unmapped. Civic: townhall 5 (district
# office added by 10c_fix18.py), police 10, fire_station 5, post_office 1
# (certainly incomplete). No independent free layer for bank/bakery exists
# (aminkalan has none); aminkalan education-center (16) is a school subset.
SCHOOL_BUILDING_DUP = {"way/506080550", "way/506101685", "way/506101686",
                       "way/506101688", "way/506101691", "way/506184189",
                       "way/506184190", "way/506184191", "way/506184192",
                       "way/506184194", "way/600888927", "way/796343538",
                       "way/965044746", "way/965044747", "way/965044748",
                       "way/965044757", "way/965044758", "way/1032984519",
                       "way/1032984520", "way/1125271606", "way/1161055471",
                       "way/1161395715", "way/1207408524", "way/1207410779",
                       "way/1207410781", "way/1260679848", "way/1384136670",
                       "way/1384136674", "way/1384136675", "way/1431238011",
                       "way/1431238013"}
KEY = {"مدرسه": {"school", "school_building"},
       "داروخانه": {"pharmacy"},
       "درمانگاه و بیمارستان": {"clinic", "hospital", "doctors"},
       "پارک": {"park", "playground", "garden"},
       "خرید روزانه": {"supermarket", "convenience", "bakery", "greengrocer", "butcher"},
       "بانک": {"bank", "atm"},
       "محل عبادت": {"place_of_worship", "mosque"}}
pois = list(csv.DictReader(open("out/region18_pois.csv", encoding="utf-8-sig")))
zpop = defaultdict(int)
# Area per zone is the sum of the UTM areas, rounded like the access table;
# the stored area_km2 property (geodesic) differs by 0.01 km2 for zones 3-5
# and must not flip the audit table on a re-run.
zarea = defaultdict(float)
for n in nbs:
    zpop[n["zone"]] += n["pop"]
    zarea[n["zone"]] += n["utm"].area / 1e6
zcount = {z: {k: 0 for k in KEY} for z in zpop}
zkey = defaultdict(int)
for r in pois:
    if r["osm_id"] in SCHOOL_BUILDING_DUP:
        continue  # school building part, not a school (10c_fix18.py)
    if r["group"] not in SERVICE_GROUPS or r["category_code"] in INFRA:
        continue
    z = r["zone"]
    if z not in zcount:
        continue
    hit = False
    for k, codes in KEY.items():
        if r["category_code"] in codes:
            zcount[z][k] += 1
            hit = True
    if hit:
        zkey[z] += 1
DPOP = sum(zpop.values())
DKEY = sum(zkey.values())
audit = []
for z in sorted(zpop):
    row = {"zone": z, "pop": zpop[z], "area_km2": round(zarea[z], 2),
           "pop_share": round(100 * zpop[z] / DPOP, 1),
           "key_total": zkey[z],
           "key_per_1000": round(zkey[z] / zpop[z] * 1000, 2) if zpop[z] else 0}
    for k in KEY:
        row[k] = zcount[z][k]
        row[k + "_per_1000"] = round(zcount[z][k] / zpop[z] * 1000, 3) if zpop[z] else 0
    audit.append(row)
cols = ["zone", "pop", "area_km2", "pop_share", "key_total", "key_per_1000"]
for k in KEY:
    cols += [k, k + "_per_1000"]
with open("out/region18_service_audit.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, cols)
    w.writeheader()
    w.writerows(audit)
print("\nkey services:", DKEY, "| district per 1000:", round(DKEY / DPOP * 1000, 2))
for r in audit:
    print("%-8s pop %7d  key %3d (%4.2f/1000)  %s" %
          (r["zone"], r["pop"], r["key_total"], r["key_per_1000"],
           "  ".join(f"{k} {r[k]}" for k in KEY)))
