"""Configuration: reads .env and defines the analysis grid.

The grid is the backbone of the project. Python (rasters) and SQL (vectors) must agree
on it exactly, so it is defined here once and passed to SQL through the Makefile.

Convention:
    - CRS is RD New (EPSG:28992), units in metres.
    - Raster arrays have row 0 at the TOP (ymax), as usual for GeoTIFFs.
    - The SQL grid counts j from the BOTTOM (ymin), which is easier to reason about there.
    - ij_from_rowcol() converts between the two.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RD_NEW = "EPSG:28992"


def load_env(path: Path = ROOT / ".env") -> None:
    """Minimal .env loader (no extra dependency). Existing env vars win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def setting(key: str, default: str | None = None) -> str:
    load_env()
    value = os.environ.get(key, default)
    if value is None:
        raise KeyError(f"Setting {key} ontbreekt. Staat hij in .env?")
    return value


@dataclass(frozen=True)
class Grid:
    xmin: float
    ymin: float
    cell: float
    nx: int
    ny: int

    @property
    def xmax(self) -> float:
        return self.xmin + self.nx * self.cell

    @property
    def ymax(self) -> float:
        return self.ymin + self.ny * self.cell

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return (self.xmin, self.ymin, self.xmax, self.ymax)

    @property
    def transform(self):
        """Affine transform for a north-up raster on this grid."""
        from rasterio.transform import from_origin

        return from_origin(self.xmin, self.ymax, self.cell, self.cell)

    def ij_from_rowcol(self, rows: np.ndarray, cols: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Raster (row from top, col) -> SQL grid (i from left, j from bottom)."""
        rows = np.asarray(rows)
        cols = np.asarray(cols)
        return cols, (self.ny - 1) - rows


def get_grid() -> Grid:
    """The analysis grid from .env.

    Either a bounding box (XMIN, YMIN, XMAX, YMAX: the whole country) or, as in the
    first version of the project, a square around CENTER_X/CENTER_Y with RADIUS_M.
    The bounding box wins when it is set.
    """
    cell = int(setting("CELL_M"))
    load_env()
    if all(os.environ.get(k) for k in ("XMIN", "YMIN", "XMAX", "YMAX")):
        xmin, ymin, xmax, ymax = (int(setting(k)) for k in ("XMIN", "YMIN", "XMAX", "YMAX"))
        if (xmax - xmin) % cell or (ymax - ymin) % cell or xmin % cell or ymin % cell:
            raise ValueError("XMIN..YMAX moeten veelvouden van CELL_M zijn")
        return Grid(xmin=xmin, ymin=ymin, cell=cell, nx=(xmax - xmin) // cell, ny=(ymax - ymin) // cell)

    cx = float(setting("CENTER_X"))
    cy = float(setting("CENTER_Y"))
    radius = int(setting("RADIUS_M"))
    if (2 * radius) % cell != 0:
        raise ValueError("2 * RADIUS_M moet deelbaar zijn door CELL_M")
    n = (2 * radius) // cell
    return Grid(xmin=cx - radius, ymin=cy - radius, cell=cell, nx=n, ny=n)


def _db_parts() -> tuple[str, str, str, str, str]:
    return (
        setting("POSTGRES_USER"),
        setting("POSTGRES_PASSWORD"),
        setting("POSTGRES_HOST", "localhost"),
        setting("POSTGRES_PORT", "5432"),
        setting("POSTGRES_DB"),
    )


def conninfo() -> str:
    """Connection string for psycopg."""
    user, pw, host, port, db = _db_parts()
    return f"postgresql://{user}:{pw}@{host}:{port}/{db}"


def sqlalchemy_url() -> str:
    """Connection string for SQLAlchemy / geopandas."""
    user, pw, host, port, db = _db_parts()
    return f"postgresql+psycopg://{user}:{pw}@{host}:{port}/{db}"
