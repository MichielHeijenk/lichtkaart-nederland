-- 04_score: combine the factors into one score from 0 to 1.
-- Variables: :radius
--
-- Each factor is scaled to 0..1 (1 = good). The score is a weighted average.
-- The weights live in a table, so you can tune them without editing this file:
--     UPDATE score_weights SET weight = 0.3 WHERE factor = 'open';
--     then: make rescore

CREATE TABLE IF NOT EXISTS score_weights (
    factor      text PRIMARY KEY,
    weight      double precision NOT NULL CHECK (weight >= 0),
    description text
);

INSERT INTO score_weights (factor, weight, description) VALUES
    ('darkness',   0.45, 'Hemelhelderheid (Falchi): hoe donker de hele hemel is'),
    ('local_dark', 0.15, 'Weinig directe lichtbronnen in de cel (Black Marble)'),
    ('access',     0.15, 'Dichtbij een openbare parkeerplaats'),
    ('open',       0.15, 'Open terrein (heide, grasland, akker) in plaats van bos'),
    ('nearby',     0.10, 'Dichtbij huis')
ON CONFLICT (factor) DO NOTHING;

DROP MATERIALIZED VIEW IF EXISTS cell_scores CASCADE;

CREATE MATERIALIZED VIEW cell_scores AS
WITH w AS (
    SELECT
        COALESCE(MAX(weight) FILTER (WHERE factor = 'darkness'),   0) AS w_darkness,
        COALESCE(MAX(weight) FILTER (WHERE factor = 'local_dark'), 0) AS w_local_dark,
        COALESCE(MAX(weight) FILTER (WHERE factor = 'access'),     0) AS w_access,
        COALESCE(MAX(weight) FILTER (WHERE factor = 'open'),       0) AS w_open,
        COALESCE(MAX(weight) FILTER (WHERE factor = 'nearby'),     0) AS w_nearby
    FROM score_weights
),
-- Scale on the 5th-95th percentile, so a few extreme cells do not squash the rest
stats AS (
    SELECT
        percentile_cont(0.05) WITHIN GROUP (ORDER BY sqm_mag)              AS sqm_p05,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY sqm_mag)              AS sqm_p95,
        percentile_cont(0.05) WITHIN GROUP (ORDER BY ln(1 + bm_radiance))  AS bm_p05,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY ln(1 + bm_radiance))  AS bm_p95
    FROM cells
    WHERE sqm_mag IS NOT NULL
),
factors AS (
    SELECT
        c.cell_id,
        c.geom,
        c.total_mcd,
        c.sqm_mag,
        bortle_from_sqm(c.sqm_mag) AS bortle,
        c.bm_radiance,
        f.parking_id,
        f.parking_name,
        f.dist_parking_m,
        f.open_frac,
        f.forest_frac,
        f.in_natura2000,
        f.dist_home_m,
        -- Higher SQM = darker sky = better
        LEAST(1, GREATEST(0,
            (c.sqm_mag - s.sqm_p05) / NULLIF(s.sqm_p95 - s.sqm_p05, 0)
        )) AS f_darkness,
        -- Less local light = better. Log scale: radiance spans orders of magnitude.
        -- No Black Marble data -> neutral 0.5
        COALESCE(1 - LEAST(1, GREATEST(0,
            (ln(1 + c.bm_radiance) - s.bm_p05) / NULLIF(s.bm_p95 - s.bm_p05, 0)
        )), 0.5) AS f_local_dark,
        -- 1 at the parking, 0 from 1.5 km (you are carrying a telescope)
        COALESCE(GREATEST(0, 1 - f.dist_parking_m / 1500.0), 0) AS f_access,
        f.open_frac AS f_open,
        GREATEST(0, 1 - f.dist_home_m / :radius) AS f_nearby
    FROM cells c
    JOIN cell_features f USING (cell_id)
    CROSS JOIN stats s
)
SELECT
    fa.*,
    (  w.w_darkness   * fa.f_darkness
     + w.w_local_dark * fa.f_local_dark
     + w.w_access     * fa.f_access
     + w.w_open       * fa.f_open
     + w.w_nearby     * fa.f_nearby
    ) / NULLIF(w.w_darkness + w.w_local_dark + w.w_access + w.w_open + w.w_nearby, 0) AS score
FROM factors fa
CROSS JOIN w;

CREATE UNIQUE INDEX cell_scores_id_idx   ON cell_scores (cell_id);
CREATE INDEX        cell_scores_geom_idx ON cell_scores USING gist (geom);

SELECT
    round(min(score)::numeric, 3) AS score_min,
    round(avg(score)::numeric, 3) AS score_avg,
    round(max(score)::numeric, 3) AS score_max
FROM cell_scores;
