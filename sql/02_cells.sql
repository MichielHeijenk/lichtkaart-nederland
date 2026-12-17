-- 02_cells: attach the raster values to the grid and derive sky brightness.
--
-- Falchi gives ARTIFICIAL brightness. Add the natural background (0.174 mcd/m2,
-- the value Falchi et al. 2016 assume) for the total sky brightness that an SQM
-- meter, or your camera, would actually see.

DROP TABLE IF EXISTS cells CASCADE;

CREATE TABLE cells AS
SELECT
    g.cell_id,
    g.i,
    g.j,
    g.geom,
    f.val                         AS falchi_artificial_mcd,
    f.val + 0.174                 AS total_mcd,
    sqm_from_mcd(f.val + 0.174)   AS sqm_mag,
    b.val                         AS bm_radiance
FROM grid g
LEFT JOIN falchi_values      f ON f.i = g.i AND f.j = g.j
LEFT JOIN blackmarble_values b ON b.i = g.i AND b.j = g.j;

ALTER TABLE cells ADD PRIMARY KEY (cell_id);
CREATE INDEX cells_geom_idx ON cells USING gist (geom);
ANALYZE cells;

-- Quick check: how many cells have data, and what range?
SELECT
    count(*)                                  AS cells,
    count(sqm_mag)                            AS with_falchi,
    count(bm_radiance)                        AS with_blackmarble,
    round(min(sqm_mag)::numeric, 2)           AS sqm_min,
    round(max(sqm_mag)::numeric, 2)           AS sqm_max
FROM cells;
