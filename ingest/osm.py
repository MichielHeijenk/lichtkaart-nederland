"""Step 3: OpenStreetMap -> PostGIS: parking places and land cover, for the whole country.

Input: the Geofabrik extract of the Netherlands (~1.3 GB .osm.pbf), downloaded if missing.
Overpass (the first version) cannot deliver every field and forest of the country,
so we work from the file instead:

    1. osmium tags-filter  keep only parkings / land cover          (Docker: lichtkaart-tools)
    2. osmium export       build polygons, write GeoJSON Sequences  (one feature per line)
    3. parkings            -> table parkings (osm_id, name, access, fee, parking, geom: Point)
    4. land cover          -> rasterised at 25 m in batches, averaged per 500 m cell
                              -> tables open_values / forest_values (i, j, val = fraction 0..1)

Why rasterise? Intersecting ~170,000 cells with millions of OSM polygons in PostGIS
takes hours. Burning the polygons into a fine raster and averaging takes minutes,
and gives the same fractions to within a few percent.

Intermediate files go to data/work/ (not in git). Build the Docker image once:
    docker build -t lichtkaart-tools tools

Run: python -m ingest.osm
"""
from __future__ import annotations

import subprocess
import sys
import time
import urllib.request

import geopandas as gpd
import numpy as np
import pyogrio
import shapely
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin

from lichtkaart.config import RD_NEW, ROOT, get_grid, setting
from lichtkaart.db import execute, get_engine, write_grid_values

PBF_URL = "https://download.geofabrik.de/europe/netherlands-latest.osm.pbf"
DATA = ROOT / "data"
WORK = DATA / "work"
IMAGE = "lichtkaart-tools"

FOREST = {"landuse": ["forest"], "natural": ["wood"]}
OPEN = {"landuse": ["meadow", "grass", "heath", "farmland"], "natural": ["heath", "grassland", "sand"]}
FINE = 25  # metres: raster resolution for the land cover fractions


def osmium(*args: str) -> None:
    """Run osmium in the tools container; /data is the project's data folder."""
    cmd = ["docker", "run", "--rm", "-v", f"{DATA}:/data", IMAGE, "osmium", *args]
    print("  $ osmium " + " ".join(args))
    subprocess.run(cmd, check=True)


def ensure_pbf():
    path = ROOT / setting("OSM_PBF", "data/raw/netherlands-latest.osm.pbf")
    if not path.exists():
        print(f"Downloaden: {PBF_URL} (~1,3 GB)...")
        path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(PBF_URL, path)
    return path


def filter_and_export(pbf) -> tuple:
    """Two small GeoJSONSeq files out of the big extract."""
    WORK.mkdir(parents=True, exist_ok=True)
    src = "/data/" + pbf.relative_to(DATA).as_posix()

    print("Filteren met osmium...")
    osmium("tags-filter", src, "nwr/amenity=parking", "-o", "/data/work/parking.osm.pbf", "--overwrite")
    land_tags = [f"wr/landuse={','.join(FOREST['landuse'] + OPEN['landuse'])}",
                 f"wr/natural={','.join(FOREST['natural'] + OPEN['natural'])}"]
    osmium("tags-filter", src, *land_tags, "-o", "/data/work/landcover.osm.pbf", "--overwrite")

    print("Exporteren naar GeoJSONSeq...")
    common = ["-f", "geojsonseq", "-x", "print_record_separator=false", "-a", "type,id", "--overwrite"]
    osmium("export", "/data/work/parking.osm.pbf", *common, "-o", "/data/work/parking.geojsonseq")
    osmium("export", "/data/work/landcover.osm.pbf", *common, "--geometry-types=polygon",
           "-o", "/data/work/landcover.geojsonseq")
    return WORK / "parking.geojsonseq", WORK / "landcover.geojsonseq"


def load_parkings(path) -> None:
    raw = pyogrio.read_dataframe(path, columns=["@type", "@id", "name", "access", "fee", "parking"])
    # osmium can write a closed way twice (as line and as area): keep one, preferably the area
    raw["_area"] = raw.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
    raw = raw.sort_values("_area", ascending=False).drop_duplicates(["@type", "@id"]).sort_index()
    parkings = gpd.GeoDataFrame(
        {
            "osm_id": raw["@type"].astype(str) + "/" + raw["@id"].astype(str),
            "name": raw["name"],
            "access": raw["access"],
            "fee": raw["fee"],
            "parking": raw["parking"],
        },
        geometry=raw.geometry.to_crs(RD_NEW).representative_point().values,
        crs=RD_NEW,
    ).rename_geometry("geom")
    # Views from sql/03 and sql/05 depend on the table. CASCADE drops them too;
    # those steps rebuild them anyway.
    execute("DROP TABLE IF EXISTS parkings CASCADE")
    parkings.to_postgis("parkings", get_engine(), if_exists="replace", index=False, chunksize=50_000)
    # A primary key makes a duplicate fail loudly instead of silently doubling joins
    execute("ALTER TABLE parkings ADD PRIMARY KEY (osm_id)")
    print(f"{len(parkings)} parkeerplaatsen geschreven")


def rasterize_landcover(path, grid) -> tuple[np.ndarray, np.ndarray]:
    """Fraction open / forest per grid cell, from polygons burned into a 25 m raster."""
    k = int(grid.cell // FINE)
    shape = (grid.ny * k, grid.nx * k)  # ~12800 x 10800 for NL: 138 MB per uint8 layer
    transform = from_origin(grid.xmin, grid.ymax, FINE, FINE)
    forest = np.zeros(shape, dtype="uint8")
    open_ = np.zeros(shape, dtype="uint8")
    to_rd = Transformer.from_crs("EPSG:4326", RD_NEW, always_xy=True)

    t0, n = time.time(), 0
    with pyogrio.open_arrow(path, columns=["landuse", "natural"], batch_size=50_000, use_pyarrow=True) as (meta, reader):
        geom_col = meta.get("geometry_name") or "wkb_geometry"
        for batch in reader:
            tbl = batch.to_pydict()
            geoms = shapely.from_wkb(tbl[geom_col])
            geoms = shapely.transform(geoms, lambda xy: np.column_stack(to_rd.transform(xy[:, 0], xy[:, 1])))
            landuse = np.array(tbl["landuse"], dtype=object)
            natural = np.array(tbl["natural"], dtype=object)
            is_forest = np.isin(landuse, FOREST["landuse"]) | np.isin(natural, FOREST["natural"])
            is_open = np.isin(landuse, OPEN["landuse"]) | np.isin(natural, OPEN["natural"])
            for mask, target in ((is_forest, forest), (is_open, open_)):
                shapes = [(g, 1) for g in geoms[mask] if g is not None and not g.is_empty]
                if shapes:
                    rasterize(shapes, out=target, transform=transform)
            n += len(geoms)
            print(f"  {n:,} polygonen gerasteriseerd ({time.time() - t0:.0f}s)")

    # Forest wins where both kinds overlap (as in the first version)
    open_[forest == 1] = 0

    def block_mean(a: np.ndarray) -> np.ndarray:
        return a.reshape(grid.ny, k, grid.nx, k).sum(axis=(1, 3), dtype=np.uint32) / float(k * k)

    return block_mean(open_).astype("float32"), block_mean(forest).astype("float32")


def main() -> None:
    grid = get_grid()
    pbf = ensure_pbf()
    parking_path, landcover_path = filter_and_export(pbf)

    print("Parkeerplaatsen laden...")
    load_parkings(parking_path)

    print("Landgebruik rasteriseren...")
    open_frac, forest_frac = rasterize_landcover(landcover_path, grid)
    print(f"Gemiddeld aandeel open {np.mean(open_frac):.2f}, bos {np.mean(forest_frac):.2f} (hele rechthoek, incl. zee)")
    write_grid_values("open_values", open_frac, grid)
    write_grid_values("forest_values", forest_frac, grid)
    print("open_values en forest_values geschreven")


if __name__ == "__main__":
    sys.exit(main())
