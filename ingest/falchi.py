"""Step 1: World Atlas of Artificial Night Sky Brightness (Falchi et al. 2016) -> PostGIS.

Input : global GeoTIFF (~2.9 GB), 30 arcsec, artificial zenith brightness in mcd/m2.
Output: table falchi_values (i, j, val) on the 500 m analysis grid.

Run: python -m ingest.falchi
"""
from __future__ import annotations

import sys

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.warp import Resampling

from lichtkaart.config import ROOT, get_grid, setting
from lichtkaart.db import write_grid_values
from lichtkaart.raster import grid_bounds_in, reproject_to_grid, summarize, window_for_bounds


def main() -> None:
    grid = get_grid()
    path = ROOT / setting("FALCHI_TIF")
    if not path.exists():
        sys.exit(f"Falchi-GeoTIFF niet gevonden: {path}\nZie BOUWGIDS.md, fase 2.")

    with rasterio.open(path) as src:
        src_crs = src.crs or CRS.from_epsg(4326)
        # Read only the part we need: the global file is far too big to load whole.
        bounds = grid_bounds_in(src_crs, grid, margin_deg=0.05)
        window = window_for_bounds(src, *bounds)
        data = src.read(1, window=window).astype("float32")
        if src.nodata is not None:
            data[data == src.nodata] = np.nan
        data[data < 0] = np.nan
        src_transform = src.window_transform(window)
        print(f"Gelezen venster: {window.width} x {window.height} pixels")

    # Falchi pixels (~0.55 x 0.93 km here) are larger than our 500 m cells, so we
    # upsample: bilinear gives a smoother field than nearest/average.
    values = reproject_to_grid(data, src_transform, src_crs, grid, Resampling.bilinear)
    summarize("Falchi kunstmatige helderheid (mcd/m2)", values)

    n = write_grid_values("falchi_values", values, grid)
    print(f"{n} rijen geschreven naar falchi_values")


if __name__ == "__main__":
    main()
