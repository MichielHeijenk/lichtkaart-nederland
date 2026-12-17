"""Step 0: the land area of the Netherlands (CBS municipalities via PDOK) -> PostGIS.

The analysis grid is a rectangle around the whole country. Most of it is sea,
IJsselmeer or Germany/Belgium, where we have no use for cells. The CBS municipality
boundaries are cut at the coastline and exclude the big lakes, so their union is a
good land mask. sql/01_grid.sql keeps only the cells that touch it.

Output:
    nl_land      (geom: MultiPolygon, RD New), one row
    nl_land_sub  (geom: Polygon), the same land split in small pieces for fast
                 ST_Intersects with the spatial index

Run: python -m ingest.boundary   (before sql/01_grid.sql)
"""
from __future__ import annotations

from datetime import date

import geopandas as gpd
import requests

from lichtkaart.config import RD_NEW
from lichtkaart.db import execute, get_engine

ITEMS_URL = "https://api.pdok.nl/cbs/gebiedsindelingen/ogc/v1/collections/gemeente_gegeneraliseerd/items"


def fetch_year(year: int) -> list[dict]:
    """All municipalities of one year, following the 'next' links (paging)."""
    url, params = ITEMS_URL, {"f": "json", "jaarcode": year, "limit": 1000}
    features: list[dict] = []
    while url:
        resp = requests.get(url, params=params, headers={"Accept": "application/geo+json"}, timeout=120)
        resp.raise_for_status()
        page = resp.json()
        features.extend(page.get("features", []))
        url = next((link["href"] for link in page.get("links", []) if link.get("rel") == "next"), None)
        params = None  # the next link already contains all parameters
    return features


def main() -> None:
    # The newest year that is published (the collection holds several years)
    for year in range(date.today().year, date.today().year - 5, -1):
        features = fetch_year(year)
        if features:
            break
    else:
        raise SystemExit("Geen CBS-gemeentegrenzen gevonden bij PDOK.")
    print(f"{len(features)} gemeenten uit {year}")

    gdf = gpd.GeoDataFrame.from_features(features, crs="EPSG:4326").to_crs(RD_NEW)
    gemeenten = gpd.GeoDataFrame({"naam": gdf.get("statnaam")}, geometry=gdf.geometry.values, crs=RD_NEW)
    gemeenten = gemeenten.rename_geometry("geom")
    gemeenten.to_postgis("gemeenten", get_engine(), if_exists="replace", index=False)

    # Union and subdivide in PostGIS: one land polygon, and small pieces for the index
    execute(
        """
        DROP TABLE IF EXISTS nl_land CASCADE;
        CREATE TABLE nl_land AS
        SELECT ST_Multi(ST_Union(ST_MakeValid(geom)))::geometry(MultiPolygon, 28992) AS geom
        FROM gemeenten;

        DROP TABLE IF EXISTS nl_land_sub;
        CREATE TABLE nl_land_sub AS
        SELECT ST_Subdivide(geom, 128)::geometry(Polygon, 28992) AS geom FROM nl_land;
        CREATE INDEX nl_land_sub_geom_idx ON nl_land_sub USING gist (geom);
        ANALYZE nl_land_sub;
        """
    )
    print("nl_land en nl_land_sub geschreven")


if __name__ == "__main__":
    main()
