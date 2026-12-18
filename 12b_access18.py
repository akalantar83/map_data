"""Service-gap, access, walkability, equity and heat-cell analysis for District 18.

Health facilities (corrected 2026-12)
  OSM undercounts health care in this district:
  a full re-scan of data/iran.osm.pbf (amenity/healthcare pharmacy, clinic,
  hospital, doctors, dentist; building=hospital; Persian name search) finds
  only 20 pharmacies and 10 clinics inside the boundary, and no independent
  free source is more complete (HOT/Iran Healthsites are OSM exports;
  aminkalan medical-area adds only 3 polygons, all duplicates of OSM hospitals;
  data.tehran.ir publishes no pharmacy/hospital layer). Two real errors were
  fixed instead:
  - 13 rows carry category_code "hospital", but 8 are building=hospital
    polygons inside the 5 real hospital compounds (Fayyaz Bakhsh x6,
    Imam Ali x1, Hakim Children x1). They are building parts, not facilities:
    excluded from every count (see HOSPITAL_BUILDING_DUP in 10b_fix18.py).
  - 1 dentist (node/11974057578) present in the PBF was missing from the
    POI table; added by 10b_fix18.py. A second candidate, clinic
    way/640595294 (کلینیک تامین اجتماعی), sits ~500 m north of the district
    boundary, so it stays out: facilities outside the border are not
    counted anywhere in this dataset.
  Health categories are now separate: pharmacy cov400/cov800 and
  clinic+hospital cov400/cov800 are reported next to the combined key-service
  coverage (cov400/cov800), so a pharmacy desert is visible even where a
  school or park is near. Health counts stay a lower bound; see README.

Non-health key services (checked 2026-12, see 10c_fix18.py)
  Full PBF re-scan (amenity=school/bank/atm, building=school, shop=bakery,
  amenity=townhall/police/fire_station/post_office; Persian name search):
  - Schools: 134 POI rows double-counted 31 building=school parts inside
    amenity=school compounds; corrected to 103 distinct schools
    (102 amenity + 1 standalone building way/965044744). Still a lower
    bound: 0 kindergartens in OSM here, private schools partly unmapped.
    aminkalan education-center (16 polygons) is a subset, no gain.
  - Bank/ATM: scan == POI (46 bank, 21 atm). Two «بانک صادرات»/«بانک ملی»
    nodes are closed (disused:amenity=bank), one «بانک سپه» node is a bus
    stop; none counts. Still a lower bound: unmapped branches/ATMs exist;
    no independent free layer covers them (aminkalan has none).
  - Bakery: 32 in scan == POI. OSM surely misses small neighbourhood
    bakeries; daily coverage (supermarket/convenience/bakery/...) stays a
    lower bound. No independent free bakery list was found.
  - Civic: townhall 4 -> 5 (district office way/547187636 was missing
    from the POI table; added by 10c_fix18.py). police=10, fire=5 match
    the scan. post_office=1 is the only OSM post office here and is
    certainly incomplete; civic counts stay a lower bound.
  cov400/cov800 mix all key services, so a school/bank/bakery desert can
  hide behind a nearby park or mosque; use the service audit per zone
  (region18_service_audit.csv) together with this file.

Outputs
  out/region18_access.csv          one row per neighbourhood (the new indicators)
  out/region18_heat_cells.geojson  200 m grid of amenity heat + walking time
  out/region18_corridors.geojson   named streets with a service cluster
  data/access18.json               summary used by the report and the map

Method
  - Population: data.tehran.ir table (near 2016 census) via d-learn.ir.
  - Access: Euclidean 400/800 m from key services, sampled on a 100 m grid.
  - Walking time: street-network Dijkstra at 80 m/min, 5/10/15 minute bands.
  - Heat: weighted kernel of amenities (sigma 300 m) on a 200 m grid.
  - Walkability: footway share + intersection density + network access.
  - Dead ends: all OSM roads (named and unnamed), one-link nodes only, no other
    road within 6 m, stub >= 10 m, service aisles excluded.
  - Equity: access deficit + per-capita capacity deficit + population size.
"""
import csv
import json
import math
from collections import defaultdict
from heapq import heappop, heappush

import numpy as np
from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import LineString, Point, Polygon, mapping, shape
from shapely.ops import transform as sh_transform
from shapely.ops import unary_union

WGS = "EPSG:4326"
UTM = "EPSG:32639"
FWD = Transformer.from_crs(WGS, UTM, always_xy=True)
BACK = Transformer.from_crs(UTM, WGS, always_xy=True)
WALK_M_PER_MIN = 80.0
CELL_M = 200
SAMPLE_M = 100

# ------------------------------------------------------------------ population
# data.tehran.ir neighbourhood table (near 2016 census), via d-learn.ir
POP_RAW = {
    "شهید رجایی": 43277, "ولیعصر شمالی": 36772, "هفده شهریور": 35697,
    "فردوس": 34739, "خلیج فارس شمالی": 34720, "خلیج فارس جنوبی": 31007,
    "ولیعصر جنوبی": 30523, "یافت آباد جنوبی": 30224, "بهداشت": 26965,
    "صاحب الزمان": 25065, "یافت آباد شمالی": 22091, "تولید دارو": 20071,
    "شمس آباد": 11694, "شاد آباد": 10188, "نوروزآباد": 8997,
    "امام خمینی": 8217, "صادقیه": 6547, "سعید آباد": 2455,
}
# OSM neighbourhood polygon -> municipal neighbourhood(s)
POP_MAP = {
    "خلیج فارس": ["خلیج فارس شمالی", "خلیج فارس جنوبی"],
    "حسینی": ["فردوس", "نوروزآباد", "یافت آباد شمالی"],
}
DISTRICT_POP = sum(POP_RAW.values())
POP_SOURCE = ("جمعیت محله، داده‌نما شهرداری تهران (data.tehran.ir)، نزدیک سرشماری ۱۳۹۵؛ "
              "کل منطقه ۴۱۹٬۲۴۹ نفر")

# ------------------------------------------------------------------ categories
SERVICE_GROUPS = {
    "سلامت و درمان": 3.0, "آموزش": 3.0, "خرید و تجارت": 1.5,
    "خدمات شهری و مالی": 2.0, "مذهبی": 1.5, "ورزش، تفریح و فرهنگ": 2.0,
    "خوراک و نوشیدنی": 1.0, "اداری و عمومی": 2.0, "حمل‌ونقل": 2.0,
    "گردشگری": 1.0, "اقامت": 1.0, "سایر خدمات": 1.0,
}
# transport codes that are infrastructure, not a destination
INFRA = {"rail", "switch", "buffer_stop", "level_crossing", "stop_position",
         "parking", "parking_space", "parking_entrance", "motorcycle_parking",
         "bicycle_parking", "fuel", "charging_station"}
TRANSIT = {"bus_stop", "bus_station", "platform", "station", "subway_entrance",
           "halt", "tram_stop", "taxi"}
KEY = {
    "school": {"school", "school_building"},
    "health": {"pharmacy", "clinic", "hospital", "doctors"},
    "green": {"park", "playground", "garden"},
    "daily": {"supermarket", "convenience", "bakery", "greengrocer", "butcher"},
    "money": {"bank", "atm"},
    "worship": {"place_of_worship", "mosque"},
}
# health sub-categories (reported separately; see docstring)
PHARMACY = {"pharmacy"}
CARE = {"clinic", "hospital", "doctors"}
# building=hospital polygons inside the 5 hospital compounds: parts of a
# facility, not facilities themselves (removed from the POI table upstream)
HOSPITAL_BUILDING_DUP = {"way/750777569", "way/970866688", "way/1080926048",
                         "way/1080926050", "way/1080926051", "way/1080929059",
                         "way/1080929060", "way/1152629908"}
# building=school polygons inside amenity=school compounds (10c_fix18.py)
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
BUILDING_DUP = HOSPITAL_BUILDING_DUP | SCHOOL_BUILDING_DUP

# ---------------------------------------------------------------------- input
rows = list(csv.DictReader(open("out/region18_pois.csv", encoding="utf-8-sig")))
streets = list(csv.DictReader(open("out/region18_streets.csv", encoding="utf-8-sig")))
areas = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]
district = json.load(open("data/boundary_18.geojson", encoding="utf-8"))
district = district.get("features", [district])[0]
DGEOM = shape(district["geometry"])
DUTM = sh_transform(FWD.transform, DGEOM)

nbs = []
for f in areas:
    p = f["properties"]
    if p["level"] != "11":
        continue
    g = shape(f["geometry"])
    nbs.append({"name": p["name"], "zone": p.get("zone", ""), "wgs": g,
                "utm": sh_transform(FWD.transform, g), "area_km2": p["area_km2"]})
NB_NAMES = [n["name"] for n in nbs]


def norm(s):
    s = (s or "").replace("ي", "ی").replace("ك", "ک").replace("\u200c", "")
    return s.replace("شهرک", "").replace("،", "").replace(" ", "").strip()


def population_of(name):
    if name in POP_MAP:
        return sum(POP_RAW[m] for m in POP_MAP[name]), "، ".join(POP_MAP[name])
    for m in POP_RAW:
        if norm(m) == norm(name) or norm(m) in norm(name) or norm(name) in norm(m):
            return POP_RAW[m], m
    raise SystemExit(f"no population match for neighbourhood {name}")


def utm_pts(r):
    x, y = FWD.transform(float(r["lon"]), float(r["lat"]))
    return x, y


# ------------------------------------------------------------------- amenities
amen, key_pts, transit_pts = [], [], []
pharm_pts, care_pts = [], []
for r in rows:
    if r["osm_id"] in BUILDING_DUP:
        continue  # building part of a facility compound, not a facility
    code, group = r["category_code"], r["group"]
    if group not in SERVICE_GROUPS or code in INFRA:
        continue
    x, y = utm_pts(r)
    item = {"r": r, "x": x, "y": y, "w": SERVICE_GROUPS[group], "code": code,
            "nbhd": r["neighborhood"], "zone": r["zone"]}
    amen.append(item)
    if any(code in s for s in KEY.values()):
        key_pts.append((x, y))
    if code in PHARMACY:
        pharm_pts.append((x, y))
    if code in CARE:
        care_pts.append((x, y))
    if code in TRANSIT:
        transit_pts.append((x, y))
print("amenities", len(amen), "key", len(key_pts), "transit", len(transit_pts),
      "| pharmacy", len(pharm_pts), "care", len(care_pts))

AMEN_XY = np.array([(a["x"], a["y"]) for a in amen])
KEY_XY = np.array(key_pts) if key_pts else np.empty((0, 2))
TR_XY = np.array(transit_pts) if transit_pts else np.empty((0, 2))
PH_XY = np.array(pharm_pts) if pharm_pts else np.empty((0, 2))
CA_XY = np.array(care_pts) if care_pts else np.empty((0, 2))
KEY_TREE = STRtree([Point(x, y) for x, y in KEY_XY])
PH_TREE = STRtree([Point(x, y) for x, y in PH_XY]) if len(pharm_pts) else None
CA_TREE = STRtree([Point(x, y) for x, y in CA_XY]) if len(care_pts) else None
TR_TREE = STRtree([Point(x, y) for x, y in TR_XY])


def euclid_nearest(tree, arr, x, y):
    if not len(arr):
        return float("inf")
    i = tree.nearest(Point(x, y))
    return math.hypot(arr[i][0] - x, arr[i][1] - y)


# ---------------------------------------------------------------- street graph
# Every highway way, named or not. If unnamed service roads are left out, each
# junction with one of them looks like a dead end.
STREET_HW = {"motorway", "motorway_link", "trunk", "trunk_link", "primary",
             "primary_link", "secondary", "secondary_link", "tertiary",
             "tertiary_link", "unclassified", "residential", "living_street",
             "service", "road"}
FOOT_HW = {"footway", "path", "steps", "pedestrian", "cycleway", "bridleway"}
NO_END_SERVICE = {"parking_aisle", "driveway", "emergency_access"}
DEAD_MIN_LEN = 10.0   # shorter stubs are map noise, not streets
DEAD_SNAP_M = 6.0     # end this close to another road is an unlinked junction

node_id, node_xy, adj = {}, [], defaultdict(dict)
edge_meta = {}          # (a, b) sorted -> (way class, service tag)
truncated_ends = set()  # last node of a way cut by the 400-point cap
road_lines = {}
for line in open("data/raw_roads_all.jsonl"):
    t = json.loads(line)
    pts = t.get("__coords") or []
    if len(pts) < 2:
        continue
    xy = [FWD.transform(p[0], p[1]) for p in pts]
    ids = []
    for x, y in xy:
        k = (round(x, 2), round(y, 2))
        if k not in node_id:
            node_id[k] = len(node_xy)
            node_xy.append((x, y))
        ids.append(node_id[k])
    hw = t.get("highway")
    cls = "street" if hw in STREET_HW else ("foot" if hw in FOOT_HW else "other")
    if len(pts) == 400:
        truncated_ends.add(ids[-1])
    for a, b in zip(ids, ids[1:]):
        if a == b:
            continue
        d = math.dist(node_xy[a], node_xy[b])
        if d <= 0:
            continue
        if d < adj[a].get(b, 1e18):
            adj[a][b] = d
            adj[b][a] = d
        edge_meta[(min(a, b), max(a, b))] = (cls, t.get("service"))
    if t.get("name"):
        road_lines[t["__osm"]] = xy
NXY = np.array(node_xy)
NODE_TREE = STRtree([Point(x, y) for x, y in node_xy])
print("graph nodes", len(node_xy), "edges", sum(len(v) for v in adj.values()) // 2)

# segment index, to test whether a way end touches another road
SEG_KEYS = list(edge_meta)
SEGMENTS = [LineString([node_xy[a], node_xy[b]]) for a, b in SEG_KEYS]
SEG_TREE = STRtree(SEGMENTS)


def dead_end_reason(i):
    """Classify a one-link node. Only "dead_end" is a real cul-de-sac."""
    if len(adj[i]) != 1:
        return "junction"
    j = next(iter(adj[i]))
    cls, svc = edge_meta.get((min(i, j), max(i, j)), ("other", None))
    if cls != "street":
        return "footpath_or_other"
    if svc in NO_END_SERVICE:
        return "service_aisle"
    if adj[i][j] < DEAD_MIN_LEN:
        return "short_stub"
    if i in truncated_ends:
        return "way_cut"
    p = Point(*node_xy[i])
    for k in SEG_TREE.query(p.buffer(DEAD_SNAP_M)):
        a, b = SEG_KEYS[k]
        if i in (a, b):
            continue
        if SEGMENTS[k].distance(p) <= DEAD_SNAP_M:
            return "unlinked_junction"  # OSM did not split the junction
    return "dead_end"


def snap_node(x, y):
    return NODE_TREE.nearest(Point(x, y))


def multi_source(sources):
    dist = [float("inf")] * len(node_xy)
    heap = []
    for x, y in sources:
        i = snap_node(x, y)
        d = math.dist(node_xy[i], (x, y))
        if d < dist[i]:
            dist[i] = d
            heappush(heap, (d, i))
    while heap:
        d, u = heappop(heap)
        if d > dist[u] + 1e-6:
            continue
        for v, w in adj[u].items():
            nd = d + w
            if nd < dist[v] - 1e-6:
                dist[v] = nd
                heappush(heap, (nd, v))
    return dist


KEY_DIST = multi_source(key_pts)
TR_DIST = multi_source(transit_pts) if transit_pts else [float("inf")] * len(node_xy)


def walk_min(dist, x, y):
    i = snap_node(x, y)
    d = dist[i] + math.dist(node_xy[i], (x, y))
    return d / WALK_M_PER_MIN if d < float("inf") else 999.0


# ------------------------------------------------------------ neighbourhoods
def grid_points(geom, step):
    minx, miny, maxx, maxy = geom.bounds
    pts = []
    y = miny + step / 2
    while y < maxy:
        x = minx + step / 2
        while x < maxx:
            if geom.contains(Point(x, y)):
                pts.append((x, y))
            x += step
        y += step
    return pts


def utm_area_km2(g):
    return g.area / 1e6


street_by_nb = defaultdict(list)
for s in streets:
    street_by_nb[s["neighborhood"]].append(s)

print("preparing neighbourhood metrics ...")
results = []
dead_raw_total = dead_real_total = 0
DEAD_DROP = defaultdict(int)
DEAD_PTS = []
DEAD_NEAR_BOUNDARY = 0
total_key = sum(1 for a in amen if any(a["code"] in s for s in KEY.values()))
key_rate = total_key / DISTRICT_POP * 1000
for n in nbs:
    g = n["utm"]
    pop, pop_note = population_of(n["name"])
    tests = grid_points(g, SAMPLE_M) or [(g.representative_point().x, g.representative_point().y)]
    n_area = utm_area_km2(g)

    d_key = [euclid_nearest(KEY_TREE, KEY_XY, x, y) for x, y in tests]
    cov400 = 100 * sum(1 for d in d_key if d <= 400) / len(tests)
    cov800 = 100 * sum(1 for d in d_key if d <= 800) / len(tests)
    if PH_TREE is not None:
        ph400 = 100 * sum(1 for x, y in tests if euclid_nearest(PH_TREE, PH_XY, x, y) <= 400) / len(tests)
        ph800 = 100 * sum(1 for x, y in tests if euclid_nearest(PH_TREE, PH_XY, x, y) <= 800) / len(tests)
    else:
        ph400 = ph800 = 0.0
    if CA_TREE is not None:
        ca400 = 100 * sum(1 for x, y in tests if euclid_nearest(CA_TREE, CA_XY, x, y) <= 400) / len(tests)
        ca800 = 100 * sum(1 for x, y in tests if euclid_nearest(CA_TREE, CA_XY, x, y) <= 800) / len(tests)
    else:
        ca400 = ca800 = 0.0
    pharm_n = sum(1 for a in amen if a["code"] in PHARMACY and a["nbhd"] == n["name"])
    care_n = sum(1 for a in amen if a["code"] in CARE and a["nbhd"] == n["name"])
    wm = [walk_min(KEY_DIST, x, y) for x, y in tests]
    w5 = 100 * sum(1 for m in wm if m <= 5) / len(tests)
    w10 = 100 * sum(1 for m in wm if m <= 10) / len(tests)
    w15 = 100 * sum(1 for m in wm if m <= 15) / len(tests)
    mean_min = sum(m for m in wm if m < 999) / max(1, sum(1 for m in wm if m < 999))
    d_tr = [euclid_nearest(TR_TREE, TR_XY, x, y) for x, y in tests]
    tr400 = 100 * sum(1 for d in d_tr if d <= 400) / len(tests)
    tr800 = 100 * sum(1 for d in d_tr if d <= 800) / len(tests)

    own = [s for s in street_by_nb[n["name"]]]
    st_km = sum(float(s["length_m"] or 0) for s in own) / 1000
    foot_km = sum(float(s["length_m"] or 0) for s in own
                  if s["highway"] in ("footway", "pedestrian", "steps", "path", "living_street")) / 1000
    foot_pct = 100 * foot_km / st_km if st_km else 0

    minx, miny, maxx, maxy = g.bounds
    inside = [i for i, (x, y) in enumerate(node_xy)
              if minx <= x <= maxx and miny <= y <= maxy and g.covers(Point(x, y))]
    inter = sum(1 for i in inside if len(adj[i]) >= 3)
    inter_density = inter / n_area if n_area else 0
    reason = {}
    for i in inside:
        if len(adj[i]) == 1:
            r = dead_end_reason(i)
            reason[i] = r
            DEAD_DROP[r] += 1
    raw_ends = len(reason)
    ends = sum(1 for r in reason.values() if r == "dead_end")
    for i, r in reason.items():
        if r == "dead_end":
            DEAD_PTS.append((node_xy[i], n["name"]))
            if n["utm"].boundary.distance(Point(*node_xy[i])) < 25:
                DEAD_NEAR_BOUNDARY += 1
    end_density = ends / n_area if n_area else 0
    dead_raw_total += raw_ends
    dead_real_total += ends

    sub = [a for a in amen if a["nbhd"] == n["name"]]
    key_sub = [a for a in sub if any(a["code"] in s for s in KEY.values())]
    per1000 = len(key_sub) / pop * 1000 if pop else 0
    tr_sub = [a for a in sub if a["code"] in TRANSIT]

    # contact completeness over all POIs of the neighbourhood
    all_sub = [r for r in rows if r["neighborhood"] == n["name"]]
    phone_pct = 100 * sum(1 for r in all_sub if r["phone_norm"]) / len(all_sub) if all_sub else 0
    hours_pct = 100 * sum(1 for r in all_sub if r["opening_hours"]) / len(all_sub) if all_sub else 0
    contact_pct = 100 * sum(1 for r in all_sub if r["phone_norm"] or r["opening_hours"]) / len(all_sub) if all_sub else 0

    prox = max(0.0, 1 - mean_min / 15)
    walk_score = 100 * (0.4 * prox + 0.3 * min(1, inter_density / 80) + 0.3 * min(1, foot_pct / 15))
    access_def = 1 - cov800 / 100
    cap_def = max(0.0, min(1.0, 1 - (per1000 / key_rate if key_rate else 0)))

    if cov800 < 75:
        gap = "شکاف شدید"
    elif cov800 < 90 or cov400 < 75:
        gap = "شکاف متوسط"
    else:
        gap = "بدون شکاف"

    results.append({
        "name": n["name"], "zone": n["zone"], "area_km2": round(n_area, 3),
        "population": pop, "pop_note": pop_note,
        "pop_density": round(pop / n_area) if n_area else 0,
        "services": len(sub), "services_per_km2": round(len(sub) / n_area) if n_area else 0,
        "key_services": len(key_sub), "key_per_1000": round(per1000, 2),
        "cov400": round(cov400, 1), "cov800": round(cov800, 1), "gap": gap,
        "pharm400": round(ph400, 1), "pharm800": round(ph800, 1),
        "care400": round(ca400, 1), "care800": round(ca800, 1),
        "pharm_n": pharm_n, "care_n": care_n,
        "gap_index": round(100 - cov800, 1),
        "walk5": round(w5, 1), "walk10": round(w10, 1), "walk15": round(w15, 1),
        "walk_min_avg": round(mean_min, 1),
        "foot_km": round(foot_km, 2), "foot_pct": round(foot_pct, 1),
        "intersections": inter, "inter_per_km2": round(inter_density, 1),
        "dead_ends": ends, "dead_per_km2": round(end_density, 1),
        "walk_score": round(walk_score, 1),
        "transit_count": len(tr_sub), "transit_400": round(tr400, 1),
        "transit_800": round(tr800, 1),
        "phone_pct": round(phone_pct, 1), "hours_pct": round(hours_pct, 1),
        "contact_pct": round(contact_pct, 1),
        "access_deficit": round(access_def, 3), "capacity_deficit": round(cap_def, 3),
    })
    print(f"  {n['name']}: pop {pop:,} cov800 {cov800:.0f}% walk15 {w15:.0f}%")

pops = [r["population"] for r in results]
pmin, pmax = min(pops), max(pops)
for r in results:
    pn = (r["population"] - pmin) / (pmax - pmin) if pmax > pmin else 0
    r["equity_score"] = round(100 * (0.5 * r["access_deficit"] + 0.3 * r["capacity_deficit"] + 0.2 * pn), 1)
for rank, r in enumerate(sorted(results, key=lambda z: -z["equity_score"]), 1):
    r["priority_rank"] = rank

RESULTS = {r["name"]: r for r in results}
FIELDS = ["name", "zone", "area_km2", "population", "pop_density", "pop_note", "services",
          "services_per_km2", "key_services", "key_per_1000", "cov400", "cov800", "gap",
          "pharm400", "pharm800", "care400", "care800", "pharm_n", "care_n",
          "gap_index", "walk5", "walk10", "walk15", "walk_min_avg", "foot_km", "foot_pct",
          "intersections", "inter_per_km2", "dead_ends", "dead_per_km2", "walk_score",
          "transit_count", "transit_400",
          "transit_800", "phone_pct", "hours_pct", "contact_pct", "access_deficit",
          "capacity_deficit", "equity_score", "priority_rank"]
with open("out/region18_access.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    w.writerows(sorted(results, key=lambda z: z["priority_rank"]))

# ---------------------------------------------------------------- heat cells
print("building heat cells ...")
minx, miny, maxx, maxy = DUTM.bounds
cell_feats, cell_rows = [], []
cid = 0
max_heat = 0.0
y = miny
while y < maxy:
    x = minx
    while x < maxx:
        cx, cy = x + CELL_M / 2, y + CELL_M / 2
        if DGEOM.contains(Point(*BACK.transform(cx, cy))):
            heat = 0.0
            n400 = 0
            for a in amen:
                d = math.hypot(a["x"] - cx, a["y"] - cy)
                if d <= 600:
                    heat += a["w"] * math.exp(-((d / 300) ** 2))
                if d <= 400:
                    n400 += 1
            if heat > max_heat:
                max_heat = heat
            nb = next((n["name"] for n in nbs if n["utm"].contains(Point(cx, cy))), "")
            wmin = walk_min(KEY_DIST, cx, cy)
            cell_rows.append({"id": cid, "x": cx, "y": cy, "heat": heat, "amen400": n400,
                              "key_m": euclid_nearest(KEY_TREE, KEY_XY, cx, cy),
                              "walk_min": wmin, "nbhd": nb,
                              "zone": RESULTS[nb]["zone"] if nb in RESULTS else ""})
            cid += 1
        x += CELL_M
    y += CELL_M
print("cells", len(cell_rows), "max heat", round(max_heat, 1))

for c in cell_rows:
    heat = round(100 * c["heat"] / max_heat, 1) if max_heat else 0
    ring = [(c["x"], c["y"]), (c["x"] + CELL_M, c["y"]), (c["x"] + CELL_M, c["y"] + CELL_M),
            (c["x"], c["y"] + CELL_M), (c["x"], c["y"])]
    ring = [BACK.transform(px, py) for px, py in ring]
    props = {"id": c["id"], "heat": heat, "amen400": c["amen400"],
             "key_m": round(c["key_m"]) if c["key_m"] < 99999 else None,
             "walk_min": round(c["walk_min"], 1) if c["walk_min"] < 999 else None,
             "nbhd": c["nbhd"], "zone": c["zone"]}
    cell_feats.append({"type": "Feature", "properties": props,
                       "geometry": {"type": "Polygon", "coordinates": [ring]}})
json.dump({"type": "FeatureCollection", "features": cell_feats},
          open("out/region18_heat_cells.geojson", "w"), ensure_ascii=False)

# ------------------------------------------------------------- corridors
print("finding commercial corridors ...")
lines_by_osm = {oid: LineString(xy) for oid, xy in road_lines.items()}
street_names = defaultdict(list)
for s in streets:
    if s["name"] and s["osm_id"] in lines_by_osm:
        street_names[s["name"]].append(s)
sel_amen = np.array([(a["x"], a["y"]) for a in amen])
AMEN_TREE = STRtree([Point(x, y) for x, y in sel_amen]) if len(sel_amen) else None
corridors = []
GENERIC = {"اول", "دوم", "سوم", "چهارم", "پنجم", "ششم", "هفتم", "هشتم"}
for name, segs in street_names.items():
    length = sum(float(s["length_m"] or 0) for s in segs) / 1000
    if length < 0.4 or len(name.strip()) < 4 or name.strip() in GENERIC:
        continue
    geom = unary_union([lines_by_osm[s["osm_id"]] for s in segs])
    cnt = len(sel_amen[AMEN_TREE.query(geom.buffer(60), predicate="contains")]) \
        if len(sel_amen) else 0
    corridors.append({"name": name, "length_km": round(length, 2), "services": cnt,
                      "per_km": round(cnt / length, 1), "geom": geom, "segs": segs})
corridors.sort(key=lambda c: (-c["services"], -c["per_km"]))
top_corr = [c for c in corridors if c["services"] >= 5][:15]
corr_feats = []
for i, c in enumerate(top_corr, 1):
    corr_feats.append({"type": "Feature",
                       "properties": {"rank": i, "name": c["name"], "length_km": c["length_km"],
                                      "services": c["services"], "per_km": c["per_km"]},
                       "geometry": mapping(sh_transform(BACK.transform, c["geom"]))})
json.dump({"type": "FeatureCollection", "features": corr_feats},
          open("out/region18_corridors.geojson", "w"), ensure_ascii=False)
print("corridors", len(top_corr), [c["name"] for c in top_corr[:5]])

# ---------------------------------------------------------------- dead ends
# points only, for checking the count on the map
dead_feats = [{"type": "Feature", "properties": {"nbhd": nb},
               "geometry": {"type": "Point", "coordinates": list(BACK.transform(x, y))}}
              for (x, y), nb in DEAD_PTS]
json.dump({"type": "FeatureCollection", "features": dead_feats},
          open("out/region18_dead_ends.geojson", "w"), ensure_ascii=False)
print("dead ends exported", len(dead_feats))

# ------------------------------------------------------------------ summary
district_cov = round(sum(r["cov800"] * r["area_km2"] for r in results) / sum(r["area_km2"] for r in results), 1)
summary = {
    "health_note": ("OSM lower bound: 20 pharmacies, 10 clinics, 5 hospitals for "
                    "419,249 people; no independent free source is more complete "
                    "(HOT/Iran Healthsites are OSM exports; aminkalan medical "
                    "adds only 3 duplicate hospital polygons). 8 building=hospital "
                    "parts inside the 5 hospital compounds were dropped from counts. "
                    "cov400/cov800 mix all key services; pharm400/pharm800 and "
                    "care400/care800 are health-only. See 12b_access18.py docstring."),
    "pharmacies": len(pharm_pts), "clinics_hospitals_doctors": len(care_pts),
    "hospital_building_parts_dropped": sorted(HOSPITAL_BUILDING_DUP),
    "school_building_parts_dropped": sorted(SCHOOL_BUILDING_DUP),
    "key_services_note": ("All key-service counts (school, bank/atm, bakery in "
                          "daily, civic) are OSM lower bounds; see module "
                          "docstring and 10c_fix18.py. Schools corrected "
                          "134 -> 103 distinct; townhall 4 -> 5. cov400/cov800 "
                          "mix all key services."),
    "population": DISTRICT_POP, "population_source": POP_SOURCE,
    "census_2016_sci": 419882, "key_services": total_key,
    "key_per_1000": round(key_rate, 2), "district_cov800": district_cov,
    "cells": len(cell_rows), "cell_m": CELL_M,
    "thresholds": {"heavy_gap_cov800": 75, "gap_cov800": 90, "gap_cov400": 75,
                   "walk_thresholds_min": [5, 10, 15], "walk_speed_m_min": 80},
    "gap_neighborhoods": [{"name": r["name"], "cov800": r["cov800"], "gap": r["gap"]}
                          for r in sorted(results, key=lambda z: z["cov800"]) if r["gap"] != "بدون شکاف"],
    "priority": [{"rank": r["priority_rank"], "name": r["name"], "score": r["equity_score"]}
                 for r in sorted(results, key=lambda z: z["priority_rank"])[:5]],
    "corridors": [{"name": c["name"], "services": c["services"], "per_km": c["per_km"]}
                  for c in top_corr[:10]],
    "transit_points": len(transit_pts),
    "dead_ends": {"method": "one-link nodes on street classes, no other road within 6 m, "
                            "stub >= 10 m, service aisles excluded",
                  "raw_one_link_nodes": dead_raw_total, "real_dead_ends": dead_real_total,
                  "dropped_by_reason": dict(DEAD_DROP),
                  "near_neighborhood_boundary": DEAD_NEAR_BOUNDARY},
}
json.dump(summary, open("data/access18.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in summary.items() if k not in ("gap_neighborhoods", "priority", "corridors")},
                 ensure_ascii=False))
print("dead ends: raw 1-link nodes", dead_raw_total, "-> real", dead_real_total)
print("gap:", [(g["name"], g["cov800"]) for g in summary["gap_neighborhoods"]])
print("priority:", [(p["name"], p["score"]) for p in summary["priority"]])
