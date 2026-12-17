-- 06_validation: compare the model with real measurements.
--
-- RIVM measured sky brightness with Sky Quality Meters at nine stations
-- (Meetnet Hemelhelderheid Nederland, 2011-2012), from the darkest (Schiermonnikoog)
-- to a greenhouse area (Schipluiden). Value used: the MEDIAN over the whole
-- astronomical night WITHOUT moonlight, in mcd/m2 (table 2A of the "Kentallen" document
-- per station, www.rivm.nl/mhn). Coordinates from the same documents.
--
-- Caveats:
--   - different years: measurements 2011-2012, Falchi based on 2015 satellite data;
--   - the medians include cloudy nights. Clouds darken a natural sky but brighten a
--     light-polluted one, so expect the model to be too dark in towns and close in the
--     countryside;
--   - Vlaardingen: the "whole night" row in the RIVM document equals Utrecht's
--     "after midnight" row and does not fit Vlaardingen's own before/after values
--     (27 and 25). Kept for reference, but flagged and left out of the summary.

DROP VIEW IF EXISTS validation_summary;
DROP VIEW IF EXISTS validation;
DROP TABLE IF EXISTS rivm_stations;

CREATE TABLE rivm_stations (
    station              text PRIMARY KEY,
    lat                  double precision NOT NULL,
    lon                  double precision NOT NULL,
    measured_median_mcd  double precision NOT NULL,
    reliable             boolean NOT NULL DEFAULT true,
    note                 text
);

INSERT INTO rivm_stations (station, lat, lon, measured_median_mcd, reliable, note) VALUES
    ('Schiermonnikoog', 53.4814,   6.2021,   0.30, true,  'Nationaal Park, eendenkooi'),
    ('Springendal',     52.4384,   6.8812,   0.45, true,  'Natura 2000, Twente'),
    ('Radio Kootwijk',  52.1865,   5.8110,   0.57, true,  'Natura 2000, Veluwe'),
    ('Arkemheen',       52.251,    5.4370,   1.1,  true,  'polder bij Nijkerk/Amersfoort'),
    ('Cabauw',          51.9681,   4.9293,   1.9,  true,  'open land, KNMI-meetmast'),
    ('Arnhem',          51.9410,   5.8755,   5.5,  true,  'rand woonwijk, nabij snelweg'),
    ('Utrecht',         52.075392, 5.110103, 13,   true,  'rand stadscentrum'),
    ('Vlaardingen',     51.9105,   4.3263,   14,   false, 'tabelwaarde lijkt gekopieerd van Utrecht; voor/na middernacht 27/25'),
    ('Schipluiden',     51.9926,   4.2807,   24,   true,  'kassengebied, sterk wisselend');

CREATE VIEW validation AS
SELECT
    s.station,
    s.reliable,
    s.measured_median_mcd,
    round(sqm_from_mcd(s.measured_median_mcd)::numeric, 2)       AS measured_sqm,
    round(c.total_mcd::numeric, 3)                               AS model_total_mcd,
    round(c.sqm_mag::numeric, 2)                                 AS model_sqm,
    round((c.total_mcd / s.measured_median_mcd)::numeric, 2)     AS ratio_model_vs_measured,
    round((c.sqm_mag - sqm_from_mcd(s.measured_median_mcd))::numeric, 2) AS diff_mag,
    s.note
FROM rivm_stations s
-- Nearest cell instead of ST_Contains: a station on a dike or the coast can fall
-- just outside the land mask
CROSS JOIN LATERAL (
    SELECT c.total_mcd, c.sqm_mag
    FROM cells c
    WHERE c.sqm_mag IS NOT NULL
    ORDER BY c.geom <-> ST_Transform(ST_SetSRID(ST_MakePoint(s.lon, s.lat), 4326), 28992)
    LIMIT 1
) c
ORDER BY s.measured_median_mcd;

-- One line for the README and the map: how well does the model follow the measurements?
-- Correlation on log scale, because brightness spans two orders of magnitude.
CREATE VIEW validation_summary AS
SELECT
    count(*)                                                           AS stations,
    round(corr(ln(model_total_mcd), ln(measured_median_mcd))::numeric, 2) AS r_log,
    round(percentile_cont(0.5) WITHIN GROUP (ORDER BY ratio_model_vs_measured)::numeric, 2) AS median_ratio,
    round(avg(abs(diff_mag))::numeric, 2)                              AS mean_abs_diff_mag
FROM validation
WHERE reliable;

SELECT station, measured_median_mcd AS gemeten, model_total_mcd AS model,
       ratio_model_vs_measured AS ratio, measured_sqm, model_sqm, diff_mag, reliable
FROM validation;
SELECT * FROM validation_summary;
