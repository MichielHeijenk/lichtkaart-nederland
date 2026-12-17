-- 01_grid: the analysis grid, generated entirely in SQL.
-- Variables (from the Makefile): :xmin :ymin :cell :nx :ny
-- i counts from the left, j from the BOTTOM. Python converts its raster rows to match.

DROP TABLE IF EXISTS grid CASCADE;

CREATE TABLE grid AS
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
     generate_series(0, :ny - 1) AS j;

ALTER TABLE grid ADD PRIMARY KEY (cell_id);
CREATE UNIQUE INDEX grid_ij_idx ON grid (i, j);
CREATE INDEX grid_geom_idx ON grid USING gist (geom);

ANALYZE grid;
SELECT count(*) AS grid_cells FROM grid;
