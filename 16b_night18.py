"""Nighttime satellite-light analysis for District 18 neighbourhoods.

Real data (open, no login):
  Annual VIIRS Nighttime Lights V2 (Elvidge et al. 2021), 500 m, global,
  annual average radiance, 0-2000 scale (10 x nW/cm2/sr), from Zenodo
  record 17294744 (CC BY 4.0):
    data/ntl/viirs500_2014.tif, viirs500_2019.tif, viirs500_2024.tif
  The 2024 file has scale 10 in its metadata; the script applies it.
  A 1 km harmonised DMSP/VIIRS file (figshare 9828827) was checked too but
  every pixel in District 18 is 53-63 (saturated), so it cannot rank
  neighbourhoods; it is not used.

Method
  - 500 m pixels whose centre falls inside a neighbourhood polygon.
  - Per neighbourhood and year: mean, median, max, p90 radiance; lit share
    (radiance > 0.5), bright share (>= 10 nW/cm2/sr), sum, Gini across
    pixels, and radiance per 1000 people.
  - Change 2014 -> 2024: mean change, % change, lit-share change.
  - Pearson r across 15 neighbourhoods: mean radiance 2024 with population
    density, density on built land, key services per 1000, walk15,
    transit_800, care800.
  - Hot cells (top 10% of district pixels) with nearest named POI; dark
    cells (bottom 10%).

Outputs
  out/region18_nightlights.csv      one row per neighbourhood
  out/region18_night_cells.geojson  500 m cells with radiance 2014/2019/2024
  out/region18_night_map.png        radiance 2024 map + neighbourhood borders
  data/night18.json                 method, correlations, hotspots, limits
"""
import csv
import json
import math

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from rasterio.windows import from_bounds
from shapely.geometry import Point, shape
from shapely.ops import transform as sh_transform
from pyproj import Transformer

WGS, UTM = "EPSG:4326", "EPSG:32639"
FWD = Transformer.from_crs(WGS, UTM, always_xy=True)
YEARS = [2014, 2019, 2024]
BBOX = (51.20, 35.59, 51.39, 35.72)
LIT = 50.0     # 0-2000 scale (5 nW/cm2/sr), above background noise
BRIGHT = 450.0 # 45 nW/cm2/sr
DIM = 300.0    # 30 nW/cm2/sr, below district median

# ---------------------------------------------------------------------- input
areas = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]
nbs = []
for f in areas:
    p = f["properties"]
    if p["level"] != "11":
        continue
    g = shape(f["geometry"])
    nbs.append({"name": p["name"], "zone": p.get("zone", ""), "geom": g})

acc = {r["name"]: r for r in csv.DictReader(open("out/region18_access.csv", encoding="utf-8-sig"))}
den = {r["neighborhood"]: r for r in csv.DictReader(open("out/region18_density.csv", encoding="utf-8-sig"))}
pois = list(csv.DictReader(open("out/region18_pois.csv", encoding="utf-8-sig")))

# ------------------------------------------------------------------ VIIRS 500 m
def read_viirs(year):
    r = rasterio.open(f"data/ntl/viirs500_{year}.tif")
    w = from_bounds(*BBOX, r.transform)
    a = r.read(1, window=w).astype(float)
    scale = r.scales[0] if r.scales and r.scales[0] else 1.0
    a = a * scale
    a[a < 0] = 0.0
    return a, r.window_transform(w)

viirs = {y: read_viirs(y) for y in YEARS}
arr, tr = viirs[2024]
rows, cols = arr.shape
print("grid", rows, "x", cols, "pixel deg", round(tr.a, 5))

cells = []
for i in range(rows):
    for j in range(cols):
        cx = tr.c + (j + 0.5) * tr.a
        cy = tr.f + (i + 0.5) * tr.e
        p = Point(cx, cy)
        nb = next((n["name"] for n in nbs if n["geom"].contains(p)), None)
        if nb is None:
            continue
        cells.append({"row": i, "col": j, "lon": round(cx, 4), "lat": round(cy, 4), "nbhd": nb,
                      **{f"r_{y}": round(float(viirs[y][0][i, j]), 2) for y in YEARS}})
print("district cells:", len(cells))


def gini(vals):
    v = np.sort(np.asarray(vals, dtype=float))
    if v.sum() == 0:
        return 0.0
    n = len(v)
    return float((2 * np.arange(1, n + 1) - n - 1).dot(v) / (n * v.sum()))


# ------------------------------------------------------------- per neighborhood
named = [r for r in pois if r["name"]]
def nearest_named(lon, lat):
    best, bd = None, 1e9
    for r in named:
        d = (float(r["lon"]) - lon) ** 2 + (float(r["lat"]) - lat) ** 2
        if d < bd:
            bd, best = d, r
    return (best["name"], best["category_code"], round(math.sqrt(bd) * 111000)) if best else None


out_rows = []
for n in nbs:
    cs = [c for c in cells if c["nbhd"] == n["name"]]
    row = {"neighborhood": n["name"], "zone": n["zone"], "cells_500m": len(cs)}
    for y in YEARS:
        v = np.array([c[f"r_{y}"] for c in cs], dtype=float)
        row[f"rad_mean_{y}"] = round(float(v.mean()), 2) if len(v) else None
        row[f"rad_max_{y}"] = round(float(v.max()), 1) if len(v) else None
        row[f"lit_{y}"] = round(100 * float((v > LIT).mean()), 1) if len(v) else None
        if y == 2024:
            row["rad_median_2024"] = round(float(np.median(v)), 2) if len(v) else None
            row["rad_p90_2024"] = round(float(np.percentile(v, 90)), 1) if len(v) else None
            row["bright_2024"] = round(100 * float((v >= BRIGHT).mean()), 1) if len(v) else None
            row["dim_2024"] = round(100 * float((v < DIM).mean()), 1) if len(v) else None
            row["rad_sum_2024"] = round(float(v.sum()), 1) if len(v) else 0
            row["gini_2024"] = round(gini(v), 3) if len(v) else None
    row["rad_change"] = round(row["rad_mean_2024"] - row["rad_mean_2014"], 2)
    row["rad_change_pct"] = round(100 * row["rad_change"] / row["rad_mean_2014"], 1) if row["rad_mean_2014"] else None
    row["lit_change"] = round(row["lit_2024"] - row["lit_2014"], 1)
    a = acc.get(n["name"], {})
    dd = den.get(n["name"], {})
    row["population"] = int(a.get("population") or 0)
    row["pop_density"] = float(a.get("pop_density") or 0)
    row["density_built"] = float(dd.get("density_built") or 0)
    row["key_per_1000"] = float(a.get("key_per_1000") or 0)
    row["walk15"] = float(a.get("walk15") or 0)
    row["transit_800"] = float(a.get("transit_800") or 0)
    row["care800"] = float(a.get("care800") or 0)
    row["rad_per_1000pop"] = round(row["rad_sum_2024"] / row["population"] * 1000, 2) if row["population"] else None
    out_rows.append(row)
    print(f"  {n['name']}: rad 2024 {row['rad_mean_2024']} (2014 {row['rad_mean_2014']}) "
          f"chg {row['rad_change']:+.1f} ({row['rad_change_pct']}%) lit% {row['lit_2024']}")

FIELDS = list(out_rows[0].keys())
with open("out/region18_nightlights.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=FIELDS)
    w.writeheader()
    w.writerows(out_rows)

# ------------------------------------------------------------------ cells geojson
feats = []
for c in cells:
    cx, cy = c["lon"], c["lat"]
    dx, dy = tr.a / 2, abs(tr.e) / 2
    ring = [(cx - dx, cy - dy), (cx + dx, cy - dy), (cx + dx, cy + dy),
            (cx - dx, cy + dy), (cx - dx, cy - dy)]
    feats.append({"type": "Feature",
                  "properties": {"nbhd": c["nbhd"], "rad_2014": c["r_2014"],
                                 "rad_2019": c["r_2019"], "rad_2024": c["r_2024"],
                                 "change_14_24": round(c["r_2024"] - c["r_2014"], 2)},
                  "geometry": {"type": "Polygon", "coordinates": [ring]}})
json.dump({"type": "FeatureCollection", "features": feats},
          open("out/region18_night_cells.geojson", "w"), ensure_ascii=False)

# ------------------------------------------------------------------- map png
vmax = float(np.percentile([c["r_2024"] for c in cells], 98))
def colour(v):
    t = min(1.0, max(0.0, v / vmax))
    if t < 0.25:
        u = t / 0.25
        return (int(8 + 30 * u), int(10 + 20 * u), int(40 + 60 * u))
    if t < 0.55:
        u = (t - 0.25) / 0.30
        return (int(38 + 180 * u), int(30 + 60 * u), int(100 - 60 * u))
    if t < 0.8:
        u = (t - 0.55) / 0.25
        return (int(218 + 37 * u), int(90 + 110 * u), int(40 - 20 * u))
    u = (t - 0.8) / 0.2
    return (255, int(200 + 55 * u), int(20 + 235 * u))

S = 14
img = Image.new("RGB", (cols * S, rows * S), (5, 5, 15))
dr = ImageDraw.Draw(img)
for c in cells:
    x0, y0 = c["col"] * S, c["row"] * S
    dr.rectangle([x0, y0, x0 + S - 1, y0 + S - 1], fill=colour(c["r_2024"]))

def to_px(lon, lat):
    return ((lon - tr.c) / tr.a) * S, ((lat - tr.f) / tr.e) * S

for n in nbs:
    g = n["geom"]
    polys = [g] if g.geom_type == "Polygon" else list(g.geoms)
    for poly in polys:
        dr.line([to_px(x, y) for x, y in poly.exterior.coords], fill=(255, 255, 255), width=2)
img.save("out/region18_night_map.png")

# ------------------------------------------------------------------ correlations
def pearson(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 3 or a.std() == 0 or b.std() == 0:
        return None
    return round(float(np.corrcoef(a, b)[0, 1]), 2)

r24 = [r["rad_mean_2024"] for r in out_rows]
corr = {
    "pop_density": pearson(r24, [r["pop_density"] for r in out_rows]),
    "density_built": pearson(r24, [r["density_built"] for r in out_rows]),
    "key_per_1000": pearson(r24, [r["key_per_1000"] for r in out_rows]),
    "walk15": pearson(r24, [r["walk15"] for r in out_rows]),
    "transit_800": pearson(r24, [r["transit_800"] for r in out_rows]),
    "care800": pearson(r24, [r["care800"] for r in out_rows]),
    "rad_2014_rad_2024": pearson([r["rad_mean_2014"] for r in out_rows], r24),
}

allv = [c["r_2024"] for c in cells]
p90, p10 = np.percentile(allv, 90), np.percentile(allv, 10)
hot = sorted([c for c in cells if c["r_2024"] >= p90], key=lambda z: -z["r_2024"])[:10]
dark = sorted([c for c in cells if c["r_2024"] <= p10], key=lambda z: z["r_2024"])[:10]
hotspots = [{"nbhd": c["nbhd"], "lon": c["lon"], "lat": c["lat"], "rad_2024": c["r_2024"],
             "near": nearest_named(c["lon"], c["lat"])} for c in hot]
dark_spots = [{"nbhd": c["nbhd"], "lon": c["lon"], "lat": c["lat"], "rad_2024": c["r_2024"]}
              for c in dark]
chg = sorted(out_rows, key=lambda r: -(r["rad_change"] or 0))
summary = {
    "source": "Annual VIIRS Nighttime Lights V2 (Elvidge et al. 2021), 500 m, "
              "annual average radiance, 0-2000 scale = 10 x nW/cm2/sr; "
              "Zenodo record 17294744 (CC BY 4.0)",
    "years": YEARS,
    "district_cells": len(cells),
    "district_rad_mean": {str(y): round(float(np.mean([c[f'r_{y}'] for c in cells])), 2) for y in YEARS},
    "district_rad_sum": {str(y): round(float(sum(c[f'r_{y}'] for c in cells)), 1) for y in YEARS},
    "district_lit_share": {str(y): round(100 * float(np.mean([c[f'r_{y}'] > LIT for c in cells])), 1) for y in YEARS},
    "district_gini_2024": round(gini(allv), 3),
    "most_lit": [{"name": r["neighborhood"], "rad_mean_2024": r["rad_mean_2024"]} for r in
                 sorted(out_rows, key=lambda z: -(z["rad_mean_2024"] or 0))[:5]],
    "least_lit": [{"name": r["neighborhood"], "rad_mean_2024": r["rad_mean_2024"]} for r in
                  sorted(out_rows, key=lambda z: (z["rad_mean_2024"] or 0))[:5]],
    "fastest_change_2014_2024": [{"name": r["neighborhood"], "rad_change": r["rad_change"],
                                  "rad_change_pct": r["rad_change_pct"]} for r in chg[:3]],
    "slowest_or_negative_change": [{"name": r["neighborhood"], "rad_change": r["rad_change"],
                                    "rad_change_pct": r["rad_change_pct"]} for r in chg[-3:]][::-1],
    "correlations_pearson_r_rad_mean_2024": corr,
    "hotspots_top10": hotspots,
    "dark_cells_bottom10": dark_spots,
    "limits": ("500 m pixels: a small neighbourhood has 3-10 pixels. Radiance "
               "is a proxy for activity, not a service measure: a bright empty "
               "highway or a lit warehouse counts as light. VIIRS is a "
               "cloud-free annual average; it does not show street-level "
               "lamps. A 1 km harmonised DMSP/VIIRS file was checked and is "
               "saturated (53-63) across the whole district, so it is not used.")
}
json.dump(summary, open("data/night18.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in summary.items() if k not in ("hotspots_top10", "dark_cells_bottom10")},
                 ensure_ascii=False, indent=1))
