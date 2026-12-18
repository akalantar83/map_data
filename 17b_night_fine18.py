"""Fine-scale (137 m) nighttime-light analysis for District 18 neighbourhoods.

Real data (open, no login):
  SUPR-NTL (MindEarth 2026), World Super-Resolution Nighttime Lights, 2025,
  ~137 m grid, GeoZarr on Source Cooperative, CC BY 4.0,
  DOI 10.5281/zenodo.24776933.
  It is a GAN downscaling of the NASA Black Marble VIIRS-DNB 2025 annual
  median (clipped at 200 nW/cm2/sr) guided by Sentinel-2 daytime imagery.
  Values are model estimates, not direct sensor pixels.  Values < 5 nW/cm2/sr
  are noisy.  Read from the public S3 store and saved locally as
  data/ntl/supr_ntl_2025_d18.tif (small crop, ~65 KB).
Reference coarse layer:
  Annual VIIRS Nighttime Lights V2 (Elvidge et al. 2021), 500 m, 2024,
  data/ntl/viirs500_2024.tif (scale 10 -> nW/cm2/sr).
  VIIRS VNL v2.2 2025 is newer but EOG now requires an account (June 2026),
  so the 2025 fine layer is the newest open data.

Method
  - 137 m pixels whose centre falls inside a neighbourhood polygon.
  - Per neighbourhood 2025: mean, median, p90, max, std, lit share (>5),
    bright share (>=60), dim share (<25), dark share (<10), Gini across
    pixels, top-10% concentration share, radiance sum, radiance per 1000
    people, and comparison with the 2024 500 m mean (different product ->
    reported as fine-vs-coarse, not as a change over time).
  - Rank of neighbourhoods; Pearson r across 15 neighbourhoods with
    population density, built share, key services per 1000, walk15,
    transit_800, care800.
  - Cell-level r of 137 m radiance with GHSL built surface (100 m, 2020)
    and share of bright cells that are NOT built (roads, industry yards).
  - Aggregation of the 137 m layer to the 500 m VIIRS grid compared with
    real VIIRS 2024 (Pearson r, mean ratio) - validation of the fine layer.
  - Top 15 hot cells and 20 dark cells with nearest named POI.
  - Street-level: mean 137 m radiance within 60 m of each named street
    (geometry from out/region18.gpkg, layer streets), streets >= 300 m.

Outputs
  out/region18_nightlights_fine.csv     one row per neighbourhood
  out/region18_night_cells_fine.geojson 137 m cells, radiance 2025
  out/region18_night_map_fine.png       137 m map + neighbourhood borders
  out/region18_night_streets.csv        named streets, mean radiance
  data/night18_fine.json                summary, correlations, hotspots, limits
"""
import csv
import json
import math
import os
import sqlite3

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from rasterio.transform import from_origin
from shapely import wkb, contains_xy
from shapely.geometry import Point, shape, LineString
from shapely.ops import transform as sh_transform
from shapely.prepared import prep
from pyproj import Transformer

WGS, UTM = "EPSG:4326", "EPSG:32639"
FWD = Transformer.from_crs(WGS, UTM, always_xy=True)
INV = Transformer.from_crs(UTM, WGS, always_xy=True)
BBOX = (51.20, 35.59, 51.39, 35.72)
FINE_TIF = "data/ntl/supr_ntl_2025_d18.tif"
LIT = 5.0       # nW/cm2/sr; below this SUPR-NTL is noisy
DARK = 10.0
DIM = 25.0
BRIGHT = 60.0
YEAR = 2025

# ---------------------------------------------------------------------- input
areas = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]
nbs = []
for f in areas:
    p = f["properties"]
    if p["level"] != "11":
        continue
    nbs.append({"name": p["name"], "zone": p.get("zone", ""),
                "geom": shape(f["geometry"]), "geom_utm": sh_transform(FWD.transform, shape(f["geometry"]))})
acc = {r["name"]: r for r in csv.DictReader(open("out/region18_access.csv", encoding="utf-8-sig"))}
den = {r["neighborhood"]: r for r in csv.DictReader(open("out/region18_density.csv", encoding="utf-8-sig"))}
old = {r["neighborhood"]: r for r in csv.DictReader(open("out/region18_nightlights.csv", encoding="utf-8-sig"))}
pois = [r for r in csv.DictReader(open("out/region18_pois.csv", encoding="utf-8-sig")) if r["name"]]

# ------------------------------------------------------------- fine 137 m layer
def fetch_fine():
    if os.path.exists(FINE_TIF):
        return
    import xarray as xr
    from obstore.store import S3Store
    from zarr.storage import ObjectStore
    s3 = S3Store("eu-central-1.opendata.source.coop", prefix="mindearth/supr-ntl/supr-ntl-world.zarr",
                 region="eu-central-1", skip_signature=True)
    ds = xr.open_zarr(ObjectStore(s3, read_only=True), group="0", consolidated=False)
    sub = ds["me-DNB"].sel(time="2025-01-01", x=slice(BBOX[0], BBOX[2]), y=slice(BBOX[3], BBOX[1])).load()
    arr = np.asarray(sub.values, dtype="float32")
    dx = float(sub.x[1] - sub.x[0]); dy = float(sub.y[0] - sub.y[1])
    tr = from_origin(float(sub.x[0]) - dx / 2, float(sub.y[0]) + dy / 2, dx, dy)
    os.makedirs(os.path.dirname(FINE_TIF), exist_ok=True)
    with rasterio.open(FINE_TIF, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1,
                       dtype="float32", crs=WGS, transform=tr, compress="deflate") as dst:
        dst.write(arr, 1)

fetch_fine()
r = rasterio.open(FINE_TIF)
arr = r.read(1).astype(float)
tr = r.transform
rows, cols = arr.shape
print("fine grid", rows, "x", cols, "pixel deg", round(tr.a, 6))
dx_m = 111320 * math.cos(math.radians(35.65)) * tr.a
dy_m = 110950 * abs(tr.e)
cell_area = dx_m * dy_m
print("pixel m", round(dx_m, 1), "x", round(dy_m, 1), "area m2", round(cell_area))

nb_prep = [(n["name"], prep(n["geom"]), n["geom"]) for n in nbs]
cells = []
for i in range(rows):
    cy = tr.f + (i + 0.5) * tr.e
    for j in range(cols):
        cx = tr.c + (j + 0.5) * tr.a
        v = float(arr[i, j])
        p = Point(cx, cy)
        nb = None
        for name, pg, g in nb_prep:
            if pg.contains(p):
                nb = name
                break
        if nb is None:
            continue
        xm, ym = FWD.transform(cx, cy)
        cells.append({"row": i, "col": j, "lon": round(cx, 5), "lat": round(cy, 5), "nbhd": nb,
                      "rad": round(v, 2), "xm": xm, "ym": ym})
print("district 137 m cells:", len(cells))

def gini(vals):
    v = np.sort(np.asarray(vals, dtype=float))
    if v.sum() == 0:
        return 0.0
    n = len(v)
    return float((2 * np.arange(1, n + 1) - n - 1).dot(v) / (n * v.sum()))

# ------------------------------------------------------------------ GHSL built
br = rasterio.open("data/ghsl/GHS_BUILT_S_E2020_GLOBE_R2023A_4326_3ss_V1_0_R6_C24.tif")
b_left, b_top = br.bounds.left, br.bounds.top
b_res = br.res[0]
for c in cells:
    bc = int((c["lon"] - b_left) / b_res)
    brw = int((b_top - c["lat"]) / b_res)
    val = float(br.read(1, window=((brw, brw + 1), (bc, bc + 1)))[0, 0])
    c["built_pct"] = round(min(100.0, val / 100.0), 1)  # GHSL cell = 100 m x 100 m = 10000 m2

# ------------------------------------------------------------- per neighborhood
def nearest_named(lon, lat):
    best, bd = None, 1e9
    for p in pois:
        d = (float(p["lon"]) - lon) ** 2 + (float(p["lat"]) - lat) ** 2
        if d < bd:
            bd, best = d, p
    return ({"name": best["name"], "category": best["category"],
             "distance_m": round(math.sqrt(bd) * 111000)} if best else None)


out_rows = []
for n in nbs:
    cs = [c for c in cells if c["nbhd"] == n["name"]]
    v = np.array([c["rad"] for c in cs], dtype=float)
    row = {"neighborhood": n["name"], "zone": n["zone"], "cells_137m": len(cs),
           "area_km2": round(len(cs) * cell_area / 1e6, 2)}
    if len(v):
        row.update({
            "rad_mean_2025": round(float(v.mean()), 2),
            "rad_median_2025": round(float(np.median(v)), 2),
            "rad_p90_2025": round(float(np.percentile(v, 90)), 1),
            "rad_max_2025": round(float(v.max()), 1),
            "rad_std_2025": round(float(v.std()), 2),
            "lit_pct_2025": round(100 * float((v > LIT).mean()), 1),
            "bright_pct_2025": round(100 * float((v >= BRIGHT).mean()), 1),
            "dim_pct_2025": round(100 * float((v < DIM).mean()), 1),
            "dark_pct_2025": round(100 * float((v < DARK).mean()), 1),
            "rad_sum_2025": round(float(v.sum()), 1),
            "gini_2025": round(gini(v), 3),
        })
        k = max(1, int(round(len(v) * 0.10)))
        top = np.sort(v)[-k:]
        row["top10_share_2025"] = round(100 * float(top.sum() / v.sum()), 1) if v.sum() > 0 else None
    a = acc.get(n["name"], {})
    dd = den.get(n["name"], {})
    row["population"] = int(a.get("population") or 0)
    row["pop_density"] = float(a.get("pop_density") or 0)
    row["density_built"] = float(dd.get("density_built") or 0)
    row["key_per_1000"] = float(a.get("key_per_1000") or 0)
    row["walk15"] = float(a.get("walk15") or 0)
    row["transit_800"] = float(a.get("transit_800") or 0)
    row["care800"] = float(a.get("care800") or 0)
    row["rad_per_1000pop"] = round(row["rad_sum_2025"] / row["population"] * 1000, 3) if row["population"] else None
    o = old.get(n["name"], {})
    row["rad_mean_500m_2024"] = round(float(o.get("rad_mean_2024") or 0) / 10.0, 2)
    row["fine_vs_coarse_pct"] = (round(100 * (row["rad_mean_2025"] - row["rad_mean_500m_2024"]) / row["rad_mean_500m_2024"], 1)
                                 if row.get("rad_mean_500m_2024") else None)
    out_rows.append(row)

# rank by mean radiance
ranked = sorted(out_rows, key=lambda z: -(z.get("rad_mean_2025") or 0))
for i, row in enumerate(ranked, 1):
    row["rank_lit_2025"] = i
# rank by 2024 500 m
rank_old = sorted([r for r in out_rows if r["rad_mean_500m_2024"]], key=lambda z: -z["rad_mean_500m_2024"])
old_rank = {r["neighborhood"]: i for i, r in enumerate(rank_old, 1)}
for row in out_rows:
    row["rank_500m_2024"] = old_rank.get(row["neighborhood"])
    row["rank_move"] = (row["rank_500m_2024"] - row["rank_lit_2025"]) if row["rank_500m_2024"] else None

FIELDS = list(out_rows[0].keys())
with open("out/region18_nightlights_fine.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=FIELDS)
    w.writeheader()
    w.writerows(out_rows)
for row in ranked:
    print(f"  {row['rank_lit_2025']:2d} {row['neighborhood']}: mean {row['rad_mean_2025']} "
          f"med {row['rad_median_2025']} p90 {row['rad_p90_2025']} lit% {row['lit_pct_2025']} "
          f"bright% {row['bright_pct_2025']} gini {row['gini_2025']} top10 {row['top10_share_2025']}")

# ------------------------------------------------------------------ cells geojson
dx, dy = tr.a / 2, abs(tr.e) / 2
feats = []
for c in cells:
    cx, cy = c["lon"], c["lat"]
    ring = [(cx - dx, cy - dy), (cx + dx, cy - dy), (cx + dx, cy + dy), (cx - dx, cy + dy), (cx - dx, cy - dy)]
    feats.append({"type": "Feature",
                  "properties": {"nbhd": c["nbhd"], "rad_2025": c["rad"], "built_pct": c["built_pct"]},
                  "geometry": {"type": "Polygon", "coordinates": [ring]}})
json.dump({"type": "FeatureCollection", "features": feats},
          open("out/region18_night_cells_fine.geojson", "w"), ensure_ascii=False)

# ------------------------------------------------------------------- fine map png
vmax = float(np.percentile([c["rad"] for c in cells], 98))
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

S = 8
SY = max(1, int(round(S * dy_m / dx_m)))
img = Image.new("RGB", (cols * S, rows * SY), (5, 5, 15))
dr = ImageDraw.Draw(img)
for c in cells:
    x0, y0 = c["col"] * S, c["row"] * SY
    dr.rectangle([x0, y0, x0 + S - 1, y0 + SY - 1], fill=colour(c["rad"]))
def to_px(lon, lat):
    return ((lon - tr.c) / tr.a) * S, ((lat - tr.f) / tr.e) * SY
for n in nbs:
    g = n["geom"]
    polys = [g] if g.geom_type == "Polygon" else list(g.geoms)
    for poly in polys:
        dr.line([to_px(x, y) for x, y in poly.exterior.coords], fill=(255, 255, 255), width=2)
img.save("out/region18_night_map_fine.png")

# ------------------------------------------------------------------ correlations
def pearson(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 3 or a.std() == 0 or b.std() == 0:
        return None
    return round(float(np.corrcoef(a, b)[0, 1]), 2)

rr = [r["rad_mean_2025"] for r in out_rows if r.get("rad_mean_2025") is not None]
corr = {"pop_density": pearson(rr, [r["pop_density"] for r in out_rows if r.get("rad_mean_2025") is not None]),
        "density_built": pearson(rr, [r["density_built"] for r in out_rows if r.get("rad_mean_2025") is not None]),
        "key_per_1000": pearson(rr, [r["key_per_1000"] for r in out_rows if r.get("rad_mean_2025") is not None]),
        "walk15": pearson(rr, [r["walk15"] for r in out_rows if r.get("rad_mean_2025") is not None]),
        "transit_800": pearson(rr, [r["transit_800"] for r in out_rows if r.get("rad_mean_2025") is not None]),
        "care800": pearson(rr, [r["care800"] for r in out_rows if r.get("rad_mean_2025") is not None]),
        "rad_500m_2024": pearson(rr, [r["rad_mean_500m_2024"] for r in out_rows if r.get("rad_mean_2025") is not None])}
cell_corr_built = pearson([c["rad"] for c in cells], [c["built_pct"] for c in cells])
bright_nonbuilt = sum(1 for c in cells if c["rad"] >= BRIGHT and c["built_pct"] < 20)
bright_all = sum(1 for c in cells if c["rad"] >= BRIGHT)
nonbuilt_lit_share = round(100 * sum(1 for c in cells if c["rad"] >= BRIGHT and c["built_pct"] < 20) / bright_all, 1) if bright_all else None

# ------------------------------------------- validation against real VIIRS 500 m
v5 = rasterio.open("data/ntl/viirs500_2024.tif")
scale5 = v5.scales[0] if v5.scales and v5.scales[0] else 1.0
from rasterio.windows import from_bounds
w5 = from_bounds(*BBOX, v5.transform)
a5 = v5.read(1, window=w5).astype(float) * scale5
t5 = v5.window_transform(w5)
r5, c5 = a5.shape
cxs = np.array([FWD.transform(t5.c + (j + 0.5) * t5.a, t5.f + (i + 0.5) * t5.e)
                for i in range(r5) for j in range(c5)])
f_x = np.array([c["xm"] for c in cells]); f_y = np.array([c["ym"] for c in cells]); f_v = np.array([c["rad"] for c in cells])
pairs = []
for i in range(r5):
    for j in range(c5):
        lon = t5.c + (j + 0.5) * t5.a; lat = t5.f + (i + 0.5) * t5.e
        p = Point(lon, lat)
        if not any(pg.contains(p) for name, pg, g in nb_prep):
            continue
        xm, ym = FWD.transform(lon, lat)
        m = (np.abs(f_x - xm) <= 232.0) & (np.abs(f_y - ym) <= 191.0)
        if m.sum() < 3:
            continue
        pairs.append((float(a5[i, j]), float(f_v[m].mean()), int(m.sum())))
if len(pairs) >= 3:
    pv = np.array([p[0] for p in pairs]) / 10.0   # VIIRS 0-2000 scale -> nW/cm2/sr
    pf = np.array([p[1] for p in pairs])
    val = {"cells": len(pairs), "pearson_r": pearson(pv, pf),
           "mean_viirs_2024": round(float(pv.mean()), 2), "mean_fine_2025": round(float(pf.mean()), 2),
           "ratio_fine_to_viirs": round(float(pf.mean() / pv.mean()), 3) if pv.mean() else None}
else:
    val = {"cells": len(pairs)}

# ------------------------------------------------------------------- hotspots
allv = np.array([c["rad"] for c in cells])
hot = sorted(cells, key=lambda z: -z["rad"])[:15]
hotspots = [{"nbhd": c["nbhd"], "lon": c["lon"], "lat": c["lat"], "rad_2025": c["rad"],
             "built_pct": c["built_pct"], "near": nearest_named(c["lon"], c["lat"])} for c in hot]
dark = sorted(cells, key=lambda z: z["rad"])[:20]
dark_spots = [{"nbhd": c["nbhd"], "lon": c["lon"], "lat": c["lat"], "rad_2025": c["rad"],
               "built_pct": c["built_pct"], "near": nearest_named(c["lon"], c["lat"])} for c in dark]

# ------------------------------------------------------------- street-level
con = sqlite3.connect("out/region18.gpkg")
def gpkg_geom(blob):
    flags = blob[3]
    env = [0, 32, 48, 48, 64][(flags >> 1) & 7]
    return wkb.loads(blob[8 + env:])
street_geom = {}
street_len = {}
street_hw = {}
for geom_blob, name, hw, length_m in con.execute("select geom, name, highway, length_m from streets"):
    if not name:
        continue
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
            seg = LineString([part_utm.coords[k], part_utm.coords[k + 1]])
            street_geom.setdefault(name, []).append(seg.buffer(60.0))
    street_len[name] = street_len.get(name, 0.0) + float(length_m or 0)
    street_hw.setdefault(name, hw)

street_rows = []
for name, bufs in street_geom.items():
    idx = set()
    for b in bufs:
        minx, miny, maxx, maxy = b.bounds
        m = (f_x >= minx) & (f_x <= maxx) & (f_y >= miny) & (f_y <= maxy)
        cand = np.where(m)[0]
        if len(cand) and contains_xy(b, f_x[cand], f_y[cand]).any():
            idx.update(cand[contains_xy(b, f_x[cand], f_y[cand])].tolist())
    if not idx or street_len[name] < 300:
        continue
    v = f_v[list(idx)]
    street_rows.append({"name": name, "highway": street_hw.get(name, ""), "length_m": round(street_len[name]),
                        "cells_137m": len(idx), "rad_mean_2025": round(float(v.mean()), 1),
                        "lit_pct": round(100 * float((v > LIT).mean()), 1),
                        "bright_pct": round(100 * float((v >= BRIGHT).mean()), 1)})
street_rows.sort(key=lambda z: -z["rad_mean_2025"])
with open("out/region18_night_streets.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(street_rows[0].keys()))
    w.writeheader()
    w.writerows(street_rows)

# ------------------------------------------------------------------- summary
summary = {
    "source_fine": ("SUPR-NTL (MindEarth 2026), 2025 annual, ~137 m, GAN downscaling of "
                    "NASA Black Marble VIIRS-DNB 2025 + Sentinel-2; Source Cooperative, "
                    "CC BY 4.0, DOI 10.5281/zenodo.24776933. Model product, clipped at 200 nW/cm2/sr."),
    "source_coarse": "Annual VIIRS Nighttime Lights V2, 500 m, 2024, Zenodo 17294744 (CC BY 4.0)",
    "year_fine": YEAR,
    "pixel_m": [round(dx_m, 1), round(dy_m, 1)],
    "district_cells_137m": len(cells),
    "district_rad_mean_2025": round(float(allv.mean()), 2),
    "district_rad_median_2025": round(float(np.median(allv)), 2),
    "district_lit_pct_2025": round(100 * float((allv > LIT).mean()), 1),
    "district_bright_pct_2025": round(100 * float((allv >= BRIGHT).mean()), 1),
    "district_dark_pct_2025": round(100 * float((allv < DARK).mean()), 1),
    "district_gini_2025": round(gini(allv), 3),
    "most_lit": [{"name": r["neighborhood"], "rad_mean_2025": r["rad_mean_2025"],
                  "bright_pct": r["bright_pct_2025"]} for r in ranked[:5]],
    "least_lit": [{"name": r["neighborhood"], "rad_mean_2025": r["rad_mean_2025"],
                   "dark_pct": r["dark_pct_2025"]} for r in ranked[-5:]][::-1],
    "most_unequal": [{"name": r["neighborhood"], "gini": r["gini_2025"], "top10_share": r["top10_share_2025"]}
                     for r in sorted(out_rows, key=lambda z: -(z.get("gini_2025") or 0))[:3]],
    "most_even": [{"name": r["neighborhood"], "gini": r["gini_2025"], "top10_share": r["top10_share_2025"]}
                  for r in sorted([x for x in out_rows if x.get("gini_2025") is not None],
                                  key=lambda z: z["gini_2025"])[:3]],
    "rank_moves_vs_500m_2024": [{"name": r["neighborhood"], "rank_500m_2024": r["rank_500m_2024"],
                                 "rank_137m_2025": r["rank_lit_2025"], "move": r["rank_move"]}
                                for r in out_rows if r["rank_move"] not in (None, 0)],
    "correlations_pearson_r_rad_mean_2025": corr,
    "cell_level_r_rad_vs_ghsl_built": cell_corr_built,
    "bright_cells": bright_all,
    "bright_cells_not_built_share_pct": nonbuilt_lit_share,
    "validation_fine_vs_viirs2024_500m": val,
    "hotspots_top15": hotspots,
    "dark_cells_20": dark_spots,
    "top_streets": street_rows[:12],
    "streets_total": len(street_rows),
    "limits": ("137 m product is a neural-network downscaling of VIIRS, not a direct "
               "high-resolution sensor; bright cores are clipped at 200 nW/cm2/sr. "
               "It exists only for 2025 in open access, so no 137 m time change is "
               "possible. VIIRS VNL v2.2 2025 (real 500 m) requires an EOG account, "
               "so real 2024 is the newest real comparison. SDGSAT-1 (40 m/10 m) "
               "covers the globe but download needs an SDGSAT account. Radiance is "
               "a proxy for activity, not a service measure."),
}
json.dump(summary, open("data/night18_fine.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in summary.items() if k not in ("hotspots_top15", "dark_cells_20", "top_streets")},
                 ensure_ascii=False, indent=1))
print("hotspots:")
for h in hotspots[:8]:
    print(" ", h)
print("streets:", len(street_rows), street_rows[:5])
