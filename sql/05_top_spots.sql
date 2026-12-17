-- 05_top_spots: the best spots, spread out over the area.
--
-- Without spreading, the top 15 would be 15 neighbouring cells in the same heath.
-- So: divide the area into 3 x 3 km blocks, keep the best cell per block
-- (DISTINCT ON), then take the best 60 as candidates. That is more than the
-- map shows, so the distance slider still has enough spots nearby.
--
-- The observing point (obs_geom) is the nearest public car park: you can usually
-- stand there at night, even when the nature area itself is closed.
--
-- spot_candidates (60) -> horizon analysis (analysis/horizon.py) -> top_spots_final (07)
-- top_spots (15) is the ranking without horizon.

DROP MATERIALIZED VIEW IF EXISTS top_spots;
DROP MATERIALIZED VIEW IF EXISTS spot_candidates CASCADE;

CREATE MATERIALIZED VIEW spot_candidates AS
WITH per_block AS (
    SELECT DISTINCT ON (floor(ST_X(ST_Centroid(geom)) / 3000), floor(ST_Y(ST_Centroid(geom)) / 3000))
        cell_id,
        score,
        sqm_mag,
        bortle,
        open_frac,
        dist_parking_m,
        dist_home_m,
        in_natura2000,
        parking_id,
        parking_name,
        ST_Centroid(geom) AS geom
    FROM cell_scores
    WHERE score IS NOT NULL
      AND dist_parking_m <= 1500
    ORDER BY floor(ST_X(ST_Centroid(geom)) / 3000), floor(ST_Y(ST_Centroid(geom)) / 3000), score DESC
)
SELECT
    b.*,
    p.geom                           AS obs_geom,
    ST_Y(ST_Transform(p.geom, 4326)) AS parking_lat,
    ST_X(ST_Transform(p.geom, 4326)) AS parking_lon
FROM per_block b
LEFT JOIN parkings p ON p.osm_id = b.parking_id
ORDER BY b.score DESC
LIMIT 60;

CREATE MATERIALIZED VIEW top_spots AS
SELECT (row_number() OVER (ORDER BY score DESC))::int AS rank, *
FROM spot_candidates
ORDER BY score DESC
LIMIT 15;

SELECT rank, round(score::numeric, 3) AS score, round(sqm_mag::numeric, 2) AS sqm,
       bortle, round(dist_parking_m) AS parking_m, parking_name
FROM top_spots
ORDER BY rank;
