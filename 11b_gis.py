"""Write GIS outputs: one GeoPackage and a set of Shapefiles."""
import csv
import json
import os

import fiona
import shapefile
from shapely.geometry import LineString, MultiPolygon, Point, mapping, shape

CSV = "out/region18_pois.csv"
CRS = "EPSG:4326"

rows = list(csv.DictReader(open(CSV, encoding="utf-8-sig")))
streets = list(csv.DictReader(open("out/region18_streets.csv", encoding="utf-8-sig")))
areas = json.load(open("data/areas_18.geojson", encoding="utf-8"))["features"]
access = list(csv.DictReader(open("out/region18_access.csv", encoding="utf-8-sig")))
ACC_BY = {a["name"]: a for a in access}
cells = json.load(open("out/region18_heat_cells.geojson", encoding="utf-8"))["features"]
corridors = json.load(open("out/region18_corridors.geojson", encoding="utf-8"))["features"]
transit = json.load(open("out/region18_transit.geojson", encoding="utf-8"))["features"]
district = json.load(open("data/boundary_18.geojson", encoding="utf-8"))
district = district.get("features", [district])[0]

# street lines from the raw extract
want = {s["osm_id"]: s for s in streets}
lines = {}
for line in open("data/raw_roads.jsonl"):
    t = json.loads(line)
    if t["__osm"] in want and "__coords" in t:
        pts = [tuple(p) for p in t["__coords"]]
        if len(pts) >= 2:
            lines[t["__osm"]] = LineString(pts)
print("streets with geometry:", len(lines), "of", len(streets))

POI_F = [("name", "str:120"), ("name_en", "str:120"), ("group", "str:60"),
         ("category", "str:60"), ("code", "str:40"), ("zone", "str:20"),
         ("nbhd", "str:40"), ("phone", "str:20"), ("website", "str:200"),
         ("hours", "str:80"), ("osm_id", "str:30"), ("is_service", "int")]

# groups that are destinations people go to; the rest are roads, buildings,
# land use and transit furniture and must not count as services
SERVICE_GROUPS = {"خرید و تجارت", "ورزش، تفریح و فرهنگ", "اداری و عمومی", "آموزش",
                  "خدمات شهری و مالی", "سلامت و درمان", "خوراک و نوشیدنی", "مذهبی",
                  "گردشگری", "اقامت", "سایر خدمات"}


def is_service(group):
    return 1 if (group or "").strip() in SERVICE_GROUPS else 0
ST_F = [("name", "str:120"), ("name_en", "str:120"), ("highway", "str:30"),
        ("length_m", "int"), ("lanes", "str:10"), ("surface", "str:20"),
        ("oneway", "str:10"), ("zone", "str:20"), ("nbhd", "str:40"),
        ("osm_id", "str:30")]
AMK = list(csv.DictReader(open("out/region18_aminkalan.csv", encoding="utf-8-sig")))
AMK_BY = {r["neighborhood"]: r for r in AMK}
AMK_COLS = [c for c in AMK[0] if c not in ("neighborhood", "zone")]


def amk_type(col):
    vals = [r[col] for r in AMK if r[col] not in ("", None)]
    try:
        [float(v) for v in vals]
        return "float"
    except ValueError:
        return "str:120"


AMK_F = [(c, amk_type(c)) for c in AMK_COLS]
print("aminkalan indicators:", len(AMK_F), "for", len(AMK), "neighbourhoods")
AR_F = [("name", "str:60"), ("level", "str:5"), ("area_km2", "float"),
        ("zone", "str:20"), ("nbhd_count", "int"), ("nbhd_list", "str:120"),
        ("osm_id", "str:30")]
# zones have child neighborhoods; neighborhoods have a parent zone and no children
ZONE_F = [("name", "str:60"), ("level", "str:5"), ("area_km2", "float"),
          ("nbhd_count", "int"), ("nbhd_list", "str:120"), ("osm_id", "str:30")]
NBHD_F = [("name", "str:60"), ("level", "str:5"), ("area_km2", "float"),
          ("zone", "str:20"), ("osm_id", "str:30")] + AMK_F
DIST_F = [("name", "str:60"), ("area_km2", "float")]

# highway values allowed by OSM; anything else is a mistyped tag
HWY_OK = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
          "residential", "living_street", "service", "services", "pedestrian",
          "footway", "path", "steps", "cycleway", "track", "construction",
          "motorway_link", "trunk_link", "primary_link", "secondary_link",
          "tertiary_link", "corridor", "bridleway"}


def norm_highway(h):
    h = (h or "").strip()
    return h if h in HWY_OK else "unknown"
CELL_F = [("id", "int"), ("heat", "float"), ("amen400", "int"), ("key_m", "int"),
          ("walk_min", "float"), ("nbhd", "str:40"), ("zone", "str:20")]
TR_F = [("name", "str:120"), ("kind", "str:40"), ("src", "str:12"),
        ("osm_id", "str:30"), ("code", "str:120")]
COR_F = [("rank", "int"), ("name", "str:120"), ("length_km", "float"),
         ("services", "int"), ("per_km", "float")]
AC_F = [("name", "str:60"), ("zone", "str:20"), ("population", "int"),
        ("pop_density", "int"), ("key_per_1000", "float"), ("cov400", "float"),
        ("cov800", "float"), ("gap", "str:20"), ("walk5", "float"), ("walk10", "float"),
        ("walk15", "float"), ("walk_score", "float"), ("foot_pct", "float"),
        ("dead_pkm2", "float"),
        ("transit", "int"), ("phone_pct", "float"), ("hours_pct", "float"),
        ("equity", "float"), ("pr_rank", "int")]


def cell_props(c):
    p = c["properties"]
    return {"id": p["id"], "heat": p["heat"], "amen400": p["amen400"],
            "key_m": p["key_m"] or 0, "walk_min": p["walk_min"] or 0,
            "nbhd": p["nbhd"], "zone": p["zone"]}


cor_props = lambda f: {"rank": f["properties"]["rank"], "name": f["properties"]["name"],
                       "length_km": f["properties"]["length_km"],
                       "services": f["properties"]["services"],
                       "per_km": f["properties"]["per_km"]}


def ac_props(a):
    p = a["properties"]
    d = ACC_BY.get(p["name"], {})
    return {"name": p["name"], "zone": p.get("zone", ""),
            "population": int(float(d.get("population") or 0)),
            "pop_density": int(float(d.get("pop_density") or 0)),
            "key_per_1000": float(d.get("key_per_1000") or 0),
            "cov400": float(d.get("cov400") or 0), "cov800": float(d.get("cov800") or 0),
            "gap": d.get("gap", ""), "walk5": float(d.get("walk5") or 0),
            "walk10": float(d.get("walk10") or 0), "walk15": float(d.get("walk15") or 0),
            "walk_score": float(d.get("walk_score") or 0),
            "foot_pct": float(d.get("foot_pct") or 0),
            "dead_pkm2": float(d.get("dead_per_km2") or 0),
            "transit": int(float(d.get("transit_count") or 0)),
            "phone_pct": float(d.get("phone_pct") or 0),
            "hours_pct": float(d.get("hours_pct") or 0),
            "equity": float(d.get("equity_score") or 0),
            "pr_rank": int(float(d.get("priority_rank") or 0))}

poi_props = lambda r: {"name": r["name"], "name_en": r["name_en"], "group": r["group"],
                       "category": r["category"], "code": r["category_code"],
                       "zone": r["zone"], "nbhd": r["neighborhood"],
                       "phone": r["phone_norm"], "website": r["website_norm"],
                       "hours": r["opening_hours"], "osm_id": r["osm_id"],
                       "is_service": is_service(r["group"])}
st_props = lambda s: {"name": s["name"], "name_en": s["name_en"], "highway": norm_highway(s["highway"]),
                      "length_m": int(float(s["length_m"] or 0)), "lanes": s["lanes"],
                      "surface": s["surface"], "oneway": s["oneway"],
                      "zone": s["zone"], "nbhd": s["neighborhood"], "osm_id": s["osm_id"]}
def ar_base(a):
    p = a["properties"]
    return {"name": p["name"], "level": p["level"], "area_km2": p["area_km2"],
            "zone": p.get("zone", ""), "osm_id": p["osm_id"]}


def zone_props(a):
    p = a["properties"]
    return {"name": p["name"], "level": p["level"], "area_km2": p["area_km2"],
            "nbhd_count": p.get("nbhd_count", 0),
            "nbhd_list": p.get("nbhd_list", ""), "osm_id": p["osm_id"]}


def nbhd_props(a):
    p = a["properties"]
    d = {"name": p["name"], "level": p["level"], "area_km2": p["area_km2"],
         "zone": p.get("zone", ""), "osm_id": p["osm_id"]}
    src = AMK_BY.get(p["name"], {})
    for c, t in AMK_F:
        v = src.get(c, "")
        d[c] = float(v or 0) if t == "float" else (v or "")
    return d


def schema(props, geom):
    return {"geometry": geom, "properties": dict(props)}


def multi(g):
    return g if g.geom_type == "MultiPolygon" else MultiPolygon([g])


def write(gpkg, layer, geom, props, feats):
    with fiona.open(gpkg, "w", driver="GPKG", layer=layer, crs=CRS,
                    schema=schema(props, geom)) as dst:
        for f in feats:
            if f["geometry"] is None:
                continue
            dst.write({"geometry": f["geometry"], "properties": f["properties"]})


gpkg = "out/region18.gpkg"
if os.path.exists(gpkg):
    os.remove(gpkg)

write(gpkg, "district", "Polygon",
      [("name", "str:60"), ("area_km2", "float")],
      [{"properties": {"name": "منطقه ۱۸ تهران", "area_km2": 38.158},
        "geometry": district["geometry"]}])

write(gpkg, "zones", "MultiPolygon", ZONE_F,
      [{"properties": zone_props(a), "geometry": mapping(multi(shape(a["geometry"])))}
       for a in areas if a["properties"]["level"] == "10"])
write(gpkg, "neighborhoods", "MultiPolygon", NBHD_F,
      [{"properties": nbhd_props(a), "geometry": mapping(multi(shape(a["geometry"])))}
       for a in areas if a["properties"]["level"] == "11"])
write(gpkg, "pois", "Point", POI_F,
      [{"properties": poi_props(r), "geometry": mapping(Point(float(r["lon"]), float(r["lat"])))}
       for r in rows])
write(gpkg, "streets", "LineString", ST_F,
      [{"properties": st_props(want[oid]), "geometry": mapping(g)} for oid, g in lines.items()])
write(gpkg, "neighborhood_access", "MultiPolygon", AC_F,
      [{"properties": ac_props(a), "geometry": mapping(multi(shape(a["geometry"])))}
       for a in areas if a["properties"]["level"] == "11"])
write(gpkg, "access_cells", "Polygon", CELL_F,
      [{"properties": cell_props(c), "geometry": c["geometry"]} for c in cells])
def as_multi_line(gj):
    if gj["type"] == "MultiLineString":
        return gj
    return {"type": "MultiLineString", "coordinates": [gj["coordinates"]]}


AMK_GEO = json.load(open("out/region18_aminkalan.geojson", encoding="utf-8"))["features"]
AMK_G_F = [("layer", "str:60"), ("alias", "str:20"), ("name", "str:120"),
           ("kind", "str:60"), ("nbhd", "str:40")]
AMK_AREA_TYPES = {"Polygon", "MultiPolygon"}
AMK_AREAS = [f for f in AMK_GEO if f["geometry"]["type"] in AMK_AREA_TYPES]
AMK_LINE_TYPES = {"LineString", "MultiLineString"}
AMK_LINES = [f for f in AMK_GEO if f["geometry"]["type"] in AMK_LINE_TYPES]
write(gpkg, "aminkalan_areas", "MultiPolygon", AMK_G_F,
      [{"properties": {k: f["properties"].get(k, "") for k, _t in AMK_G_F},
        "geometry": mapping(multi(shape(f["geometry"])))} for f in AMK_AREAS])
write(gpkg, "service_corridors", "MultiLineString", COR_F,
      [{"properties": cor_props(f), "geometry": as_multi_line(f["geometry"])}
       for f in corridors])
write(gpkg, "transit_stops", "Point", TR_F,
      [{"properties": {"name": f["properties"]["name"],
                        "kind": f["properties"]["kind"],
                        "src": f["properties"].get("src", "OSM"),
                        "osm_id": f["properties"]["osm_id"],
                        "code": f["properties"].get("code", "")},
        "geometry": f["geometry"]} for f in transit])
write(gpkg, "aminkalan_lines", "MultiLineString", AMK_G_F,
      [{"properties": {k: f["properties"].get(k, "") for k, _t in AMK_G_F},
        "geometry": as_multi_line(f["geometry"])} for f in AMK_LINES])
print("gpkg layers:", fiona.listlayers(gpkg))

# ----------------------------------------------------------------- shapefile
os.makedirs("out/shp", exist_ok=True)
SHORT = {"name": "NAME", "name_en": "NAME_EN", "group": "GROUP", "category": "CATEGORY",
         "code": "CODE", "zone": "ZONE", "nbhd": "NBHD", "phone": "PHONE",
         "website": "WEBSITE", "hours": "HOURS", "osm_id": "OSM_ID",
         "highway": "HIGHWAY", "length_m": "LENGTH_M", "lanes": "LANES",
         "surface": "SURFACE", "oneway": "ONEWAY", "level": "LEVEL",
         "area_km2": "AREA_KM2", "kind": "KIND"}


def shp(name, geom, fields, records, geoms, epsg=4326):
    base = f"out/shp/{name}"
    with shapefile.Writer(base, shapeType=geom, encoding="utf-8") as w:
        for f, _t in fields:
            w.field(SHORT.get(f, f.upper())[:10], "C", size=200) if _t.startswith("str") else \
                (w.field(SHORT.get(f, f.upper())[:10], "N", size=18, decimal=6) if _t == "float"
                 else w.field(SHORT.get(f, f.upper())[:10], "N", size=12))
        for rec, g in zip(records, geoms):
            if g is None:
                continue
            gj = mapping(g)
            if geom == shapefile.POINT:
                w.point(g.x, g.y)
            elif geom == shapefile.POLYLINE:
                if gj["type"] == "LineString":
                    w.line([[(c[0], c[1]) for c in gj["coordinates"]]])
                else:
                    w.line([[[(c[0], c[1]) for c in part] for part in gj["coordinates"]]][0])
            elif geom == shapefile.POLYGON:
                ring = lambda r: [(c[0], c[1]) for c in r]
                if gj["type"] == "Polygon":
                    w.poly([ring(gj["coordinates"][0])])
                else:
                    w.poly([ring(p[0]) for p in gj["coordinates"]])
            vals = []
            for f, t in fields:
                v = rec.get(f, "")
                vals.append(v if not t.startswith(("int", "float")) else (v or 0))
            w.record(*vals)
    with open(base + ".prj", "w") as f:
        f.write('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",'
                'SPHEROID["WGS_1984",6378137,298.257223563]],'
                'PRIMEM["Greenwich",0],UNIT["Degree",0.0174532925199433]]')
    with open(base + ".cpg", "w") as f:
        f.write("UTF-8")


shp("pois", shapefile.POINT, POI_F, [poi_props(r) for r in rows],
    [Point(float(r["lon"]), float(r["lat"])) for r in rows])
SVC = [r for r in rows if is_service(r["group"])]
print("services:", len(SVC), "of", len(rows))
shp("services", shapefile.POINT, POI_F, [poi_props(r) for r in SVC],
    [Point(float(r["lon"]), float(r["lat"])) for r in SVC])
shp("streets", shapefile.POLYLINE, ST_F, [st_props(want[o]) for o in lines], list(lines.values()))
shp("district", shapefile.POLYGON, DIST_F,
    [{"name": "منطقه ۱۸ تهران", "area_km2": 38.158}],
    [shape(district["geometry"])])
shp("neighborhoods", shapefile.POLYGON, NBHD_F,
    [nbhd_props(a) for a in areas if a["properties"]["level"] == "11"],
    [shape(a["geometry"]) for a in areas if a["properties"]["level"] == "11"])
shp("zones", shapefile.POLYGON, ZONE_F,
    [zone_props(a) for a in areas if a["properties"]["level"] == "10"],
    [shape(a["geometry"]) for a in areas if a["properties"]["level"] == "10"])
shp("access_cells", shapefile.POLYGON, CELL_F,
    [cell_props(c) for c in cells], [shape(c["geometry"]) for c in cells])
shp("corridors", shapefile.POLYLINE, COR_F,
    [cor_props(f) for f in corridors], [shape(f["geometry"]) for f in corridors])
shp("transit_stops", shapefile.POINT, TR_F,
    [{"name": f["properties"]["name"], "kind": f["properties"]["kind"],
      "src": f["properties"].get("src", "OSM"),
      "osm_id": f["properties"]["osm_id"],
      "code": f["properties"].get("code", "")} for f in transit],
    [Point(*f["geometry"]["coordinates"]) for f in transit])
shp("aminkalan_areas", shapefile.POLYGON, AMK_G_F,
    [{k: f["properties"].get(k, "") for k, _t in AMK_G_F} for f in AMK_AREAS],
    [shape(f["geometry"]) for f in AMK_AREAS])
shp("aminkalan_lines", shapefile.POLYLINE, AMK_G_F,
    [{k: f["properties"].get(k, "") for k, _t in AMK_G_F} for f in AMK_LINES],
    [shape(f["geometry"]) for f in AMK_LINES])
shp("neighborhood_access", shapefile.POLYGON, AC_F,
    [ac_props(a) for a in areas if a["properties"]["level"] == "11"],
    [shape(a["geometry"]) for a in areas if a["properties"]["level"] == "11"])
print("shapefiles:", sorted(os.listdir("out/shp")))
