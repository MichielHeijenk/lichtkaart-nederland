"""Step 9: PostGIS -> files for the web map (map/data/).

    lichtkaart.pmtiles   vector tiles with two layers, cells and natura2000
    top_spots.geojson    the ~1000 candidate spots, with horizon profile
    meta.json            validation, weights, counts

Why vector tiles? For the whole country there are ~145,000 cells. As GeoJSON that is
~60 MB, which the browser has to download and parse before showing anything.
PMTiles is one file with small tiles inside; the map fetches only the tiles in view
with HTTP range requests, so it works on a static host like GitHub Pages.
The tiles are made with tippecanoe in the lichtkaart-tools Docker image (tools/Dockerfile).

Run: python -m export.export_geojson
"""
from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timezone

import geopandas as gpd
import pandas as pd

from lichtkaart.config import ROOT
from lichtkaart.db import get_engine

OUT = ROOT / "map" / "data"
DATA = ROOT / "data"
WORK = DATA / "work"
IMAGE = "lichtkaart-tools"
TILES = "lichtkaart.pmtiles"

# Round and cast to float8 in SQL: smaller tiles, and no Decimal objects in pandas.
CELLS = """
    SELECT
        cell_id,
        round(score::numeric, 3)::float8          AS score,
        round(sqm_mag::numeric, 2)::float8        AS sqm,
        bortle::float8                            AS bortle,
        round(bm_radiance::numeric, 1)::float8    AS bm,
        round(dist_parking_m)::int                AS dist_parking,
        round(open_frac::numeric, 2)::float8      AS open_frac,
        round(forest_frac::numeric, 2)::float8    AS forest_frac,
        in_natura2000,
        geom
    FROM cell_scores
"""

NATURA = "SELECT naam, ST_SimplifyPreserveTopology(geom, 25) AS geom FROM natura2000"

# Before the horizon analysis has run (sql/07): ranking from sql/05 only
TOP_SPOTS_BASE = """
    SELECT
        (row_number() OVER (ORDER BY score DESC))::int AS rank,
        round(score::numeric, 3)::float8          AS score,
        round(sqm_mag::numeric, 2)::float8        AS sqm,
        bortle::float8                            AS bortle,
        round(open_frac::numeric, 2)::float8      AS open_frac,
        round(dist_parking_m)::int                AS dist_parking,
        in_natura2000,
        parking_name,
        round(parking_lat::numeric, 6)::float8    AS parking_lat,
        round(parking_lon::numeric, 6)::float8    AS parking_lon,
        COALESCE(obs_geom, geom)                  AS geom
    FROM spot_candidates
    ORDER BY score DESC
"""

# The point is the car park: that is where you set up the telescope.
TOP_SPOTS_HORIZON = """
    SELECT
        rank,
        round(final_score::numeric, 3)::float8              AS score,
        round(base_score::numeric, 3)::float8               AS base_score,
        round(sqm_mag::numeric, 2)::float8                  AS sqm,
        bortle::float8                                      AS bortle,
        round(open_frac::numeric, 2)::float8                AS open_frac,
        round(dist_parking_m)::int                          AS dist_parking,
        in_natura2000,
        parking_name,
        spot_name                                           AS name,
        round(parking_lat::numeric, 6)::float8              AS parking_lat,
        round(parking_lon::numeric, 6)::float8              AS parking_lon,
        round((sky_visible_frac * 100)::numeric)::int       AS sky_visible_pct,
        round(horizon_south_deg::numeric, 1)::float8        AS horizon_south,
        round(horizon_max_deg::numeric, 1)::float8          AS horizon_max,
        horizon_profile,
        COALESCE(obs_geom, geom)                            AS geom
    FROM top_spots_final
    ORDER BY rank
"""


def has_relation(engine, name: str) -> bool:
    from sqlalchemy import text

    with engine.connect() as conn:
        return conn.execute(text("SELECT to_regclass(:n) IS NOT NULL"), {"n": name}).scalar()


def read(engine, query: str, round_coords: bool = False) -> gpd.GeoDataFrame:
    gdf = gpd.read_postgis(query, engine, geom_col="geom").to_crs("EPSG:4326")
    if round_coords:
        # 5 decimals is ~1 m: plenty for a map, and it roughly halves the file size.
        # Not for the tile layers: tippecanoe snaps to its own tile grid, and rounding
        # can break complex polygons (Waddenzee) before it gets there.
        gdf = gdf.set_geometry(gdf.geometry.set_precision(1e-5))
    return gdf


def build_tiles(engine) -> dict:
    """cells + natura2000 -> one PMTiles file, via GeoJSONSeq and tippecanoe."""
    WORK.mkdir(parents=True, exist_ok=True)
    counts = {}
    for layer, query in (("cells", CELLS), ("natura2000", NATURA)):
        gdf = read(engine, query)
        gdf.to_file(WORK / f"{layer}.geojsonseq", driver="GeoJSONSeq")
        counts[layer] = len(gdf)
        print(f"{layer}: {len(gdf)} features")

    cmd = [
        "docker", "run", "--rm", "-v", f"{DATA}:/data", IMAGE,
        "tippecanoe", "-o", f"/data/work/{TILES}", "--force",
        "-Z5", "-z11",                     # 500 m cells are ~10 px at zoom 11; the map overzooms beyond
        "--detect-shared-borders",         # neighbouring cells stay gap-free when simplified
        "--coalesce-densest-as-needed",    # at low zoom merge neighbours instead of leaving holes
        "--extend-zooms-if-still-dropping",
        "-L", "cells:/data/work/cells.geojsonseq",
        "-L", "natura2000:/data/work/natura2000.geojsonseq",
    ]
    print("Tiles bouwen met tippecanoe...")
    subprocess.run(cmd, check=True)
    shutil.copyfile(WORK / TILES, OUT / TILES)
    print(f"{TILES}: {(OUT / TILES).stat().st_size / 1e6:.1f} MB")
    return counts


def export_spots(engine) -> int:
    if has_relation(engine, "public.top_spots_final"):
        print("Horizonanalyse gevonden: topplekken uit top_spots_final")
        gdf = read(engine, TOP_SPOTS_HORIZON, round_coords=True)
        # Every 2nd degree is plenty for a 200 px diagram and halves the file
        gdf["horizon_profile"] = gdf["horizon_profile"].map(lambda p: list(p[::2]) if p is not None else None)
    else:
        gdf = read(engine, TOP_SPOTS_BASE, round_coords=True)
    path = OUT / "top_spots.geojson"
    path.write_text(gdf.to_json(drop_id=True), encoding="utf-8")
    print(f"top_spots: {len(gdf)} features -> {path.relative_to(ROOT)} ({path.stat().st_size / 1e6:.1f} MB)")
    return len(gdf)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    engine = get_engine()
    counts = build_tiles(engine)
    counts["top_spots"] = export_spots(engine)

    # Files from the GeoJSON version of the map
    for old in ("cells.geojson", "natura2000.geojson"):
        (OUT / old).unlink(missing_ok=True)

    validation = pd.read_sql("SELECT * FROM validation", engine)
    validation_summary = pd.read_sql("SELECT * FROM validation_summary", engine)
    weights = pd.read_sql("SELECT factor, weight, description FROM score_weights ORDER BY weight DESC", engine)
    meta = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "counts": counts,
        "validation": json.loads(validation.to_json(orient="records")),
        "validation_summary": json.loads(validation_summary.to_json(orient="records"))[0],
        "weights": json.loads(weights.to_json(orient="records")),
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print("meta.json geschreven")


if __name__ == "__main__":
    main()
