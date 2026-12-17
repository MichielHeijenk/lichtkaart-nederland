"""Raster helpers: cut a window out of a large raster and resample it onto the grid."""
from __future__ import annotations

import math

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window, from_bounds

from .config import RD_NEW, Grid


def grid_bounds_in(crs, grid: Grid, margin_deg: float = 0.0) -> tuple[float, float, float, float]:
    """Grid bounds transformed to another CRS (densified, so edges are not cut off)."""
    left, bottom, right, top = transform_bounds(RD_NEW, crs, *grid.bounds, densify_pts=21)
    return left - margin_deg, bottom - margin_deg, right + margin_deg, top + margin_deg


def window_for_bounds(src: rasterio.io.DatasetReader, left, bottom, right, top) -> Window:
    """Integer pixel window covering the bounds, clipped to the raster."""
    w = from_bounds(left, bottom, right, top, transform=src.transform)
    col0 = max(0, math.floor(w.col_off))
    row0 = max(0, math.floor(w.row_off))
    col1 = min(src.width, math.ceil(w.col_off + w.width))
    row1 = min(src.height, math.ceil(w.row_off + w.height))
    if col1 <= col0 or row1 <= row0:
        raise ValueError("Het analysegebied valt buiten dit raster")
    return Window(col0, row0, col1 - col0, row1 - row0)


def reproject_to_grid(
    data: np.ndarray,
    src_transform,
    src_crs,
    grid: Grid,
    resampling: Resampling = Resampling.average,
) -> np.ndarray:
    """Resample a float array (NaN = nodata) onto the analysis grid in RD New."""
    dst = np.full((grid.ny, grid.nx), np.nan, dtype="float32")
    reproject(
        source=data.astype("float32"),
        destination=dst,
        src_transform=src_transform,
        src_crs=src_crs,
        src_nodata=np.nan,
        dst_transform=grid.transform,
        dst_crs=RD_NEW,
        dst_nodata=np.nan,
        resampling=resampling,
    )
    return dst


def summarize(name: str, arr: np.ndarray) -> None:
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        print(f"{name}: geen geldige waarden!")
        return
    print(
        f"{name}: {finite.size} cellen | min {finite.min():.3f} | "
        f"mediaan {np.median(finite):.3f} | max {finite.max():.3f}"
    )
