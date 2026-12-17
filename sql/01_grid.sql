-- 01_grid: the analysis grid, generated entirely in SQL.
-- Variables (from the Makefile): :xmin :ymin :cell :nx :ny
-- i counts from the left, j from the BOTTOM. Python converts its raster rows to match.
--
-- The rectangle around the country is mostly sea and neighbouring countries.
-- When the land mask exists (python -m ingest.boundary), only cells that touch
-- land are kept: about 170,000 of the 345,600. cell_id stays j * nx + i, so it
-- still matches the raster position.

DROP TABLE IF EXISTS grid CASCADE;

CREATE TABLE IF NOT EXISTS nl_land_sub (geom geometry(Polygon, 28992));

CREATE TABLE grid AS
WITH rect AS (
    SELECT
        (j * :nx + i)                AS cell_id,
        i,
        j,
        ST_MakeEnvelope(
            :xmin + i * :cell,       :ymin + j * :cell,
            :xmin + (i + 1) * :cell, :ymin + (j + 1) * :cell,
            28992
        )::geometry(Polygon, 28992)  AS geom
    FROM generate_series(0, :nx - 1) AS i,
         generate_series(0, :ny - 1) AS j
)
SELECT r.*
FROM rect r
WHERE NOT EXISTS (SELECT 1 FROM nl_land_sub)          -- no mask: keep the full rectangle
   OR EXISTS (SELECT 1 FROM nl_land_sub l WHERE ST_Intersects(l.geom, r.geom));

ALTER TABLE grid ADD PRIMARY KEY (cell_id);
CREATE UNIQUE INDEX grid_ij_idx ON grid (i, j);
CREATE INDEX grid_geom_idx ON grid USING gist (geom);

ANALYZE grid;
SELECT count(*) AS grid_cells FROM grid;
