"""Network (street-route) 400/800 m coverage vs straight-line coverage, District 18.

Why
---
The published cov400/cov800 (health pharm*/care* in region18_access.csv,
transit_400/transit_800 there, and cov400_pct in region18_transit.csv) use
Euclidean distance from the service. Real walking follows streets, so the
straight-line figure overstates access. This script recomputes the same
three coverages on the street graph and reports both, side by side.

Method (identical inputs and sample points to 12b_access18.py / 13b_extra18.py)
-------------------------------------------------------------------------------
- Graph: every highway way in data/raw_roads_all.jsonl (named and unnamed),
  nodes split at shared coordinates, edge weight = UTM length in metres.
  This is the same graph 12b builds for dead ends / walk times.
- Sample: 100 m grid inside each neighbourhood polygon, same grid_points().
- Sources, snapped to the nearest graph node (snap distance added both ways):
  * health_care  = pharmacy + clinic + hospital + doctors (KEY["health"])
  * pharmacy     = pharmacy only
  * care         = clinic + hospital + doctors
  * transit_osm  = OSM transit codes (bus_stop/bus_station/platform/station/
                   subway_entrance/halt/tram_stop/taxi), the set behind
                   transit_400/transit_800 in 12b.
  * transit_merged = the 223 stops in out/region18_transit.geojson (OSM 143
                   + municipality 80), the set behind cov400_pct in
                   region18_transit.csv (13b). Also reported at 800 m.
- Distances: multi-source Dijkstra from all sources at once; a grid point's
  route distance = snap-to-node + Dijkstra distance to the nearest source
  node + snap distance of that source. Grid points/nodes off the graph
  (dist=inf) count as NOT covered. Straight-line distance is the Euclidean
  nearest-source distance, for direct comparison on the same points.

Outputs
  out/region18_network_coverage.csv  one row per neighbourhood: for each of
      health_care, pharmacy, care, transit_osm, transit_merged ->
      *_euclid400, *_euclid800, *_net400, *_net800, *_net_minus_euclid800
  data/netcov18.json                 district means + areas-weighted means
Run: .venv/bin/python 15b_netcov18.py   (a few minutes)
"""
import csv
import json
import math
from collections import defaultdict
from heapq import heappop, heappush

import numpy as np
from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import Point, shape
from shapely.ops import transform as sh_transform

WGS, UTM = "EPSG:4326", "EPSG:32639"
FWD = Transformer.from_crs(WGS, UTM, always_xy=True)
SAMPLE_M = 100.0

PHARMACY = {"pharmacy"}
CARE = {"clinic", "hospital", "doctors"}
HEALTH = PHARMACY | CARE
TRANSIT = {"bus_stop", "bus_station", "platform", "station", "subway_entrance",
           "halt", "tram_stop", "taxi"}
BUILDING_DUP = {
    "way/750777569", "way/970866688", "way/1080926048", "way/1080926050",
    "way/1080926051", "way/1080929059", "way/1080929060", "way/1152629908",
    "way/506080550", "way/506101685", "way/506101686", "way/506101688",
    "way/506101691", "way/506184189", "way/506184190", "way/506184191",
    "way/506184192", "way/506184194", "way/600888927", "way/796343538",
    "way/965044746", "way/965044747", "way/965044748", "way/965044757",
    "way/965044758", "way/1032984519", "way/1032984520", "way/1125271606",
    "way/1161055471", "way/1161395715", "way/1207408524", "way/1207410779",
    "way/1207410781", "way/1260679848", "way/1384136670", "way/1384136674",
    "way/1384136675", "way/1431238011", "way/1431238013",
}

# ---------------------------------------------------------------------- input
rows = list(csv.DictReader(open("out/region18_pois.csv", encoding="utf-8-sig")))
areas = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]
nbs = []
for f in areas:
    p = f["properties"]
    if p["level"] != "11":
        continue
    g = shape(f["geometry"])
    nbs.append({"name": p["name"], "zone": p.get("zone", ""),
                "utm": sh_transform(FWD.transform, g)})

src = {"health_care": [], "pharmacy": [], "care": [], "transit_osm": []}
for r in rows:
    if r["osm_id"] in BUILDING_DUP:
        continue
    code = r["category_code"]
    bucket = None
    if code in PHARMACY:
        bucket = "pharmacy"
    elif code in CARE:
        bucket = "care"
    if bucket:
        x, y = FWD.transform(float(r["lon"]), float(r["lat"]))
        src[bucket].append((x, y))
        src["health_care"].append((x, y))
    if code in TRANSIT:
        x, y = FWD.transform(float(r["lon"]), float(r["lat"]))
        src["transit_osm"].append((x, y))

tgj = json.load(open("out/region18_transit.geojson", encoding="utf-8"))
src["transit_merged"] = []
for f in tgj["features"]:
    lon, lat = f["geometry"]["coordinates"][:2]
    src["transit_merged"].append(FWD.transform(lon, lat))
print({k: len(v) for k, v in src.items()})

# ---------------------------------------------------------------- street graph
node_id, node_xy, adj = {}, [], defaultdict(dict)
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
    for a, b in zip(ids, ids[1:]):
        if a == b:
            continue
        d = math.dist(node_xy[a], node_xy[b])
        if d <= 0:
            continue
        if d < adj[a].get(b, 1e18):
            adj[a][b] = d
            adj[b][a] = d
NODE_TREE = STRtree([Point(x, y) for x, y in node_xy])
print("graph nodes", len(node_xy), "edges", sum(len(v) for v in adj.values()) // 2)


def snap(x, y):
    i = NODE_TREE.nearest(Point(x, y))
    return i, math.dist(node_xy[i], (x, y))


def multi_source(points):
    dist = [float("inf")] * len(node_xy)
    heap = []
    for x, y in points:
        i, d = snap(x, y)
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


NET = {k: multi_source(v) for k, v in src.items()}
TREES = {k: (STRtree([Point(x, y) for x, y in v]),
             np.array(v) if v else np.empty((0, 2))) for k, v in src.items()}


def net_dist(key, x, y):
    i, d0 = snap(x, y)
    d = NET[key][i]
    return d0 + d if d < float("inf") else float("inf")


def euclid_dist(key, x, y):
    tree, arr = TREES[key]
    if not len(arr):
        return float("inf")
    i = tree.nearest(Point(x, y))
    return math.hypot(arr[i][0] - x, arr[i][1] - y)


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


KEYS = ["health_care", "pharmacy", "care", "transit_osm", "transit_merged"]
out_rows = []
for n in nbs:
    g = n["utm"]
    tests = grid_points(g, SAMPLE_M) or [
        (g.representative_point().x, g.representative_point().y)]
    row = {"neighborhood": n["name"], "zone": n["zone"],
           "area_km2": round(g.area / 1e6, 3), "grid_n": len(tests)}
    for key in KEYS:
        ef = [euclid_dist(key, x, y) for x, y in tests]
        nd = [net_dist(key, x, y) for x, y in tests]
        for suffix, vals in (("euclid", ef), ("net", nd)):
            row[f"{key}_{suffix}400"] = round(
                100 * sum(1 for d in vals if d <= 400) / len(tests), 1)
            row[f"{key}_{suffix}800"] = round(
                100 * sum(1 for d in vals if d <= 800) / len(tests), 1)
        row[f"{key}_net_minus_euclid800"] = round(
            row[f"{key}_net800"] - row[f"{key}_euclid800"], 1)
    out_rows.append(row)
    print("%-18s health800 euclid %5.1f%% net %5.1f%% | transit_merged800 net %5.1f%%"
          % (n["name"], row["health_care_euclid800"], row["health_care_net800"],
             row["transit_merged_net800"]))

FIELDS = ["neighborhood", "zone", "area_km2", "grid_n"]
for key in KEYS:
    FIELDS += [f"{key}_euclid400", f"{key}_euclid800", f"{key}_net400",
               f"{key}_net800", f"{key}_net_minus_euclid800"]
with open("out/region18_network_coverage.csv", "w", newline="",
          encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, FIELDS)
    w.writeheader()
    w.writerows(out_rows)

tot_area = sum(r["area_km2"] for r in out_rows)
summary = {"method": "100 m grid; Euclidean vs street-network Dijkstra on "
                     "data/raw_roads_all.jsonl graph (all highway ways, "
                     "named+unnamed); sources snapped to nearest node; "
                     "off-graph points count as not covered",
           "sources": {k: len(v) for k, v in src.items()},
           "district_area_weighted": {}}
for key in KEYS:
    summary["district_area_weighted"][key] = {
        col: round(sum(r["area_km2"] * r[col] for r in out_rows) / tot_area, 1)
        for col in (f"{key}_euclid400", f"{key}_euclid800",
                    f"{key}_net400", f"{key}_net800")}
    summary["district_area_weighted"][key]["net_minus_euclid800"] = round(
        summary["district_area_weighted"][key][f"{key}_net800"]
        - summary["district_area_weighted"][key][f"{key}_euclid800"], 1)
json.dump(summary, open("data/netcov18.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(summary["district_area_weighted"], ensure_ascii=False, indent=1))
print("worst health800 drops (euclid-net):")
for r in sorted(out_rows, key=lambda z: z["health_care_net_minus_euclid800"])[:5]:
    print(" ", r["neighborhood"], r["health_care_euclid800"], "->", r["health_care_net800"])
