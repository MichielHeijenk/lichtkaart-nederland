-- 07_horizon: re-rank the candidates with the horizon from AHN4.
-- Needs: python -m analysis.horizon (tables horizon_summary, horizon_profile).
--
-- f_horizon (0..1) = half "how much sky do I see" + half "how low is the south".
-- A south horizon of 30 degrees or more counts as fully blocked.
-- final_score = weighted average of the existing score and f_horizon.

-- Names from analysis/names.py. Created empty if that step has not run yet,
-- so this file always works.
CREATE TABLE IF NOT EXISTS spot_names (
    cell_id      int PRIMARY KEY,
    display_name text,
    straatnaam   text,
    woonplaats   text,
    afstand_m    double precision
);

INSERT INTO score_weights (factor, weight, description) VALUES
    ('horizon', 0.25, 'Vrije horizon vanaf de parkeerplaats (AHN4), vooral naar het zuiden')
ON CONFLICT (factor) DO NOTHING;

DROP MATERIALIZED VIEW IF EXISTS top_spots_final;

CREATE MATERIALIZED VIEW top_spots_final AS
WITH w AS (
    SELECT
        COALESCE(SUM(weight) FILTER (WHERE factor <> 'horizon'), 0) AS w_base,
        COALESCE(MAX(weight) FILTER (WHERE factor =  'horizon'), 0) AS w_horizon
    FROM score_weights
),
scored AS (
    SELECT
        c.*,
        c.score AS base_score,
        -- OSM name of the car park if it has one, otherwise "Street, Place"
        COALESCE(NULLIF(c.parking_name, ''), sn.display_name) AS spot_name,
        h.z_obs,
        h.sky_visible_frac,
        h.horizon_mean_deg,
        h.horizon_south_deg,
        h.horizon_max_deg,
        h.south_open_frac,
        0.5 * h.sky_visible_frac
          + 0.5 * (1 - LEAST(h.horizon_south_deg, 30) / 30.0) AS f_horizon
    FROM spot_candidates c
    LEFT JOIN horizon_summary h USING (cell_id)
    LEFT JOIN spot_names sn USING (cell_id)
),
final AS (
    SELECT
        s.*,
        CASE
            WHEN s.f_horizon IS NULL OR w.w_base + w.w_horizon = 0 THEN s.score
            ELSE (s.score * w.w_base + s.f_horizon * w.w_horizon) / (w.w_base + w.w_horizon)
        END AS final_score,
        (
            SELECT array_agg(round(hp.altitude::numeric, 1)::float8 ORDER BY hp.azimuth)
            FROM horizon_profile hp
            WHERE hp.cell_id = s.cell_id
        ) AS horizon_profile
    FROM scored s
    CROSS JOIN w
)
SELECT (row_number() OVER (ORDER BY final_score DESC))::int AS rank, *
FROM final
ORDER BY final_score DESC;  -- all candidates: the map picks the best 10 within your distance

SELECT
    rank,
    round(final_score::numeric, 3)               AS final,
    round(base_score::numeric, 3)                AS base,
    round((sky_visible_frac * 100)::numeric)     AS sky_pct,
    round(horizon_south_deg::numeric, 1)         AS south_deg,
    spot_name
FROM top_spots_final
ORDER BY rank
LIMIT 15;
