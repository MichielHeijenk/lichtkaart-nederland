"""Horizon profile from a surface model.

Pure numpy, no GDAL needed: easy to test with synthetic terrain.

Idea: from the observer, cast a ray in each compass direction. Along the ray,
look up the surface height (DSM: ground + trees + buildings) and compute the
elevation angle to each point. The highest angle along the ray is the horizon in
that direction.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class RasterWindow:
    """A north-up raster cut-out. NaN = no data."""

    data: np.ndarray
    left: float
    top: float
    res: float

    def sample(self, x, y) -> np.ndarray:
        """Nearest-neighbour lookup for arrays of coordinates (any shape)."""
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        col = np.floor((x - self.left) / self.res).astype(int)
        row = np.floor((self.top - y) / self.res).astype(int)
        h, w = self.data.shape
        ok = (row >= 0) & (row < h) & (col >= 0) & (col < w)
        out = np.full(x.shape, np.nan)
        out[ok] = self.data[row[ok], col[ok]]
        return out


def observer_height(
    terrain: RasterWindow,
    surface: RasterWindow,
    x: float,
    y: float,
    eye: float = 1.0,
    window: float = 3.0,
) -> float:
    """Ground height at the observer (median DTM in a small square) + eye height.

    If the DTM has no data there (e.g. under a roof), fall back to a low
    percentile of the DSM, which is usually the ground between objects.
    """
    offsets = np.arange(-window, window + terrain.res, terrain.res)
    gx, gy = np.meshgrid(x + offsets, y + offsets)
    dtm = terrain.sample(gx, gy)
    ground = np.nanmedian(dtm) if np.isfinite(dtm).any() else np.nan
    if not np.isfinite(ground):
        dsm = surface.sample(gx, gy)
        if not np.isfinite(dsm).any():
            raise ValueError("Geen hoogtedata bij de waarneemplek")
        ground = np.nanpercentile(dsm, 10)
    return float(ground) + eye


def horizon_profile(
    surface: RasterWindow,
    x: float,
    y: float,
    z_obs: float,
    radius: float = 400.0,
    az_step: float = 1.0,
    min_dist: float = 2.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Horizon altitude (degrees) per azimuth (degrees, 0 = north, clockwise).

    min_dist skips the first metres, so the observer's own spot does not count
    as an obstacle. Earth curvature is ignored: at 400 m it is ~1 cm.
    """
    az = np.arange(0.0, 360.0, az_step)
    d = np.arange(min_dist, radius + surface.res / 2, surface.res)
    rad = np.deg2rad(az)[:, None]
    xs = x + np.sin(rad) * d[None, :]
    ys = y + np.cos(rad) * d[None, :]
    z = surface.sample(xs, ys)
    angles = np.degrees(np.arctan2(z - z_obs, d[None, :]))
    angles = np.where(np.isnan(angles), -90.0, angles)
    return az, angles.max(axis=1)


def horizon_metrics(az: np.ndarray, alt: np.ndarray) -> dict[str, float]:
    """Summary numbers for one horizon profile.

    sky_visible_frac: share of the sky hemisphere above the horizon. For a
    horizon at altitude h, the visible part of that slice is 1 - sin(h).
    """
    clipped = np.clip(alt, 0.0, 90.0)
    south = (az >= 135) & (az <= 225)
    return {
        "sky_visible_frac": float(np.mean(1.0 - np.sin(np.deg2rad(clipped)))),
        "horizon_mean_deg": float(clipped.mean()),
        "horizon_south_deg": float(clipped[south].mean()),
        "horizon_max_deg": float(clipped.max()),
        "south_open_frac": float(np.mean(clipped[south] < 15.0)),
    }
