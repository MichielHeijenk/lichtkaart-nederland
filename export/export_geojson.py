"""Step 6: PostGIS -> GeoJSON for the web map (map/data/).

Run: python -m export.export_geojson
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import geopandas as gpd
import pandas as pd

from lichtkaart.config import ROOT
from lichtkaart.db import get_engine

OUT = ROOT / "map" / "data"

# Round and cast to float8 in SQL: smaller files, and no Decimal objects in pandas.
QUERIES = {
    "cells": """
        SELECT
            cell_id,
            round(score::numeric, 3)::float8          AS score,
            round(sqm_mag::numeric, 2)::float8        AS sqm,
            bortle::float8                            AS bortle,
            round(bm_radiance::numeric, 2)::float8    AS bm,
            round(dist_parking_m)::int                AS dist_parking,
            round(open_frac::numeric, 2)::float8      AS open_frac,
            round(forest_frac::numeric, 2)::float8    AS forest_frac,
            round((dist_home_m / 1000.0)::numeric, 1)::float8 AS dist_home_km,
            in_natura2000,
            geom
        FROM cell_scores
    """,
    "top_spots": """
        SELECT
            rank,
            round(score::numeric, 3)::float8          AS score,
            round(sqm_mag::numeric, 2)::float8        AS sqm,
            bortle::float8                            AS bortle,
            round(open_frac::numeric, 2)::float8      AS open_frac,
            round(dist_parking_m)::int                AS dist_parking,
            round((dist_home_m / 1000.0)::numeric, 1)::float8 AS dist_home_km,
            in_natura2000,
            parking_name,
            round(parking_lat::numeric, 6)::float8    AS parking_lat,
            round(parking_lon::numeric, 6)::float8    AS parking_lon,
            geom
        FROM top_spots
        ORDER BY rank
    """,
    "natura2000": """
        SELECT naam, ST_SimplifyPreserveTopology(geom, 25) AS geom
        FROM natura2000
    """,
}

# Used instead of QUERIES["top_spots"] once the horizon analysis has run (sql/07).
# The point is then the car park: that is where you set up the telescope.
TOP_SPOTS_HORIZON = """
    SELECT
        rank,
        round(final_score::numeric, 3)::float8              AS score,
        round(base_score::numeric, 3)::float8               AS base_score,
        round(sqm_mag::numeric, 2)::float8                  AS sqm,
        bortle::float8                                      AS bortle,
        round(open_frac::numeric, 2)::float8                AS open_frac,
        round(dist_parking_m)::int                          AS dist_parking,
        round((dist_home_m / 1000.0)::numeric, 1)::float8   AS dist_home_km,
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


def export_layer(engine, name: str, query: str) -> int:
    gdf = gpd.read_postgis(query, engine, geom_col="geom").to_crs("EPSG:4326")
    # 5 decimals is ~1 m: plenty for a map, and it roughly halves the file size
    gdf = gdf.set_geometry(gdf.geometry.set_precision(1e-5))
    path = OUT / f"{name}.geojson"
    path.write_text(gdf.to_json(drop_id=True), encoding="utf-8")
    print(f"{name}: {len(gdf)} features -> {path.relative_to(ROOT)} ({path.stat().st_size / 1e6:.1f} MB)")
    return len(gdf)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    engine = get_engine()
    queries = dict(QUERIES)
    if has_relation(engine, "public.top_spots_final"):
        print("Horizonanalyse gevonden: topplekken uit top_spots_final")
        queries["top_spots"] = TOP_SPOTS_HORIZON
    counts = {name: export_layer(engine, name, q) for name, q in queries.items()}

    validation = pd.read_sql("SELECT * FROM validation", engine)
    weights = pd.read_sql("SELECT factor, weight, description FROM score_weights ORDER BY weight DESC", engine)
    meta = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "counts": counts,
        "validation": json.loads(validation.to_json(orient="records")),
        "weights": json.loads(weights.to_json(orient="records")),
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print("meta.json geschreven")


if __name__ == "__main__":
    main()
