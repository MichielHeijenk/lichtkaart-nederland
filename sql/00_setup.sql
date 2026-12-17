-- 00_setup: extensions and helper functions.

CREATE EXTENSION IF NOT EXISTS postgis;

-- Luminance (mcd/m2) -> sky quality (mag/arcsec2).  RIVM: L = 10.8e7 * 10^(-0.4 M)
-- log() on double precision is base 10 in PostgreSQL.
CREATE OR REPLACE FUNCTION sqm_from_mcd(l_mcd double precision)
RETURNS double precision
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN l_mcd > 0 THEN -2.5 * log(l_mcd / 1.08e8) END
$$;

-- Indicative Bortle class from an SQM value (Bortle is really a visual scale).
CREATE OR REPLACE FUNCTION bortle_from_sqm(m double precision)
RETURNS numeric
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE
        WHEN m IS NULL   THEN NULL
        WHEN m >= 21.75  THEN 1
        WHEN m >= 21.6   THEN 2
        WHEN m >= 21.3   THEN 3
        WHEN m >= 20.8   THEN 4
        WHEN m >= 20.3   THEN 4.5
        WHEN m >= 19.25  THEN 5
        WHEN m >= 18.5   THEN 6
        WHEN m >= 18.0   THEN 7
        ELSE 8
    END
$$;
