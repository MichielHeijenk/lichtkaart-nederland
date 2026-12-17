"""Step 4: Natura 2000 areas (PDOK, OGC API Features) -> PostGIS.

Output: natura2000 (naam, geom: (Multi)Polygon, RD New)

Run: python -m ingest.natura2000
"""
from __future__ import annotations

import geopandas as gpd
import requests

from lichtkaart.config import RD_NEW, get_grid
from lichtkaart.db import get_engine
from lichtkaart.raster import grid_bounds_in

ITEMS_URL = "https://api.pdok.nl/rvo/natura2000/ogc/v1/collections/natura2000/items"
NAME_FIELDS = ["naam_n2k", "naam", "name"]


def fetch_all(bbox: tuple[float, float, float, float]) -> list[dict]:
    """Fetch all features in the bbox, following the 'next' links (paging)."""
    url = ITEMS_URL
    params = {"f": "json", "bbox": ",".join(f"{v:.5f}" for v in bbox), "limit": 1000}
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
    grid = get_grid()
    bbox = grid_bounds_in("EPSG:4326", grid)
    features = fetch_all(bbox)
    if not features:
        raise SystemExit("Geen Natura 2000-gebieden gevonden; klopt de bbox?")

    gdf = gpd.GeoDataFrame.from_features(features, crs="EPSG:4326")
    name_col = next((c for c in NAME_FIELDS if c in gdf.columns), None)
    out = gpd.GeoDataFrame(
        {"naam": gdf[name_col] if name_col else None},
        geometry=gdf.geometry.to_crs(RD_NEW).values,
        crs=RD_NEW,
    ).rename_geometry("geom")
    out.to_postgis("natura2000", get_engine(), if_exists="replace", index=False)
    print(f"{len(out)} Natura 2000-polygonen geschreven ({out['naam'].nunique()} gebieden)")


if __name__ == "__main__":
    main()
