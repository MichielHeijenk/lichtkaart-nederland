"""Step 2: NASA Black Marble VNP46A4 (yearly night lights) -> PostGIS.

Input : one HDF5 tile (.h5) from LAADS DAAC. The Netherlands is in tile h18v03.
        Each tile covers 10 x 10 degrees on a 2400 x 2400 grid (15 arcsec).
Output: table blackmarble_values (i, j, val): radiance in nW/cm2/sr.

Black Marble is optional: without a file, an empty table is written and the score
treats the "local light" factor as neutral.

Run: python -m ingest.blackmarble [path/to/file.h5]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import h5py
import numpy as np
from rasterio.transform import from_origin
from rasterio.warp import Resampling

from lichtkaart.config import ROOT, get_grid, setting
from lichtkaart.db import write_grid_values
from lichtkaart.raster import grid_bounds_in, reproject_to_grid, summarize

# Preferred layers, best first. "Snow free" fits the Netherlands best.
LAYERS = [
    "NearNadir_Composite_Snow_Free",
    "AllAngle_Composite_Snow_Free",
]
TILE_DEG = 10.0


def find_layer(h5: h5py.File) -> h5py.Dataset:
    names: list[str] = []
    h5.visititems(lambda name, obj: names.append(name) if isinstance(obj, h5py.Dataset) else None)
    for layer in LAYERS:
        for name in names:
            if name.endswith(layer):
                print(f"Laag: {name}")
                return h5[name]
    raise KeyError(f"Geen van {LAYERS} gevonden. Beschikbaar: {names}")


def attr(ds: h5py.Dataset, key: str) -> float | None:
    if key not in ds.attrs:
        return None
    return float(np.atleast_1d(ds.attrs[key])[0])


def tile_origin(path: Path) -> tuple[float, float]:
    """Upper-left corner (lon, lat) from the tile id in the file name, e.g. h18v03."""
    m = re.search(r"h(\d{2})v(\d{2})", path.name)
    if not m:
        raise ValueError(f"Geen tile-id (hXXvYY) in bestandsnaam: {path.name}")
    h, v = int(m.group(1)), int(m.group(2))
    return h * TILE_DEG - 180.0, 90.0 - v * TILE_DEG


def main() -> None:
    grid = get_grid()
    arg = sys.argv[1] if len(sys.argv) > 1 else setting("BLACKMARBLE_H5", "")
    path = (ROOT / arg) if arg else None

    if path is None or not path.exists():
        print(f"Let op: Black Marble-bestand niet gevonden ({path}). Lege tabel geschreven.")
        write_grid_values("blackmarble_values", np.full((grid.ny, grid.nx), np.nan), grid)
        return

    with h5py.File(path, "r") as h5:
        ds = find_layer(h5)
        data = ds[()].astype("float64")
        fill = attr(ds, "_FillValue")
        scale = attr(ds, "scale_factor") or 1.0
        offset = attr(ds, "add_offset") or 0.0

    if fill is not None:
        data[data == fill] = np.nan
    data = data * scale + offset
    data[data < 0] = np.nan

    west, north = tile_origin(path)
    rows, cols = data.shape
    src_transform = from_origin(west, north, TILE_DEG / cols, TILE_DEG / rows)

    left, bottom, right, top = grid_bounds_in("EPSG:4326", grid)
    if not (west <= left and right <= west + TILE_DEG and north - TILE_DEG <= bottom and top <= north):
        print("Waarschuwing: analysegebied valt (deels) buiten deze tile.")

    # Black Marble pixels (~0.29 x 0.46 km here) are smaller than our cells: average them.
    values = reproject_to_grid(data, src_transform, "EPSG:4326", grid, Resampling.average)
    summarize("Black Marble radiantie (nW/cm2/sr)", values)

    n = write_grid_values("blackmarble_values", values, grid)
    print(f"{n} rijen geschreven naar blackmarble_values")


if __name__ == "__main__":
    main()
