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
         ("hours", "str:80"), ("osm_id", "str:30")]
ST_F = [("name", "str:120"), ("name_en", "str:120"), ("highway", "str:30"),
        ("length_m", "int"), ("lanes", "str:10"), ("surface", "str:20"),
        ("oneway", "str:10"), ("zone", "str:20"), ("nbhd", "str:40"),
        ("osm_id", "str:30")]
AR_F = [("name", "str:60"), ("level", "str:5"), ("area_km2", "float"),
        ("zone", "str:20"), ("osm_id", "str:30")]

poi_props = lambda r: {"name": r["name"], "name_en": r["name_en"], "group": r["group"],
                       "category": r["category"], "code": r["category_code"],
                       "zone": r["zone"], "nbhd": r["neighborhood"],
                       "phone": r["phone_norm"], "website": r["website_norm"],
                       "hours": r["opening_hours"], "osm_id": r["osm_id"]}
st_props = lambda s: {"name": s["name"], "name_en": s["name_en"], "highway": s["highway"],
                      "length_m": int(float(s["length_m"] or 0)), "lanes": s["lanes"],
                      "surface": s["surface"], "oneway": s["oneway"],
                      "zone": s["zone"], "nbhd": s["neighborhood"], "osm_id": s["osm_id"]}
ar_props = lambda a: {"name": a["properties"]["name"], "level": a["properties"]["level"],
                      "area_km2": a["properties"]["area_km2"],
                      "zone": a["properties"].get("zone", ""),
                      "osm_id": a["properties"]["osm_id"]}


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

write(gpkg, "zones", "MultiPolygon", AR_F,
      [{"properties": ar_props(a), "geometry": mapping(multi(shape(a["geometry"])))}
       for a in areas if a["properties"]["level"] == "10"])
write(gpkg, "neighborhoods", "MultiPolygon", AR_F,
      [{"properties": ar_props(a), "geometry": mapping(multi(shape(a["geometry"])))}
       for a in areas if a["properties"]["level"] == "11"])
write(gpkg, "pois", "Point", POI_F,
      [{"properties": poi_props(r), "geometry": mapping(Point(float(r["lon"]), float(r["lat"])))}
       for r in rows])
write(gpkg, "streets", "LineString", ST_F,
      [{"properties": st_props(want[oid]), "geometry": mapping(g)} for oid, g in lines.items()])
print("gpkg layers:", fiona.listlayers(gpkg))

# ----------------------------------------------------------------- shapefile
os.makedirs("out/shp", exist_ok=True)
SHORT = {"name": "NAME", "name_en": "NAME_EN", "group": "GROUP", "category": "CATEGORY",
         "code": "CODE", "zone": "ZONE", "nbhd": "NBHD", "phone": "PHONE",
         "website": "WEBSITE", "hours": "HOURS", "osm_id": "OSM_ID",
         "highway": "HIGHWAY", "length_m": "LENGTH_M", "lanes": "LANES",
         "surface": "SURFACE", "oneway": "ONEWAY", "level": "LEVEL",
         "area_km2": "AREA_KM2"}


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
                w.line([[(c[0], c[1]) for c in gj["coordinates"]]])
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
shp("streets", shapefile.POLYLINE, ST_F, [st_props(want[o]) for o in lines], list(lines.values()))
shp("neighborhoods", shapefile.POLYGON, AR_F,
    [ar_props(a) for a in areas if a["properties"]["level"] == "11"],
    [shape(a["geometry"]) for a in areas if a["properties"]["level"] == "11"])
shp("zones", shapefile.POLYGON, AR_F,
    [ar_props(a) for a in areas if a["properties"]["level"] == "10"],
    [shape(a["geometry"]) for a in areas if a["properties"]["level"] == "10"])
print("shapefiles:", sorted(os.listdir("out/shp")))
