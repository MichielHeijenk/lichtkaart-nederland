-- 03_features: per cell, everything apart from darkness that makes a spot usable.
-- Variables: :home_x :home_y

-- Clean up OSM land cover: make geometries valid, keep only polygons, and split
-- big polygons into small pieces (ST_Subdivide) so the spatial index works well.
DROP TABLE IF EXISTS landcover_sub;
CREATE TABLE landcover_sub AS
SELECT class, ST_Subdivide(ST_CollectionExtract(ST_MakeValid(geom), 3), 256) AS geom
FROM landcover;
CREATE INDEX landcover_sub_geom_idx ON landcover_sub USING gist (geom);

CREATE INDEX IF NOT EXISTS parkings_geom_idx   ON parkings   USING gist (geom);
CREATE INDEX IF NOT EXISTS natura2000_geom_idx ON natura2000 USING gist (geom);
ANALYZE landcover_sub; ANALYZE parkings; ANALYZE natura2000;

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
    LEAST(1, COALESCE(lc.open_area,   0) / ST_Area(c.geom)) AS open_frac,
    LEAST(1, COALESCE(lc.forest_area, 0) / ST_Area(c.geom)) AS forest_frac,
    EXISTS (
        SELECT 1 FROM natura2000 n
        WHERE ST_Intersects(n.geom, ST_Centroid(c.geom))
    ) AS in_natura2000,
    ST_Distance(
        ST_Centroid(c.geom),
        ST_SetSRID(ST_MakePoint(:home_x, :home_y), 28992)
    ) AS dist_home_m
FROM cells c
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
-- Share of the cell that is open land vs forest
LEFT JOIN LATERAL (
    SELECT
        SUM(ST_Area(ST_Intersection(l.geom, c.geom))) FILTER (WHERE l.class = 'open')   AS open_area,
        SUM(ST_Area(ST_Intersection(l.geom, c.geom))) FILTER (WHERE l.class = 'forest') AS forest_area
    FROM landcover_sub l
    WHERE ST_Intersects(l.geom, c.geom)
) lc ON true
WHERE c.sqm_mag IS NOT NULL;

ALTER TABLE cell_features ADD PRIMARY KEY (cell_id);
ANALYZE cell_features;

SELECT
    round(avg(dist_parking_m))           AS avg_dist_parking_m,
    round(avg(open_frac)::numeric, 2)    AS avg_open_frac,
    round(avg(forest_frac)::numeric, 2)  AS avg_forest_frac,
    sum(in_natura2000::int)              AS cells_in_natura2000
FROM cell_features;
