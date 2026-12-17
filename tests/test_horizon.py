"""Tests for the horizon calculation on synthetic terrain."""
import math

import numpy as np
import pytest

from lichtkaart.horizon import RasterWindow, horizon_metrics, horizon_profile, observer_height

RES = 0.5
HALF = 200.0  # 400 x 400 m window around (0, 0)


def flat(height: float = 10.0) -> RasterWindow:
    n = int(2 * HALF / RES)
    return RasterWindow(np.full((n, n), height), left=-HALF, top=HALF, res=RES)


def test_sample_orientation():
    """Row 0 is the north edge: a point at the top-left must hit data[0, 0]."""
    data = np.zeros((4, 4))
    data[0, 0] = 1.0
    win = RasterWindow(data, left=0.0, top=2.0, res=RES)
    assert win.sample(np.array([0.1]), np.array([1.9]))[0] == 1.0
    assert np.isnan(win.sample(np.array([-1.0]), np.array([0.0]))[0])


def test_flat_terrain_has_open_horizon():
    surface = flat()
    z_obs = observer_height(surface, surface, 0.0, 0.0, eye=1.0)
    assert z_obs == pytest.approx(11.0)
    az, alt = horizon_profile(surface, 0.0, 0.0, z_obs, radius=150)
    assert len(az) == 360
    m = horizon_metrics(az, alt)
    assert m["horizon_max_deg"] == 0.0
    assert m["sky_visible_frac"] == pytest.approx(1.0)


def test_wall_to_the_south():
    """A 10 m high wall 50 m south of the observer: horizon ~ atan(9/50) to the south."""
    surface = flat(0.0)
    data = surface.data.copy()
    row = int((HALF - (-50.0)) / RES)  # y = -50 m
    data[row : row + 2, :] = 10.0
    surface = RasterWindow(data, surface.left, surface.top, RES)

    az, alt = horizon_profile(surface, 0.0, 0.0, z_obs=1.0, radius=150)
    south = alt[180]
    north = alt[0]
    assert south == pytest.approx(math.degrees(math.atan2(9.0, 50.0)), abs=0.5)
    assert north < 0.5
    m = horizon_metrics(az, alt)
    assert m["horizon_south_deg"] > 5
    assert m["sky_visible_frac"] < 1.0


def test_observer_falls_back_to_dsm_without_dtm():
    surface = flat(12.0)
    terrain = RasterWindow(np.full_like(surface.data, np.nan), surface.left, surface.top, RES)
    assert observer_height(terrain, surface, 0.0, 0.0, eye=1.0) == pytest.approx(13.0)
