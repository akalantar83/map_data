"""Neighbourhood indicators from the aminkalan/GIS repository, District 18.

Source
  github.com/aminkalan/GIS, cloned into data/aminkalan/repo (not committed).
  Every Shapefile of the repository is read, clipped to the District 18 boundary
  and assigned to the 15 neighbourhoods of the district.

Outputs
  out/region18_aminkalan.csv         one row per neighbourhood, short columns
  out/region18_aminkalan_layers.csv  long table: every layer x neighbourhood
  out/region18_aminkalan.geojson     clipped features with source and place
  out/shp/aminkalan.shp              same features as Shapefile
  out/region18.gpkg                  layer "aminkalan" added by 11b_gis.py

Method
  - Polygons give count, area (ha) and the neighbourhood with the largest share.
  - Lines give count and clipped length (km).
  - Layers without a .prj are WGS84 degrees, except Population and Zoning,
    which are EPSG:32639 like the district boundary.
  - Layers of districts 1, 2, 4 and 12 are skipped: they cover other areas.
"""
import csv
import glob
import json
import os
from collections import defaultdict

import pyogrio
from pyproj import Transformer
from shapely.geometry import Point, mapping, shape
from shapely.ops import transform as sh_transform

ROOT = "data/aminkalan/repo"
UTM = "EPSG:32639"
FWD = Transformer.from_crs("EPSG:4326", UTM, always_xy=True)
BACK = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)

DGEOM = None
_d = json.load(open("data/boundary_18.geojson", encoding="utf-8"))
DGEOM = shape((_d["features"][0] if "features" in _d else _d)["geometry"])
DB = DGEOM.bounds
D_UTM = sh_transform(FWD.transform, DGEOM)

areas = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]
NBS = []
for f in areas:
    p = f["properties"]
    if p["level"] == "11":
        g = shape(f["geometry"])
        NBS.append({"name": p["name"], "zone": p.get("zone", ""),
                    "utm": sh_transform(FWD.transform, g)})
NBS.sort(key=lambda n: (n["zone"], n["name"]))
print("neighbourhoods:", len(NBS))

SKIP_DIRS = ("منطقه 1/", "منطقه 2/", "منطقه 4/", "منطقه 12/")

# layer alias -> wide column, SURFFIX decides count / area / length
WIDE = {
    "Tehran_park/Tehran_park.shp": ("park", "poly"),
    "elmi/education-center-shape.shp": ("edu", "poly"),
    "elmi/education-area-shape.shp": ("edua", "poly"),
    "elmi/library-shape.shp": ("lib", "poly"),
    "elmi/administrativ-area-shape.shp": ("adm", "poly"),
    "medical/medical-center-shape.shp": ("med", "poly"),
    "medical/medical-area-shape.shp": ("meda", "poly"),
    "sport/sport-area-shape.shp": ("spt", "poly"),
    "sport/stadium-shape.shp": ("stad", "poly"),
    "economic/commercial-area-shape.shp": ("shop", "poly"),
    "economic/factory-shape.shp": ("fact", "poly"),
    "economic/indust-complex-shape.shp": ("ind", "poly"),
    "history shrin/cemetery-shape.shp": ("cem", "poly"),
    "history shrin/place-of-worship-shape.shp": ("wor", "poly"),
    "history shrin/shrine-shape.shp": ("shr", "poly"),
    "history shrin/ruins-shape.shp": ("rui", "poly"),
    "history shrin/historical-site-shape.shp": ("his", "poly"),
    "hotel camp muzeh/hotel-shape.shp": ("htl", "poly"),
    "hotel camp muzeh/museum-shape.shp": ("mus", "poly"),
    "hotel camp muzeh/pool-shape.shp": ("pls", "poly"),
    "hotel camp muzeh/parking-shape.shp": ("pkg", "poly"),
    "police militari/police-station-shape.shp": ("pol", "poly"),
    "police militari/military-area-shape.shp": ("mil", "poly"),
    "hesar/power-line-line.shp": ("pow", "line"),
    "river gant/river-line.shp": ("riv", "line"),
    "river gant/stream-and-ditch-line.shp": ("strm", "line"),
    "river gant/qanat-line.shp": ("qnt", "line"),
    "canal/canal-line.shp": ("can", "line"),
    "canal/drainage-line.shp": ("drn", "line"),
    "water/lake-shape.shp": ("lak", "poly"),
    "water/flood-way-shape.shp": ("fld", "poly"),
    "vegetation/orchard-shape.shp": ("orc", "poly"),
    "vegetation/grass-shape.shp": ("grs", "poly"),
    "vegetation/woods-shape.shp": ("wds", "poly"),
    "vegetation/forest-shape.shp": ("for", "poly"),
    "vegetation/cultivation-shape.shp": ("cul", "poly"),
    "oil snad rec/mine-shape.shp": ("min", "poly"),
    "oil snad rec/refinery-shape.shp": ("ref", "poly"),
    "oil snad rec/sand-shur-shape.shp": ("snd", "poly"),
    "air-metro/rail-metro-station-shape.shp": ("met", "poly"),
    "air-metro/bus-terminal-shape.shp": ("trm", "poly"),
    "air-metro/airport-shape.shp": ("air", "poly"),
    "road 1/freeway-line.shp": ("fwy", "line"),
    "road 1/highway-line.shp": ("hwy", "line"),
    "road/roads-line.shp": ("rod", "line"),
    "road 1/track-road-line.shp": ("trk", "line"),
    "road 1/path-line.shp": ("pth", "line"),
    "road 1/single-railway-line.shp": ("rail", "line"),
    "GIS - معابر تهران/major_roads.shp": ("mjr", "line"),
    "Zoning/teh_zonning.shp": ("zon", "poly"),
    "Population/population.shp": ("cen", "poly"),
    "squar stree brigh/street-line.shp": ("st", "line"),
    "squar stree brigh/square-line.shp": ("sq", "line"),
    "squar stree brigh/bridge-line-line.shp": ("brg", "line"),
    "hesar/fence-line.shp": ("fce", "line"),
}

ALIASES = {p: a for p, (a, _k) in WIDE.items()}

names = []  # records for the geojson
long_rows = []   # neighbourhood x layer detail
zeros = []
totals = {}

paths = [p for p in sorted(glob.glob(ROOT + "/**/*.shp", recursive=True))
         if not any(os.path.relpath(p, ROOT + "/").startswith(s) for s in SKIP_DIRS)]
print("layers to read:", len(paths))

for path in paths:
    rel = os.path.relpath(path, ROOT)
    alias = ALIASES.get(rel)
    if not alias:
        alias = os.path.splitext(os.path.basename(path))[0][:10]
    kind_geom = None
    try:
        info = pyogrio.read_info(path)
        crs0 = str(info.get("crs") or "")
        b0 = info["total_bounds"]
        # no .prj: degrees when the coordinates are small, else UTM 39N
        projected = ("32639" in crs0 or "UTM 39" in crs0 or
                     max(abs(b0[0]), abs(b0[1]), abs(b0[2]), abs(b0[3])) > 180)
        bx = D_UTM.bounds if projected else DB
        kw = {"encoding": "cp1256"} if rel.startswith("Zoning/") else {}
        df = pyogrio.read_dataframe(path, bbox=bx, on_invalid="warn", **kw)
        if df.empty:
            zeros.append(rel)
            continue
        if projected:
            geoms = [g for g in df.geometry]
        else:
            geoms = [sh_transform(FWD.transform, g) for g in df.geometry if g is not None]
        props = df.drop(columns="geometry").to_dict("records")
    except Exception as e:  # noqa
        print("READ ERROR", rel, e)
        continue
    recs = []
    for i, g in enumerate(geoms):
        if g is None or g.is_empty:
            continue
        g = g.buffer(0) if not g.is_valid else g
        c = g.intersection(D_UTM)
        if c.is_empty:
            continue
        p = props[i] if i < len(props) else {}
        recs.append({"geom": c, "prop": p})
    if not recs:
        zeros.append(rel)
        continue
    gtype = recs[0]["geom"].geom_type
    metric = ("point" if gtype in ("Point", "MultiPoint") else
              "line" if "Line" in gtype else "poly")
    per = defaultdict(lambda: {"n": 0, "area": 0.0, "len": 0.0, "main": 0.0,
                               "pop": 0.0, "codes": defaultdict(float)})
    # Population layer: population per census zone. Zoning layer: land-use code.
    pop_key = ("POPULATION" if rel.startswith("Population") else None)
    zone_key = ("CODEIV_LAB" if rel.startswith("Zoning") else None)
    if rel.startswith("Zoning"):
        print("zoning fields:", [c for c in df.columns if c != "geometry"])
    for r in recs:
        g = r["geom"]
        share = {}
        for n in NBS:
            if metric == "point":
                hit = n["utm"].contains(g)
                if hit:
                    share[n["name"]] = 1
            else:
                inter = n["utm"].intersection(g)
                if inter.is_empty:
                    continue
                share[n["name"]] = (inter.area if metric == "poly" else inter.length)
        for name, v in share.items():
            per[name]["n"] += 1
            if metric == "poly":
                per[name]["area"] += v
            elif metric == "line":
                per[name]["len"] += v
            if zone_key:
                per[name]["codes"][str(r["prop"].get(zone_key) or "")] += share[name]
        # census zones cross the district edge: keep the part inside only
        if pop_key and share:
            inside = sum(share.values())
            frac = min(1.0, inside / g.area) if g.area else 0.0
            vpop = float(r["prop"].get(pop_key) or 0) * frac
            for name in share:
                per[name]["pop"] += vpop * share[name] / inside
        if share:
            best = max(share, key=share.get)
            r["nbhd"] = best
        else:
            r["nbhd"] = ""
        total = sum(share.values())
        totals[rel] = totals.get(rel, 0) + total
        nm = str(r["prop"].get("NAME") or r["prop"].get("Name") or
                 r["prop"].get("name") or "").strip()
        kd = str(r["prop"].get("KIND") or r["prop"].get("TYPE") or
                 r["prop"].get("NEW_LU") or r["prop"].get("LANDUSE") or "").strip()
        names.append({"layer": rel, "alias": alias, "name": nm, "kind": kd,
                      "nbhd": r["nbhd"], "geom": r["geom"], "prop": r["prop"],
                      "metric": metric})
    for n in NBS:
        d = per[n["name"]]
        long_rows.append({
            "neighborhood": n["name"], "zone": n["zone"], "layer": rel,
            "layer_alias": alias, "geometry": metric, "features": d["n"],
            "area_ha": round(d["area"] / 10000, 4) if metric == "poly" else "",
            "length_km": round(d["len"] / 1000, 4) if metric == "line" else "",
            "pop": round(d["pop"], 0) if pop_key else "",
            "zone_code": (max(d["codes"], key=d["codes"].get) if d["codes"] else ""),
        })
    print("%-52s %-6s %4d features" % (rel, metric, len(recs)))

# ------------------------------------------------------------------ wide csv
wide = {}
for n in NBS:
    wide[n["name"]] = {"neighborhood": n["name"], "zone": n["zone"]}
# layer alias -> metric, taken from the WIDE table
ALIAS_KEY = {}
for rel, (al, metric) in WIDE.items():
    ALIAS_KEY[al] = metric
for r in long_rows:
    al = r["layer_alias"]
    if al not in ALIAS_KEY:
        continue
    metric = ALIAS_KEY[al]
    row = wide[r["neighborhood"]]
    row[al + "_n"] = row.get(al + "_n", 0) + int(r["features"])
    if metric == "poly":
        row[al + "_ha"] = round(row.get(al + "_ha", 0.0) + float(r["area_ha"] or 0), 3)
    elif metric == "line":
        row[al + "_km"] = round(row.get(al + "_km", 0.0) + float(r["length_km"] or 0), 3)

COLS = ["neighborhood", "zone", "cen_pop", "zon_cod"]
for al, metric in ALIAS_KEY.items():
    if metric == "poly":
        COLS += [al + "_n", al + "_ha"]
    elif metric == "line":
        COLS += [al + "_n", al + "_km"]
    else:
        COLS += [al + "_n"]
for r in long_rows:
    row = wide[r["neighborhood"]]
    if r["layer"].startswith("Population"):
        row["cen_pop"] = int(float(r["pop"] or 0))
    if r["layer"].startswith("Zoning"):
        row["zon_cod"] = r["zone_code"]
rows = [wide[n["name"]] for n in NBS]
for r in rows:
    for c in COLS:
        if c not in r:
            r[c] = 0 if c.endswith("_n") else 0.0
with open("out/region18_aminkalan.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, COLS)
    w.writeheader()
    w.writerows([{c: r[c] for c in COLS} for r in rows])

with open("out/region18_aminkalan_layers.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, ["neighborhood", "zone", "layer", "layer_alias", "geometry",
                           "features", "area_ha", "length_km", "pop", "zone_code"])
    w.writeheader()
    w.writerows(long_rows)

# ------------------------------------------------------------------ geojson
feats = []
for r in names:
    g = r["geom"]
    feats.append({"type": "Feature",
                  "properties": {"layer": r["layer"], "alias": r["alias"],
                                 "name": r["name"], "kind": r["kind"],
                                 "nbhd": r["nbhd"]},
                  "geometry": mapping(sh_transform(BACK.transform, g))})
json.dump({"type": "FeatureCollection", "features": feats},
          open("out/region18_aminkalan.geojson", "w", encoding="utf-8"),
          ensure_ascii=False)
print("\nclipped features:", len(feats), "| layers:", len({r['layer'] for r in names}))
print("layers with nothing inside the district:", len(zeros))
for z in zeros:
    print("  -", z)
print("\n%-18s %5s %5s %5s %5s %5s %5s %5s" %
      ("neighborhood", "park", "edu", "med", "spt", "fact", "lib", "qnt"))
for r in rows:
    print("%-18s %5d %5d %5d %5d %5d %5d %5d" %
          (r["neighborhood"], r.get("park_n", 0), r.get("edu_n", 0), r.get("med_n", 0),
           r.get("spt_n", 0), r.get("fact_n", 0), r.get("lib_n", 0), r.get("qnt_n", 0)))
