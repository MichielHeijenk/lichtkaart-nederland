"""Tests for the grid convention and the unit conversions.

These only need numpy + pytest, so they also run in CI without GDAL/PostGIS.
"""
import numpy as np
import pytest

from lichtkaart.config import Grid, get_grid
from lichtkaart.units import bortle_from_sqm, mcd_from_sqm, sqm_from_mcd


@pytest.fixture
def grid():
    return Grid(xmin=1000, ymin=2000, cell=500, nx=4, ny=3)


def test_grid_extent(grid):
    assert grid.xmax == 3000
    assert grid.ymax == 3500
    assert grid.bounds == (1000, 2000, 3000, 3500)


def test_row_col_to_ij_flips_rows(grid):
    i, j = grid.ij_from_rowcol(np.array([0, 2]), np.array([1, 3]))
    assert list(i) == [1, 3]
    assert list(j) == [2, 0]  # top row -> highest j, bottom row -> j = 0


def test_raster_pixel_matches_sql_cell(grid):
    """A raster pixel and its SQL cell must cover exactly the same square."""
    for row in range(grid.ny):
        for col in range(grid.nx):
            # Raster: row 0 at the top
            px_left = grid.xmin + col * grid.cell
            px_top = grid.ymax - row * grid.cell
            px_bottom = px_top - grid.cell
            # SQL (01_grid.sql): ST_MakeEnvelope(xmin + i*cell, ymin + j*cell, ...)
            i, j = grid.ij_from_rowcol(np.array([row]), np.array([col]))
            assert grid.xmin + i[0] * grid.cell == px_left
            assert grid.ymin + j[0] * grid.cell == px_bottom


@pytest.fixture
def no_bbox(monkeypatch):
    """Empty bbox settings, so a local .env with XMIN.. cannot take over."""
    for key in ("XMIN", "YMIN", "XMAX", "YMAX"):
        monkeypatch.setenv(key, "")


def test_get_grid_from_bbox(monkeypatch):
    for key, value in {"XMIN": "10000", "YMIN": "305000", "XMAX": "280000", "YMAX": "625000", "CELL_M": "500"}.items():
        monkeypatch.setenv(key, value)
    g = get_grid()
    assert (g.nx, g.ny) == (540, 640)
    assert g.bounds == (10000, 305000, 280000, 625000)


def test_get_grid_bbox_must_align(monkeypatch):
    for key, value in {"XMIN": "10100", "YMIN": "305000", "XMAX": "280000", "YMAX": "625000", "CELL_M": "500"}.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        get_grid()


def test_get_grid_from_env(monkeypatch, no_bbox):
    monkeypatch.setenv("CENTER_X", "194800")
    monkeypatch.setenv("CENTER_Y", "469200")
    monkeypatch.setenv("RADIUS_M", "40000")
    monkeypatch.setenv("CELL_M", "500")
    g = get_grid()
    assert (g.nx, g.ny) == (160, 160)
    assert g.xmin == 154800 and g.ymax == 509200


def test_get_grid_rejects_uneven_cells(monkeypatch, no_bbox):
    monkeypatch.setenv("CENTER_X", "194800")
    monkeypatch.setenv("CENTER_Y", "469200")
    monkeypatch.setenv("RADIUS_M", "40000")
    monkeypatch.setenv("CELL_M", "700")
    with pytest.raises(ValueError):
        get_grid()


def test_sqm_radio_kootwijk():
    # RIVM median at Radio Kootwijk: 0.57 mcd/m2 -> about 20.7 mag/arcsec2
    assert sqm_from_mcd(0.57) == pytest.approx(20.69, abs=0.02)


def test_sqm_roundtrip():
    for m in (18.0, 20.5, 21.8):
        assert sqm_from_mcd(mcd_from_sqm(m)) == pytest.approx(m)


def test_bortle():
    assert bortle_from_sqm(21.9) == 1
    assert bortle_from_sqm(20.69) == 4.5
    assert bortle_from_sqm(19.0) == 6
    assert bortle_from_sqm(17.0) == 8
