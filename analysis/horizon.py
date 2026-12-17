"""Step 7: horizon analysis with the AHN4 elevation model.

For each candidate spot (view spot_candidates, from sql/05_top_spots.sql):
    1. fetch a small DSM (surface: incl. trees/buildings) and DTM (ground) cut-out
       from the PDOK AHN WCS, at 0.5 m resolution;
    2. observer = the car park, at ground level + eye height;
    3. compute the horizon per degree of azimuth and summary numbers.

Output:
    horizon_summary (cell_id, z_obs, radius_m, sky_visible_frac, horizon_*_deg, south_open_frac)
    horizon_profile (cell_id, azimuth, altitude)

Downloads are cached in data/ahn_cache/, so a rerun is fast.

Run: python -m analysis.horizon
"""
from __future__ import annotations

import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import psycopg
import rasterio
import requests

from lichtkaart.config import ROOT, conninfo, setting
from lichtkaart.horizon import RasterWindow, horizon_metrics, horizon_profile, observer_height

WCS_URL = "https://service.pdok.nl/rws/ahn/wcs/v1_0"
CACHE = ROOT / "data" / "ahn_cache"
RES = 0.5
WORKERS = 4


def fetch_ahn(coverage: str, x: float, y: float, half: float) -> RasterWindow:
    """Fetch a square AHN cut-out around (x, y) via WCS 2.0.1, with a disk cache."""
    x0 = math.floor((x - half) / RES) * RES
    y0 = math.floor((y - half) / RES) * RES
    size = math.ceil(2 * half / RES) * RES
    x1, y1 = x0 + size, y0 + size

    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{coverage}_{x0:.1f}_{y0:.1f}_{size:.0f}.tif"
    if not path.exists():
        params = [
            ("SERVICE", "WCS"),
            ("VERSION", "2.0.1"),
            ("REQUEST", "GetCoverage"),
            ("COVERAGEID", coverage),
            ("SUBSET", f"x({x0},{x1})"),
            ("SUBSET", f"y({y0},{y1})"),
            ("FORMAT", "image/tiff"),
        ]
        resp = requests.get(WCS_URL, params=params, timeout=180)
        resp.raise_for_status()
        if "tiff" not in resp.headers.get("Content-Type", ""):
            raise RuntimeError(f"WCS gaf geen GeoTIFF terug: {resp.text[:300]}")
        # Threads may fetch the same cut-out (two candidates sharing a car park):
        # write to a private temp file, then rename in one step.
        tmp = path.with_name(f"{path.name}.{threading.get_ident()}.part")
        tmp.write_bytes(resp.content)
        os.replace(tmp, path)

    with rasterio.open(path) as src:
        data = src.read(1).astype("float64")
        if src.nodata is not None:
            data[data == src.nodata] = np.nan
        t = src.transform
    # AHN marks "no data" with huge float values; heights in NL are -10..330 m
    data[(data > 1000) | (data < -100)] = np.nan
    if not math.isclose(t.a, -t.e):
        raise ValueError("Onverwachte pixelvorm in AHN-uitsnede")
    return RasterWindow(data, left=t.c, top=t.f, res=t.a)


def write_results(rows: list[dict], profiles: list[tuple[int, float, float]]) -> None:
    with psycopg.connect(conninfo()) as conn, conn.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS horizon_profile CASCADE")
        cur.execute("DROP TABLE IF EXISTS horizon_summary CASCADE")
        cur.execute(
            """
            CREATE TABLE horizon_summary (
                cell_id            int PRIMARY KEY,
                z_obs              double precision,
                radius_m           double precision,
                sky_visible_frac   double precision,
                horizon_mean_deg   double precision,
                horizon_south_deg  double precision,
                horizon_max_deg    double precision,
                south_open_frac    double precision
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE horizon_profile (
                cell_id  int NOT NULL,
                azimuth  double precision NOT NULL,
                altitude double precision NOT NULL,
                PRIMARY KEY (cell_id, azimuth)
            )
            """
        )
        cols = list(rows[0].keys()) if rows else []
        if rows:
            with cur.copy(f"COPY horizon_summary ({', '.join(cols)}) FROM STDIN") as copy:
                for r in rows:
                    copy.write_row([r[c] for c in cols])
            with cur.copy("COPY horizon_profile (cell_id, azimuth, altitude) FROM STDIN") as copy:
                for p in profiles:
                    copy.write_row(p)


def main() -> None:
    radius = float(setting("HORIZON_RADIUS_M", "400"))
    eye = float(setting("HORIZON_EYE_HEIGHT_M", "1.0"))

    with psycopg.connect(conninfo()) as conn:
        candidates = conn.execute(
            """
            SELECT cell_id, ST_X(obs_geom), ST_Y(obs_geom), parking_name
            FROM spot_candidates
            WHERE obs_geom IS NOT NULL
            ORDER BY score DESC
            """
        ).fetchall()
    print(f"{len(candidates)} kandidaten, straal {radius:.0f} m, ooghoogte {eye} m")

    def analyse(cell_id: int, x: float, y: float):
        surface = fetch_ahn("dsm_05m", x, y, radius + 5)
        terrain = fetch_ahn("dtm_05m", x, y, 10)
        z_obs = observer_height(terrain, surface, x, y, eye=eye)
        az, alt = horizon_profile(surface, x, y, z_obs, radius=radius)
        return z_obs, az, alt

    rows: list[dict] = []
    profiles: list[tuple[int, float, float]] = []
    t_start = time.time()
    # Downloads dominate, so a few in parallel help a lot. 4 is polite to the free PDOK service.
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(analyse, cid, x, y): (cid, name) for cid, x, y, name in candidates}
        for n, fut in enumerate(as_completed(futures), start=1):
            cell_id, name = futures[fut]
            try:
                z_obs, az, alt = fut.result()
            except Exception as exc:  # one failing spot should not stop the rest
                print(f"[{n:4d}/{len(candidates)}] cel {cell_id}: overgeslagen ({exc})")
                continue
            m = horizon_metrics(az, alt)
            rows.append({"cell_id": cell_id, "z_obs": z_obs, "radius_m": radius, **m})
            profiles.extend((cell_id, float(a), float(h)) for a, h in zip(az, alt))
            print(
                f"[{n:4d}/{len(candidates)}] cel {cell_id} {name or '(geen naam)'}: "
                f"{m['sky_visible_frac']:.0%} hemel zichtbaar, "
                f"horizon zuid {m['horizon_south_deg']:.1f}° ({time.time() - t_start:.0f}s)",
                flush=True,
            )

    if not rows:
        raise SystemExit("Geen enkele horizon berekend; zie de meldingen hierboven.")
    write_results(rows, profiles)
    print(f"{len(rows)} horizonprofielen geschreven")


if __name__ == "__main__":
    main()
