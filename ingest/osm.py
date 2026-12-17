"""Step 3: OpenStreetMap -> PostGIS: parking places and land cover.

Output:
    parkings  (osm_id, name, access, fee, parking, geom: Point, RD New)
    landcover (osm_id, class: 'open' | 'forest', geom: (Multi)Polygon, RD New)

Uses osmnx (Overpass API). The first run takes a few minutes; after that osmnx
caches the responses in ./cache.

Run: python -m ingest.osm
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
from shapely.geometry import box

from lichtkaart.config import RD_NEW, get_grid
from lichtkaart.db import execute, get_engine

PARKING_TAGS = {"amenity": "parking"}
LANDCOVER_TAGS = {
    "natural": ["heath", "grassland", "sand", "wood"],
    "landuse": ["meadow", "grass", "heath", "farmland", "forest"],
}
OPEN_NATURAL = {"heath", "grassland", "sand"}
OPEN_LANDUSE = {"meadow", "grass", "heath", "farmland"}


def fetch(polygon, tags: dict) -> gpd.GeoDataFrame:
    try:
        gdf = ox.features_from_polygon(polygon, tags=tags)
    except Exception as exc:  # osmnx raises InsufficientResponseError when nothing is found
        if type(exc).__name__ == "InsufficientResponseError":
            return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
        raise
    return gdf.reset_index()


def osm_ids(gdf: pd.DataFrame) -> pd.Series:
    """Stable id like 'way/123', across osmnx 1.x and 2.x column names."""
    if {"element", "id"} <= set(gdf.columns):
        return gdf["element"].astype(str) + "/" + gdf["id"].astype(str)
    if {"element_type", "osmid"} <= set(gdf.columns):
        return gdf["element_type"].astype(str) + "/" + gdf["osmid"].astype(str)
    return pd.Series(range(len(gdf)), index=gdf.index).astype(str)


def column(gdf: pd.DataFrame, name: str) -> pd.Series:
    return gdf[name] if name in gdf.columns else pd.Series([None] * len(gdf), index=gdf.index)


def main() -> None:
    ox.settings.use_cache = True
    ox.settings.requests_timeout = 300

    grid = get_grid()
    area = gpd.GeoSeries([box(*grid.bounds)], crs=RD_NEW).to_crs("EPSG:4326").iloc[0]
    engine = get_engine()

    # The view depends on the table; drop it so to_postgis(replace) can drop the table.
    execute("DROP VIEW IF EXISTS parkings_public CASCADE")

    print("Parkeerplaatsen ophalen...")
    raw = fetch(area, PARKING_TAGS)
    parkings = gpd.GeoDataFrame(
        {
            "osm_id": osm_ids(raw),
            "name": column(raw, "name"),
            "access": column(raw, "access"),
            "fee": column(raw, "fee"),
            "parking": column(raw, "parking"),
        },
        geometry=raw.geometry.to_crs(RD_NEW).representative_point().values,
        crs=RD_NEW,
    ).rename_geometry("geom")
    parkings.to_postgis("parkings", engine, if_exists="replace", index=False)
    print(f"{len(parkings)} parkeerplaatsen geschreven")

    print("Landgebruik ophalen (dit duurt even)...")
    raw = fetch(area, LANDCOVER_TAGS)
    raw = raw[raw.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
    natural = column(raw, "natural")
    landuse = column(raw, "landuse")
    is_forest = (natural == "wood") | (landuse == "forest")
    is_open = natural.isin(OPEN_NATURAL) | landuse.isin(OPEN_LANDUSE)

    landcover = gpd.GeoDataFrame(
        {
            "osm_id": osm_ids(raw),
            # Forest wins when a polygon somehow carries both kinds of tags
            "class": np.select([is_forest, is_open], ["forest", "open"], default=None),
        },
        geometry=raw.geometry.to_crs(RD_NEW).values,
        crs=RD_NEW,
    ).rename_geometry("geom")
    landcover = landcover[landcover["class"].notna()]
    landcover.to_postgis("landcover", engine, if_exists="replace", index=False)
    print(f"{len(landcover)} landgebruik-polygonen geschreven")
    print(landcover["class"].value_counts().to_string())


if __name__ == "__main__":
    main()
