"""List every layer in the aminkalan/GIS clone: fields, CRS, feature count."""
import glob
import os

import fiona
import pyogrio

ROOT = "data/aminkalan/repo"
for path in sorted(glob.glob(ROOT + "/**/*.shp", recursive=True)):
    rel = os.path.relpath(path, ROOT)
    try:
        info = pyogrio.read_info(path)
        print(f"{rel}\t{info['features']}\t{info['crs']}\t{info['geometry_type']}\t"
              f"{','.join(info['fields'])}")
    except Exception as e:  # noqa
        print(f"{rel}\tERROR\t{e}")
