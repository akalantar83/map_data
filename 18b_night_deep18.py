"""Deeper analysis of the 137 m nighttime-light layer (SUPR-NTL, 2025) for District 18.

Builds on 17b_night_fine18.py and answers finer questions with open data only.

Sources
  - SUPR-NTL 2025, ~137 m (MindEarth; GAN downscaling of VIIRS-DNB 2025 + S2),
    data/ntl/supr_ntl_2025_d18.tif (crop made by 17b).
  - VIIRS VNL V2 500 m 2014/2019/2024, data/ntl/viirs500_<year>.tif.
  - GHSL built surface 2020 (100 m), data/ghsl/...R6_C24.tif.
  - OSM streets from out/region18.gpkg (table streets); OSM land use from
    out/region18_landuse.geojson; named POIs from out/region18_pois.csv.

Analyses
  1. Spatial autocorrelation: global Moran's I (rook contiguity, 199
     permutations) and Local Moran (LISA, 199 conditional permutations,
     p<0.05) -> High-High (bright cluster), Low-Low (dark cluster),
     High-Low (isolated bright cell in dark area), Low-High (dark hole in a
     bright area).
  2. Contiguous clusters (4-neighbour):
       - dark built-up pockets: radiance < 25 and GHSL built >= 30 %;
       - bright non-built clusters: radiance >= 60 and built < 20 %;
       - dark clusters: radiance < 20.
     Each with area, centroid, neighbourhood and nearest named POI.
  3. Street centreline sampling every 25 m (more exact than a 60 m buffer):
     radiance by OSM highway class, and per-neighbourhood street km,
     dark street km and dark street share.
  4. Distance of each cell centre to the nearest mapped street (UTM); link
     with radiance and compare dark-built and bright-built cells.
  5. Land-use overlay (OSM landuse / leisure / class): cells, ha, mean
     radiance, bright and dim share by land-use class.
  6. Deeper validation: regression of aggregated 137 m values on real VIIRS
     2024 (slope, intercept, r2), bias by VIIRS quartile, and the 500 m
     cells where the fine layer differs most.
  7. Time link: neighbourhood 2014->2024 change from real VIIRS 500 m joined
     to the 2025 fine mean, Gini, bright share and dark-built share; zones.
  8. Per neighbourhood: built cells, dark built share (light gap on built
     land), bright non-built share, LISA counts, street dark share, Gini.

Outputs
  out/region18_night_deep18.csv       one row per neighbourhood
  out/region18_night_clusters.csv     contiguous clusters of the three masks
  out/region18_night_roadclass.csv    sampled radiance by highway class
  out/region18_night_landuse.csv      sampled radiance by land-use class
  out/region18_night_deep_map.png     LISA cluster map + neighbourhood borders
  out/region18_night_lisa.geojson    significant LISA cells (HH/LL/HL/LH) for the map
  data/night18_deep.json              summary, lists, correlations, limits
"""
import csv
import json
import math
import os
import sqlite3
from collections import Counter, defaultdict, deque

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from shapely import wkb, STRtree, Point as SPoint
from shapely.geometry import Point, shape, LineString
from shapely.ops import transform as sh_transform
from shapely.prepared import prep
from pyproj import Transformer

WGS, UTM = "EPSG:4326", "EPSG:32639"
FWD = Transformer.from_crs(WGS, UTM, always_xy=True)
INV = Transformer.from_crs(UTM, WGS, always_xy=True)
FINE_TIF = "data/ntl/supr_ntl_2025_d18.tif"
LIT, DARK, DIM, BRIGHT = 5.0, 10.0, 25.0, 60.0
BUILT_MIN = 30.0       # % built in the 100 m GHSL cell -> "built-up"
NONBUILT_MAX = 20.0
N_PERM = 199
RNG = np.random.default_rng(18)

# ---------------------------------------------------------------------- input
areas = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]
nbs, zones = [], []
for f in areas:
    p = f["properties"]
    if p["level"] != "11":
        continue
    nbs.append({"name": p["name"], "zone": p.get("zone", ""), "geom": shape(f["geometry"]),
                "geom_utm": sh_transform(FWD.transform, shape(f["geometry"]))})
nb_prep = [(n["name"], prep(n["geom"])) for n in nbs]
for f in areas:
    p = f["properties"]
    if p["level"] == "10":
        g = shape(f["geometry"])
        zones.append({"name": p["name"], "geom": g, "geom_utm": sh_transform(FWD.transform, g)})
zone_prep = [(z["name"], prep(z["geom"])) for z in zones]
print("neighbourhoods", len(nbs), "zones", [z["name"] for z in zones])

acc = {r["name"]: r for r in csv.DictReader(open("out/region18_access.csv", encoding="utf-8-sig"))}
den = {r["neighborhood"]: r for r in csv.DictReader(open("out/region18_density.csv", encoding="utf-8-sig"))}
old = {r["neighborhood"]: r for r in csv.DictReader(open("out/region18_nightlights.csv", encoding="utf-8-sig"))}
pois = [(r["name"], r["category"], float(r["lon"]), float(r["lat"]),
         *FWD.transform(float(r["lon"]), float(r["lat"])))
        for r in csv.DictReader(open("out/region18_pois.csv", encoding="utf-8-sig")) if r["name"]]


def nearest_named(lon, lat, k=3):
    x, y = FWD.transform(lon, lat)
    best = []
    for name, cat, plon, plat, px, py in pois:
        d = math.hypot(px - x, py - y)
        if d < 1500:
            best.append((d, name, cat))
    best.sort()
    out = []
    seen = set()
    for d, name, cat in best:
        if name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "category": cat, "distance_m": round(d)})
        if len(out) == k:
            break
    return out


# ------------------------------------------------------------- fine layer grid
r = rasterio.open(FINE_TIF)
arr = r.read(1).astype(float)
tr = r.transform
rows, cols = arr.shape
dx_m = 111320 * math.cos(math.radians(35.65)) * tr.a
dy_m = 110950 * abs(tr.e)
cell_area = dx_m * dy_m
X0, Y0 = tr.c, tr.f

br = rasterio.open("data/ghsl/GHS_BUILT_S_E2020_GLOBE_R2023A_4326_3ss_V1_0_R6_C24.tif")
b_left, b_top, b_res = br.bounds.left, br.bounds.top, br.res[0]


def built_at(lon, lat):
    bc = int((lon - b_left) / b_res)
    brw = int((b_top - lat) / b_res)
    val = float(br.read(1, window=((brw, brw + 1), (bc, bc + 1)))[0, 0])
    return round(min(100.0, val / 100.0), 1)


cells = []
grid = {}          # (row, col) -> index in cells
for i in range(rows):
    cy = tr.f + (i + 0.5) * tr.e
    for j in range(cols):
        cx = tr.c + (j + 0.5) * tr.a
        p = Point(cx, cy)
        nb = None
        for name, pg in nb_prep:
            if pg.contains(p):
                nb = name
                break
        if nb is None:
            continue
        xm, ym = FWD.transform(cx, cy)
        v = round(float(arr[i, j]), 2)
        grid[(i, j)] = len(cells)
        cells.append({"row": i, "col": j, "lon": cx, "lat": cy, "xm": xm, "ym": ym,
                      "nbhd": nb, "rad": v, "built_pct": built_at(cx, cy)})
N = len(cells)
rad = np.array([c["rad"] for c in cells])
built = np.array([c["built_pct"] for c in cells])
print("cells", N, "cell area m2", round(cell_area))


def cell_index(lon, lat):
    i = int(math.floor((lat - Y0) / tr.e - 0.5))
    j = int(math.floor((lon - X0) / tr.a - 0.5))
    return grid.get((i, j))


def cell_nbhd(lon, lat):
    idx = cell_index(lon, lat)
    return cells[idx]["nbhd"] if idx is not None else None


def cell_rad(lon, lat):
    idx = cell_index(lon, lat)
    return cells[idx]["rad"] if idx is not None else None


# ----------------------------------------------------------------- streets
con = sqlite3.connect("out/region18.gpkg")


def gpkg_geom(blob):
    flags = blob[3]
    env = [0, 32, 48, 48, 64][(flags >> 1) & 7]
    return wkb.loads(blob[8 + env:])


seg_geoms = []      # all street segments, UTM
seg_class = []
seg_name = []
seg_len = []
street_rows_all = []
for geom_blob, name, hw, length_m in con.execute("select geom, name, highway, length_m from streets"):
    g = gpkg_geom(geom_blob)
    if g.geom_type == "MultiLineString":
        parts = list(g.geoms)
    elif g.geom_type == "LineString":
        parts = [g]
    else:
        continue
    for part in parts:
        part_utm = sh_transform(FWD.transform, part)
        for k in range(len(part_utm.coords) - 1):
            p0, p1 = part_utm.coords[k], part_utm.coords[k + 1]
            L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if L < 0.5:
                continue
            seg = LineString([p0, p1])
            seg_geoms.append(seg)
            seg_class.append(hw or "unknown")
            seg_name.append(name or "")
            seg_len.append(L)
            street_rows_all.append((seg, hw or "unknown", name or "", L))
S = len(seg_geoms)
print("street segments", S, "total km", round(sum(seg_len) / 1000, 1))
tree = STRtree(seg_geoms)

# ---------------------------------------------------- nearest street distance
for c in cells:
    p = SPoint(c["xm"], c["ym"])
    k = tree.nearest(p)
    c["dist_street_m"] = round(float(seg_geoms[k].distance(p)), 1)

# ------------------------------------------------------- 1. Moran / LISA
z = rad - rad.mean()
z2 = float((z ** 2).sum())
m2 = z2 / N
adj = defaultdict(list)
for (i, j), idx in grid.items():
    for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        k = grid.get((i + di, j + dj))
        if k is not None:
            adj[idx].append(k)
edges = sum(len(v) for v in adj.values())
WSUM = edges

lag = np.array([sum(z[j] for j in adj[i]) for i in range(N)])
I_obs = float((N / WSUM) * (z * lag).sum() / z2)
permI = []
for _ in range(N_PERM):
    zp = RNG.permutation(z)
    lp = np.array([sum(zp[j] for j in adj[i]) for i in range(N)])
    permI.append((N / WSUM) * (zp * lp).sum() / z2)
permI = np.array(permI)
p_global = (1 + int((permI >= I_obs).sum())) / (N_PERM + 1)
p_global_two = (1 + int((np.abs(permI - permI.mean()) >= abs(I_obs - permI.mean())).sum())) / (N_PERM + 1)

lisa = ["none"] * N
lisa_p = [1.0] * N
for i in range(N):
    nbz = adj[i]
    k = len(nbz)
    if k == 0 or z[i] == 0:
        continue
    m = z[nbz]
    obs = m.sum()
    Ii = z[i] * obs / m2
    # conditional permutation: the k neighbours get k random values from the other cells
    jj = RNG.integers(0, N - 1, size=(N_PERM, k))
    jj = np.where(jj >= i, jj + 1, jj)
    plags = z[jj].sum(axis=1)
    zi, li = z[i], obs
    if zi > 0 and li > 0:
        p = (1 + int((plags >= obs).sum())) / (N_PERM + 1)
        q = "HH"
    elif zi < 0 and li < 0:
        p = (1 + int((plags <= obs).sum())) / (N_PERM + 1)
        q = "LL"
    elif zi > 0 and li < 0:
        p = (1 + int((plags <= obs).sum())) / (N_PERM + 1)
        q = "HL"
    else:
        p = (1 + int((plags >= obs).sum())) / (N_PERM + 1)
        q = "LH"
    lisa_p[i] = round(p, 3)
    if p < 0.05:
        lisa[i] = q
for i in range(N):
    cells[i]["lisa"] = lisa[i]
print("Moran I", round(I_obs, 3), "p", round(p_global, 3), "two-sided", round(p_global_two, 3))
print("LISA counts", Counter(lisa))

# LISA cells as GeoJSON for the interactive map
dxg, dyg = tr.a / 2, abs(tr.e) / 2
lisa_feats = []
for c in cells:
    if c["lisa"] == "none":
        continue
    cx, cy = c["lon"], c["lat"]
    ring = [(cx - dxg, cy - dyg), (cx + dxg, cy - dyg), (cx + dxg, cy + dyg),
            (cx - dxg, cy + dyg), (cx - dxg, cy - dyg)]
    lisa_feats.append({"type": "Feature",
                       "properties": {"lisa": c["lisa"], "rad_2025": c["rad"],
                                      "built_pct": c["built_pct"], "nbhd": c["nbhd"]},
                       "geometry": {"type": "Polygon", "coordinates": [ring]}})
json.dump({"type": "FeatureCollection", "features": lisa_feats},
          open("out/region18_night_lisa.geojson", "w"), ensure_ascii=False)
print("LISA features", len(lisa_feats))


# ------------------------------------------------------ 2. contiguous clusters
def components(mask):
    seen = set()
    out = []
    for idx in range(N):
        if not mask[idx] or idx in seen:
            continue
        q = deque([idx])
        seen.add(idx)
        comp = []
        while q:
            u = q.popleft()
            comp.append(u)
            for v in adj[u]:
                if mask[v] and v not in seen:
                    seen.add(v)
                    q.append(v)
        out.append(comp)
    return out


def cluster_row(comp, kind):
    v = rad[comp]
    b = built[comp]
    lon = float(np.mean([cells[i]["lon"] for i in comp]))
    lat = float(np.mean([cells[i]["lat"] for i in comp]))
    nbcount = Counter(cells[i]["nbhd"] for i in comp)
    near = nearest_named(lon, lat, 2)
    return {"kind": kind, "cells": len(comp), "area_ha": round(len(comp) * cell_area / 1e4, 1),
            "length_m": round(len(comp) * max(dx_m, dy_m) / 2 * 2 / 2, 0),
            "nbhd": nbcount.most_common(1)[0][0], "nbhd_mix": "; ".join(
                f"{k} {vv}" for k, vv in nbcount.most_common(3)),
            "lon": round(lon, 5), "lat": round(lat, 5),
            "rad_mean": round(float(v.mean()), 1), "rad_min": round(float(v.min()), 1),
            "rad_max": round(float(v.max()), 1), "built_mean": round(float(b.mean()), 1),
            "near_poi": near[0]["name"] if near else "", "poi_dist_m": near[0]["distance_m"] if near else None,
            "near_poi2": near[1]["name"] if len(near) > 1 else "",
            "poi2_dist_m": near[1]["distance_m"] if len(near) > 1 else None}


# built-up land in the dimmest fifth of the radiance of built-up cells
built_rad = rad[built >= BUILT_MIN]
DIM_BUILT = float(np.percentile(built_rad, 20))
print("built cells", int((built >= BUILT_MIN).sum()), "p20 radiance on built land",
      round(DIM_BUILT, 1), "built cells with rad<25:", int(np.sum((built >= BUILT_MIN) & (rad < DIM))))
masks = {
    "dark_built": [c["built_pct"] >= BUILT_MIN and c["rad"] <= DIM_BUILT for c in cells],
    "bright_nonbuilt": [c["rad"] >= BRIGHT and c["built_pct"] < NONBUILT_MAX for c in cells],
    "dark_all": [c["rad"] < 20.0 for c in cells],
}
cluster_rows = []
for kind, mask in masks.items():
    comps = components(mask)
    comps.sort(key=lambda cc: -len(cc))
    print(kind, "cells", int(np.sum(mask)), "clusters", len(comps),
          "largest ha", round(len(comps[0]) * cell_area / 1e4, 1) if comps else 0)
    for comp in comps:
        if len(comp) >= 2:
            cluster_rows.append(cluster_row(comp, kind))
with open("out/region18_night_clusters.csv", "w", newline="", encoding="utf-8-sig") as f:
    fields = ["kind", "cells", "area_ha", "nbhd", "nbhd_mix", "lon", "lat", "rad_mean", "rad_min",
              "rad_max", "built_mean", "near_poi", "poi_dist_m", "near_poi2", "poi2_dist_m"]
    w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(cluster_rows)

# ------------------------------------------------------- 3. street sampling
def sample_line(seg, step=25.0):
    (x0, y0), (x1, y1) = seg.coords[0], seg.coords[1]
    L = seg.length
    n = max(1, int(math.ceil(L / step)))
    pts = []
    for t in range(n):
        s = (t + 0.5) / n
        pts.append((x0 + (x1 - x0) * s, y0 + (y1 - y0) * s))
    return pts, L / n


class_stats = defaultdict(lambda: {"len_m": 0.0, "vals": []})
nb_street = defaultdict(lambda: {"len_m": 0.0, "dark_m": 0.0, "vals": []})
named_center = defaultdict(lambda: {"len_m": 0.0, "vals": []})
for seg, hw, name, L in street_rows_all:
    pts, dl = sample_line(seg)
    for (x, y) in pts:
        idx = None
        # UTM sample -> lon/lat -> cell
        lon, lat = INV.transform(x, y)
        ci = int(math.floor((lat - Y0) / tr.e - 0.5))
        cj = int(math.floor((lon - X0) / tr.a - 0.5))
        k = grid.get((ci, cj))
        if k is None:
            continue
        v = cells[k]["rad"]
        nb = cells[k]["nbhd"]
        class_stats[hw]["len_m"] += dl
        class_stats[hw]["vals"].append(v)
        nb_street[nb]["len_m"] += dl
        nb_street[nb]["vals"].append(v)
        if v < DIM:
            nb_street[nb]["dark_m"] += dl
        if name:
            named_center[name]["len_m"] += dl
            named_center[name]["vals"].append(v)

road_rows = []
for hw, s in class_stats.items():
    v = np.array(s["vals"])
    if len(v) == 0:
        continue
    road_rows.append({"highway": hw, "length_km": round(s["len_m"] / 1000, 1), "samples": len(v),
                      "rad_mean": round(float(v.mean()), 1), "rad_median": round(float(np.median(v)), 1),
                      "dim_pct": round(100 * float((v < DIM).mean()), 1),
                      "dark_pct": round(100 * float((v < DARK).mean()), 1),
                      "bright_pct": round(100 * float((v >= BRIGHT).mean()), 1)})
road_rows.sort(key=lambda z: -z["length_km"])
with open("out/region18_night_roadclass.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(road_rows[0].keys()))
    w.writeheader()
    w.writerows(road_rows)
print("road classes", [(z["highway"], z["length_km"], z["rad_mean"]) for z in road_rows[:8]])

# named streets centerline vs 60 m buffer
buf = {z["name"]: z for z in csv.DictReader(open("out/region18_night_streets.csv", encoding="utf-8-sig"))}
center_rows = []
for name, s in named_center.items():
    if s["len_m"] < 300 or len(s["vals"]) < 3:
        continue
    v = np.array(s["vals"])
    b = buf.get(name, {})
    center_rows.append({"name": name, "length_m": round(s["len_m"]), "samples": len(v),
                        "center_rad_mean": round(float(v.mean()), 1),
                        "center_dim_pct": round(100 * float((v < DIM).mean()), 1),
                        "buffer60_rad_mean": float(b.get("rad_mean_2025") or 0),
                        "diff_center_minus_buffer": round(float(v.mean()) - float(b.get("rad_mean_2025") or 0), 1),
                        "highway": b.get("highway", "")})
center_rows.sort(key=lambda z: -z["center_rad_mean"])
with open("out/region18_night_streets_centerline.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(center_rows[0].keys()))
    w.writeheader()
    w.writerows(center_rows)

# ------------------------------------------------------- 4. land use overlay
lu = json.load(open("out/region18_landuse.geojson", encoding="utf-8"))["features"]


def lu_cat(p):
    lu_ = (p.get("landuse") or "").strip()
    le_ = (p.get("leisure") or "").strip()
    if le_ in ("park", "garden", "pitch", "swimming_pool", "sports_centre", "sports_hall"):
        return "green/sport"
    if lu_ in ("farmland", "forest", "orchard", "grass", "meadow", "vineyard", "allotments"):
        return "green/farm"
    if lu_ == "residential":
        return "residential"
    if lu_ in ("industrial", "quarry", "military"):
        return "industrial/military"
    if lu_ in ("commercial", "retail"):
        return "commercial/retail"
    if lu_ in ("cemetery", "religious", "construction"):
        return "other_" + lu_
    c = (p.get("class") or "").strip()
    return "built (OSM, no landuse tag)" if c == "built" else ("open (OSM, no landuse tag)" if c == "open" else "")


lu_arr = [shape(f["geometry"]) for f in lu]
lu_cats = [lu_cat(f["properties"]) for f in lu]
lu_tree = STRtree(lu_arr)
pts = np.array([(c["lon"], c["lat"]) for c in cells])
# Shapely 2: tree.query(points) returns (input_idx, tree_idx) pairs
pts_obj = np.array([SPoint(c["lon"], c["lat"]) for c in cells], dtype=object)
qi, ti = lu_tree.query(pts_obj)
prio = {"green/sport": 1, "green/farm": 1, "residential": 1, "industrial/military": 1,
        "commercial/retail": 1, "built (OSM, no landuse tag)": 3, "open (OSM, no landuse tag)": 3}
best_cat = {}
best_prio = {}
for a, b in zip(qi.tolist(), ti.tolist()):
    cat = lu_cats[b]
    pp = prio.get(cat, 2)
    if a not in best_prio or pp < best_prio[a]:
        best_prio[a] = pp
        best_cat[a] = cat
for k, c in enumerate(cells):
    c["lu"] = best_cat.get(k, "not mapped")
lu_rows = []
for cat in sorted(set(c["lu"] for c in cells)):
    cs = [c for c in cells if c["lu"] == cat]
    v = np.array([c["rad"] for c in cs])
    lu_rows.append({"landuse_class": cat, "cells": len(cs), "area_ha": round(len(cs) * cell_area / 1e4, 1),
                    "rad_mean": round(float(v.mean()), 1), "rad_median": round(float(np.median(v)), 1),
                    "dim_pct": round(100 * float((v < DIM).mean()), 1),
                    "bright_pct": round(100 * float((v >= BRIGHT).mean()), 1)})
lu_rows.sort(key=lambda z: -z["area_ha"])
with open("out/region18_night_landuse.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(lu_rows[0].keys()))
    w.writeheader()
    w.writerows(lu_rows)
print("landuse classes", [(z["landuse_class"], z["cells"], z["rad_mean"]) for z in lu_rows[:8]])

# ------------------------------------------- 5. validation vs real VIIRS 2024
v5 = rasterio.open("data/ntl/viirs500_2024.tif")
scale5 = v5.scales[0] if v5.scales and v5.scales[0] else 1.0
from rasterio.windows import from_bounds
w5 = from_bounds(51.20, 35.59, 51.39, 35.72, v5.transform)
a5 = v5.read(1, window=w5).astype(float) * scale5 / 10.0   # -> nW/cm2/sr
t5 = v5.window_transform(w5)
r5, c5 = a5.shape
pairs = []  # (viirs, fine_mean, lon, lat, nbhd)
for i in range(r5):
    for j in range(c5):
        lon = t5.c + (j + 0.5) * t5.a
        lat = t5.f + (i + 0.5) * t5.e
        p = Point(lon, lat)
        nb = None
        for name, pg in nb_prep:
            if pg.contains(p):
                nb = name
                break
        if nb is None:
            continue
        xm, ym = FWD.transform(lon, lat)
        m = (np.abs(np.array([c["xm"] for c in cells]) - xm) <= 232.0) & \
            (np.abs(np.array([c["ym"] for c in cells]) - ym) <= 191.0)
        if m.sum() < 3:
            continue
        pairs.append((float(a5[i, j]), float(rad[m].mean()), lon, lat, nb, int(m.sum())))
pv = np.array([p[0] for p in pairs])
pf = np.array([p[1] for p in pairs])
slope, intercept = np.polyfit(pv, pf, 1)
rval = float(np.corrcoef(pv, pf)[0, 1])
quart = np.percentile(pv, [25, 50, 75])
qnames = ["Q1 darkest", "Q2", "Q3", "Q4 brightest"]
qb = []
for qi_ in range(4):
    lo = -1e9 if qi_ == 0 else quart[qi_ - 1]
    hi = 1e9 if qi_ == 3 else quart[qi_]
    sel = (pv > lo) & (pv <= hi)
    qb.append({"quartile": qnames[qi_], "cells": int(sel.sum()),
               "mean_viirs": round(float(pv[sel].mean()), 1), "mean_fine": round(float(pf[sel].mean()), 1),
               "ratio_fine_to_viirs": round(float(pf[sel].mean() / pv[sel].mean()), 3),
               "mean_diff": round(float((pf[sel] - pv[sel]).mean()), 1)})
ratio = pf / np.maximum(pv, 1e-6)
pair_rows = []
for k, (a, b, lon, lat, nb, n) in enumerate(pairs):
    pair_rows.append({"nbhd": nb, "lon": round(lon, 5), "lat": round(lat, 5), "viirs_2024": round(a, 1),
                      "fine_2025_mean": round(b, 1), "ratio": round(float(ratio[k]), 3), "cells": n})
pair_rows.sort(key=lambda z: -z["ratio"])
with open("out/region18_night_validation_500m.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(pair_rows[0].keys()))
    w.writeheader()
    w.writerows(pair_rows)

# ------------------------------------------------- 6. per neighbourhood table
deep_rows = []
for n in nbs:
    idxs = [k for k, c in enumerate(cells) if c["nbhd"] == n["name"]]
    v = rad[idxs]
    b = built[idxs]
    d = np.array([cells[k]["dist_street_m"] for k in idxs])
    is_built = b >= BUILT_MIN
    is_dim = v <= DIM_BUILT
    is_bright = v >= BRIGHT
    o = old.get(n["name"], {})
    r14 = float(o.get("rad_mean_2014") or 0) / 10.0
    r19 = float(o.get("rad_mean_2019") or 0) / 10.0
    r24 = float(o.get("rad_mean_2024") or 0) / 10.0
    a = acc.get(n["name"], {})
    dd = den.get(n["name"], {})
    out = {
        "neighborhood": n["name"], "zone": n["zone"], "cells": len(idxs),
        "rad_mean_2025": round(float(v.mean()), 2),
        "rad_sum": round(float(v.sum()), 1),
        "share_of_district_rad_pct": round(100 * float(v.sum() / rad.sum()), 1),
        "built_cells": int(is_built.sum()),
        "built_share_pct": round(100 * float(is_built.mean()), 1),
        "built_dim_cells": int((is_built & is_dim).sum()),
        "built_dim_share_pct": round(100 * float((is_built & is_dim).sum() / max(1, is_built.sum())), 1),
        "built_dim_ha": round(float((is_built & is_dim).sum()) * cell_area / 1e4, 1),
        "built_bright_share_pct": round(100 * float((is_built & is_bright).sum() / max(1, is_built.sum())), 1),
        "nonbuilt_bright_cells": int(((~is_built) & is_bright).sum()),
        "nonbuilt_bright_ha": round(float(((~is_built) & is_bright).sum()) * cell_area / 1e4, 1),
        "lisa_HH": int(sum(1 for k in idxs if cells[k]["lisa"] == "HH")),
        "lisa_LL": int(sum(1 for k in idxs if cells[k]["lisa"] == "LL")),
        "lisa_HL": int(sum(1 for k in idxs if cells[k]["lisa"] == "HL")),
        "lisa_LH": int(sum(1 for k in idxs if cells[k]["lisa"] == "LH")),
        "dist_street_mean_m": round(float(d.mean()), 1),
        "rad_vs_dist_street_r": None,
        "street_km": round(nb_street[n["name"]]["len_m"] / 1000, 1),
        "street_dark_km": round(nb_street[n["name"]]["dark_m"] / 1000, 1),
        "street_dark_pct": (round(100 * nb_street[n["name"]]["dark_m"] / nb_street[n["name"]]["len_m"], 1)
                            if nb_street[n["name"]]["len_m"] else None),
        "viirs_2014_nw": round(r14, 1), "viirs_2019_nw": round(r19, 1), "viirs_2024_nw": round(r24, 1),
        "viirs_change_14_24_pct": (round(100 * (r24 - r14) / r14, 1) if r14 else None),
        "population": int(a.get("population") or 0),
        "pop_density": float(a.get("pop_density") or 0),
        "density_built": float(dd.get("density_built") or 0),
        "key_per_1000": float(a.get("key_per_1000") or 0),
        "walk15": float(a.get("walk15") or 0),
        "care800": float(a.get("care800") or 0),
        "rad_per_1000pop": round(float(v.sum()) / int(a.get("population") or 1) * 1000, 3),
    }
    if len(v) >= 3 and v.std() > 0 and d.std() > 0:
        out["rad_vs_dist_street_r"] = round(float(np.corrcoef(v, d)[0, 1]), 2)
    deep_rows.append(out)

# merge gini/top10/bright from 17b output
fine = {r["neighborhood"]: r for r in csv.DictReader(open("out/region18_nightlights_fine.csv", encoding="utf-8-sig"))}
for r in deep_rows:
    f = fine.get(r["neighborhood"], {})
    r["gini_2025"] = round(float(f.get("gini_2025") or 0), 3)
    r["top10_share_2025"] = round(float(f.get("top10_share_2025") or 0), 1)
    r["bright_pct_2025"] = round(float(f.get("bright_pct_2025") or 0), 1)


def add_rank(rows, key, name):
    vals = sorted([r for r in rows if r.get(key) is not None], key=lambda z: -z[key])
    for i, r in enumerate(vals, 1):
        r[name] = i


add_rank(deep_rows, "rad_mean_2025", "rank_rad")
add_rank(deep_rows, "built_dim_share_pct", "rank_built_dim")
add_rank(deep_rows, "gini_2025", "rank_gini")
FIELDS = list(deep_rows[0].keys())
with open("out/region18_night_deep18.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=FIELDS)
    w.writeheader()
    w.writerows(deep_rows)

# ------------------------------------------------------ 7. zones summary
zone_rows = []
for zname, zpg in zone_prep:
    idxs = [k for k, c in enumerate(cells) if zpg.contains(Point(c["lon"], c["lat"]))]
    if not idxs:
        continue
    v = rad[idxs]
    b = built[idxs]
    is_built = b >= BUILT_MIN
    zone_rows.append({"zone": zname, "cells": len(idxs), "area_ha": round(len(idxs) * cell_area / 1e4, 1),
                      "rad_mean_2025": round(float(v.mean()), 1),
                      "lit_pct": round(100 * float((v > LIT).mean()), 1),
                      "bright_pct": round(100 * float((v >= BRIGHT).mean()), 1),
                      "dim_pct": round(100 * float((v < DIM).mean()), 1),
                      "built_dim_share_pct": round(100 * float((is_built & (v <= DIM_BUILT)).sum() / max(1, is_built.sum())), 1)})

# ------------------------------------------------------ 8. correlations
def pearson(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    m = np.isfinite(a) & np.isfinite(b)
    a, b = a[m], b[m]
    if len(a) < 3 or a.std() == 0 or b.std() == 0:
        return None
    return round(float(np.corrcoef(a, b)[0, 1]), 2)


rr = [r["rad_mean_2025"] for r in deep_rows]
corr = {
    "cell_rad_vs_built_pct": pearson(rad, built),
    "cell_rad_vs_dist_street": pearson(rad, [c["dist_street_m"] for c in cells]),
    "nh_rad_vs_built_dim_pct": pearson(rr, [r["built_dim_share_pct"] for r in deep_rows]),
    "nh_rad_vs_gini": pearson(rr, [r["gini_2025"] for r in deep_rows]),
    "nh_rad_vs_dist_street": pearson(rr, [r["dist_street_mean_m"] for r in deep_rows]),
    "nh_rad_vs_street_dark_pct": pearson(rr, [r["street_dark_pct"] for r in deep_rows]),
    "nh_rad_vs_viirs_change_14_24": pearson(rr, [r["viirs_change_14_24_pct"] for r in deep_rows]),
    "nh_rad_vs_pop_density": pearson(rr, [r["pop_density"] for r in deep_rows]),
    "nh_rad_vs_density_built": pearson(rr, [r["density_built"] for r in deep_rows]),
    "nh_rad_vs_key_per_1000": pearson(rr, [r["key_per_1000"] for r in deep_rows]),
    "nh_rad_vs_walk15": pearson(rr, [r["walk15"] for r in deep_rows]),
    "nh_rad_vs_care800": pearson(rr, [r["care800"] for r in deep_rows]),
    "nh_gini_vs_pop_density": pearson([r["gini_2025"] for r in deep_rows], [r["pop_density"] for r in deep_rows]),
    "nh_bright_vs_viirs_2024": pearson([r["bright_pct_2025"] for r in deep_rows],
                                       [r["viirs_2024_nw"] for r in deep_rows]),
}

# ------------------------------------------------------------------- map png
vmax = float(np.percentile(rad, 98))


def bg(v):
    t = min(1.0, max(0.0, v / vmax))
    return (int(18 + 90 * t), int(22 + 85 * t), int(45 + 95 * t))


LISA_COL = {"HH": (255, 110, 30), "LL": (40, 120, 255), "HL": (255, 40, 160), "LH": (0, 220, 220)}
S = 8
SY = max(1, int(round(S * dy_m / dx_m)))
img = Image.new("RGB", (cols * S, rows * SY), (5, 5, 15))
dr = ImageDraw.Draw(img)
for c in cells:
    x0, y0 = c["col"] * S, c["row"] * SY
    col = LISA_COL.get(c["lisa"], bg(c["rad"]))
    dr.rectangle([x0, y0, x0 + S - 1, y0 + SY - 1], fill=col)


def to_px(lon, lat):
    return ((lon - tr.c) / tr.a) * S, ((lat - tr.f) / tr.e) * SY


for n in nbs:
    g = n["geom"]
    polys = [g] if g.geom_type == "Polygon" else list(g.geoms)
    for poly in polys:
        dr.line([to_px(x, y) for x, y in poly.exterior.coords], fill=(255, 255, 255), width=2)
# legend
lx, ly = 8, 8
for lab, col in (("HH bright cluster", LISA_COL["HH"]), ("LL dark cluster", LISA_COL["LL"]),
                 ("HL bright island", LISA_COL["HL"]), ("LH dark hole", LISA_COL["LH"])):
    dr.rectangle([lx, ly, lx + 14, ly + 14], fill=col, outline=(255, 255, 255))
    dr.text((lx + 20, ly + 1), lab, fill=(255, 255, 255))
    ly += 20
img.save("out/region18_night_deep_map.png")

# ------------------------------------------------------------------- summary
def top_list(key, n=5, reverse=True):
    rows = sorted([r for r in deep_rows if r.get(key) is not None], key=lambda z: -z[key] if reverse else z[key])
    return [{k: r[k] for k in ("neighborhood", key, "rad_mean_2025", "gini_2025")} for r in rows[:n]]


summary = {
    "source": ("SUPR-NTL 2025 ~137 m (MindEarth, model downscaling of VIIRS-DNB 2025 + Sentinel-2, "
               "CC BY 4.0, DOI 10.5281/zenodo.24776933); real VIIRS VNL V2 500 m 2014/2019/2024; "
               "GHSL built 2020; OSM streets, land use and POIs."),
    "cells": N,
    "cell_area_ha": round(cell_area / 1e4, 2),
    "morans_I_137m": round(I_obs, 3),
    "morans_I_p_perm": round(p_global, 3),
    "morans_I_p_two_sided": round(p_global_two, 3),
    "morans_I_perm_mean": round(float(permI.mean()), 3),
    "morans_I_perm_sd": round(float(permI.std()), 3),
    "lisa_counts": dict(Counter(lisa)),
    "lisa_area_ha": {k: round(v * cell_area / 1e4, 1) for k, v in Counter(lisa).items()},
    "lisa_examples": {
        "HH": [{k: cells[i][k] for k in ("nbhd", "lon", "lat", "rad", "built_pct")} |
               {"near": nearest_named(cells[i]["lon"], cells[i]["lat"], 2)}
               for i in [k for k in range(N) if cells[k]["lisa"] == "HH"][:8]],
        "LL": [{k: cells[i][k] for k in ("nbhd", "lon", "lat", "rad", "built_pct")} |
               {"dist_street_m": cells[i]["dist_street_m"],
                "near": nearest_named(cells[i]["lon"], cells[i]["lat"], 2)}
               for i in sorted([k for k in range(N) if cells[k]["lisa"] == "LL"],
                               key=lambda k: cells[k]["rad"])[:8]],
        "HL": [{k: cells[i][k] for k in ("nbhd", "lon", "lat", "rad", "built_pct", "lu")}
               for i in sorted([k for k in range(N) if cells[k]["lisa"] == "HL"],
                               key=lambda k: -cells[k]["rad"])[:8]],
        "LH": [{k: cells[i][k] for k in ("nbhd", "lon", "lat", "rad", "built_pct", "lu")}
               for i in sorted([k for k in range(N) if cells[k]["lisa"] == "LH"],
                               key=lambda k: cells[k]["rad"])[:8]],
    },
    "clusters": {
        "dim_built_threshold_rad": round(DIM_BUILT, 1),
        "built_cells": int((built >= BUILT_MIN).sum()),
        "built_cells_below_25": int(np.sum((built >= BUILT_MIN) & (rad < DIM))),
        "dark_built_cells": int(np.sum(masks["dark_built"])),
        "dark_built_ha": round(float(np.sum(masks["dark_built"])) * cell_area / 1e4, 1),
        "dark_built_clusters_ge2": sum(1 for z in cluster_rows if z["kind"] == "dark_built"),
        "bright_nonbuilt_cells": int(np.sum(masks["bright_nonbuilt"])),
        "bright_nonbuilt_ha": round(float(np.sum(masks["bright_nonbuilt"])) * cell_area / 1e4, 1),
        "bright_nonbuilt_clusters_ge2": sum(1 for z in cluster_rows if z["kind"] == "bright_nonbuilt"),
        "dark_all_cells_below20": int(np.sum(masks["dark_all"])),
        "largest_dark_built": [z for z in cluster_rows if z["kind"] == "dark_built"][:12],
        "largest_bright_nonbuilt": [z for z in cluster_rows if z["kind"] == "bright_nonbuilt"][:12],
        "largest_dark_all": [z for z in cluster_rows if z["kind"] == "dark_all"][:8],
    },
    "landuse_tagged_cells": len(best_prio),
    "streets": {
        "road_classes": road_rows,
        "dark_street_km_total": round(sum(nb_street[nb]["dark_m"] for nb in nb_street) / 1000, 1),
        "street_km_sampled": round(sum(nb_street[nb]["len_m"] for nb in nb_street) / 1000, 1),
        "centerline_top": center_rows[:8],
        "centerline_bottom": center_rows[-8:][::-1],
        "buffer_vs_center_mean_diff": round(float(np.mean([z["diff_center_minus_buffer"] for z in center_rows])), 2),
        "buffer_vs_center_r": pearson([z["center_rad_mean"] for z in center_rows],
                                      [z["buffer60_rad_mean"] for z in center_rows]),
        "streets_named": len(center_rows),
    },
    "landuse": lu_rows,
    "distance_to_street": {
        "cell_r": corr["cell_rad_vs_dist_street"],
        "dark_built_mean_m": round(float(np.mean([c["dist_street_m"] for c in cells
                                                  if c["rad"] <= DIM_BUILT and c["built_pct"] >= BUILT_MIN])), 1),
        "bright_built_mean_m": round(float(np.mean([c["dist_street_m"] for c in cells
                                                    if c["rad"] >= BRIGHT and c["built_pct"] >= BUILT_MIN])), 1),
        "district_mean_m": round(float(np.mean([c["dist_street_m"] for c in cells])), 1),
    },
    "validation_2024_500m": {
        "cells": len(pairs), "pearson_r": round(rval, 3), "r2": round(rval * rval, 3),
        "slope_fine_on_viirs": round(float(slope), 3), "intercept": round(float(intercept), 2),
        "mean_viirs": round(float(pv.mean()), 2), "mean_fine": round(float(pf.mean()), 2),
        "ratio": round(float(pf.mean() / pv.mean()), 3),
        "by_quartile": qb,
        "most_over": pair_rows[:6],
        "most_under": pair_rows[-6:][::-1],
    },
    "neighbourhoods_deep": [{k: r[k] for k in (
        "rank_rad", "neighborhood", "rad_mean_2025", "gini_2025", "bright_pct_2025",
        "built_dim_share_pct", "built_dim_ha", "nonbuilt_bright_ha", "lisa_HH", "lisa_LL",
        "lisa_HL", "lisa_LH", "street_km", "street_dark_pct", "street_dark_km", "viirs_change_14_24_pct",
        "rad_vs_dist_street_r", "dist_street_mean_m", "share_of_district_rad_pct")} for r in
        sorted(deep_rows, key=lambda z: z["rank_rad"])],
    "rank_built_dim_bad": top_list("built_dim_share_pct", 5),
    "least_built_dim": top_list("built_dim_share_pct", 5, reverse=False),
    "rank_street_dark": top_list("street_dark_pct", 5),
    "zones": zone_rows,
    "correlations_pearson_r": corr,
    "limits": ("137 m product is a neural-network downscaling of VIIRS-DNB 2025 (values clipped at "
               "200 nW/cm2/sr, <5 noisy), not a direct sensor; 2025 is the only open year, so no "
               "137 m time change exists. Real 2024 VIIRS 500 m is the newest real comparison and "
               "the fine layer reads on average ~21% higher there (product bias, not growth). "
               "LISA and clusters use 4-neighbour contiguity and 199 permutations (p<0.05). "
               "Street sampling uses 25 m points on mapped OSM centrelines; unmapped alleys are "
               "absent and a point sample can differ from the 60 m buffer by a few nW. Land-use "
               "polygons are OSM only and cover part of the district; 'not mapped' cells are "
               "mostly residential blocks and roads. Radiance is a proxy for activity and light, "
               "not a measure of services."),
}
json.dump(summary, open("data/night18_deep.json", "w"), ensure_ascii=False, indent=1)

print("=== SUMMARY ===")
for k in ("cells", "morans_I_137m", "morans_I_p_perm", "morans_I_p_two_sided", "lisa_counts",
          "lisa_area_ha", "validation_2024_500m", "distance_to_street", "correlations_pearson_r"):
    v = summary[k]
    if k == "validation_2024_500m":
        v = {kk: vv for kk, vv in v.items() if kk not in ("most_over", "most_under")}
    print(k, "=", json.dumps(v, ensure_ascii=False))
print("zones", zone_rows)
print("landuse", [(z["landuse_class"], z["area_ha"], z["rad_mean"], z["dim_pct"], z["bright_pct"]) for z in lu_rows])
print("rank_built_dim", json.dumps(summary["rank_built_dim_bad"], ensure_ascii=False))
print("least_built_dim", json.dumps(summary["least_built_dim"], ensure_ascii=False))
print("rank_street_dark", json.dumps(summary["rank_street_dark"], ensure_ascii=False))
print("streets_center", summary["streets"]["centerline_top"][:5], summary["streets"]["centerline_bottom"][:5],
      summary["streets"]["buffer_vs_center_mean_diff"], summary["streets"]["buffer_vs_center_r"],
      summary["streets"]["dark_street_km_total"])
print("clusters:")
for z in summary["clusters"]["largest_dark_built"][:10]:
    print("  DB", z["area_ha"], "ha", z["nbhd"], z["rad_mean"], "built", z["built_mean"],
          "| near:", z["near_poi"], z["poi_dist_m"])
for z in summary["clusters"]["largest_bright_nonbuilt"][:10]:
    print("  BN", z["area_ha"], "ha", z["nbhd"], z["rad_mean"], "built", z["built_mean"],
          "| near:", z["near_poi"], z["poi_dist_m"])
print("LISA examples:")
for q in ("HH", "LL", "HL", "LH"):
    print(" ", q)
    for e in summary["lisa_examples"][q][:4]:
        print("   ", e["nbhd"], e["rad"], "built", e["built_pct"], e.get("lu", ""),
              [t["name"] for t in e["near"]], [t["distance_m"] for t in e["near"]])
print("deep rows:")
for r in sorted(deep_rows, key=lambda z: z["rank_rad"]):
    print(f"  {r['rank_rad']:2d} {r['neighborhood']}: rad {r['rad_mean_2025']} gini {r['gini_2025']} "
          f"built_dim {r['built_dim_share_pct']}% ({r['built_dim_ha']}ha) nonbuilt_br {r['nonbuilt_bright_ha']}ha "
          f"HH {r['lisa_HH']} LL {r['lisa_LL']} HL {r['lisa_HL']} LH {r['lisa_LH']} "
          f"st_dark {r['street_dark_pct']}% chg {r['viirs_change_14_24_pct']}% r_st {r['rad_vs_dist_street_r']}")
print("roadclass_top", [(z["highway"], z["length_km"], z["rad_mean"], z["dim_pct"], z["bright_pct"]) for z in road_rows[:7]])
