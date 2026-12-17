-- 03_features: per cell, everything apart from darkness that makes a spot usable.
--
-- Open/forest fractions come from ingest/osm.py, which rasterises the OSM land cover
-- at 25 m and averages it per cell (tables open_values / forest_values, like Falchi).
-- That replaces a polygon intersection that would take hours for the whole country.

CREATE INDEX IF NOT EXISTS parkings_geom_idx   ON parkings   USING gist (geom);
CREATE INDEX IF NOT EXISTS natura2000_geom_idx ON natura2000 USING gist (geom);
ANALYZE parkings; ANALYZE natura2000;

-- Only parking places you are allowed to use, and no garages
-- (garages are typically in towns and lit up).
CREATE OR REPLACE VIEW parkings_public AS
SELECT *
FROM parkings
WHERE (access  IS NULL OR access  IN ('yes', 'public', 'permissive', 'destination'))
  AND (parking IS NULL OR parking NOT IN ('underground', 'multi-storey', 'rooftop'));

DROP TABLE IF EXISTS cell_features CASCADE;

CREATE TABLE cell_features AS
SELECT
    c.cell_id,
    np.parking_id,
    np.parking_name,
    np.dist_parking_m,
    LEAST(1, COALESCE(o.val, 0)) AS open_frac,
    LEAST(1, COALESCE(f.val, 0)) AS forest_frac,
    EXISTS (
        SELECT 1 FROM natura2000 n
        WHERE ST_Intersects(n.geom, ST_Centroid(c.geom))
    ) AS in_natura2000
FROM cells c
LEFT JOIN open_values   o ON o.i = c.i AND o.j = c.j
LEFT JOIN forest_values f ON f.i = c.i AND f.j = c.j
-- Nearest parking: the <-> operator does a KNN search on the GiST index
LEFT JOIN LATERAL (
    SELECT
        p.osm_id                               AS parking_id,
        p.name                                 AS parking_name,
        ST_Distance(p.geom, ST_Centroid(c.geom)) AS dist_parking_m
    FROM parkings_public p
    ORDER BY p.geom <-> ST_Centroid(c.geom)
    LIMIT 1
) np ON true
WHERE c.sqm_mag IS NOT NULL;

ALTER TABLE cell_features ADD PRIMARY KEY (cell_id);
ANALYZE cell_features;

SELECT
    count(*)                             AS cells,
    round(avg(dist_parking_m))           AS avg_dist_parking_m,
    round(avg(open_frac)::numeric, 2)    AS avg_open_frac,
    round(avg(forest_frac)::numeric, 2)  AS avg_forest_frac,
    sum(in_natura2000::int)              AS cells_in_natura2000
FROM cell_features;
