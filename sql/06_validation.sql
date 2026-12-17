-- 06_validation: compare the model with a real measurement.
--
-- RIVM measured sky brightness at Radio Kootwijk (52.1865 N, 5.8110 E) in the
-- Meetnet Hemelhelderheid Nederland (2011-2014). Median per night without moonlight:
-- 0.57 mcd/m2. Source: RIVM, "Kentallen Radio Kootwijk".
--
-- Note: different years (measurement 2011-2014, Falchi based on 2015) and the
-- measurement includes cloudy nights. A ratio between ~0.5 and 2 is reasonable.

DROP VIEW IF EXISTS validation;

CREATE VIEW validation AS
WITH station AS (
    SELECT
        'Radio Kootwijk'::text          AS station,
        0.57::double precision          AS measured_median_mcd,
        ST_Transform(ST_SetSRID(ST_MakePoint(5.8110, 52.1865), 4326), 28992) AS geom
)
SELECT
    s.station,
    s.measured_median_mcd,
    round(sqm_from_mcd(s.measured_median_mcd)::numeric, 2)   AS measured_sqm,
    round(c.total_mcd::numeric, 3)                           AS model_total_mcd,
    round(c.sqm_mag::numeric, 2)                             AS model_sqm,
    round((c.total_mcd / s.measured_median_mcd)::numeric, 2) AS ratio_model_vs_measured
FROM station s
JOIN cells c ON ST_Contains(c.geom, s.geom);

SELECT * FROM validation;
