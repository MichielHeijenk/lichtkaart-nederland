"""Unit conversions for sky brightness. Mirrors the SQL functions in sql/00_setup.sql.

Luminance L (mcd/m2) <-> sky quality M (mag/arcsec2), using the RIVM convention:
    L = 10.8e7 * 10^(-0.4 * M)
"""
from __future__ import annotations

import math

# Natural sky background assumed by Falchi et al. (2016): 174 ucd/m2
NATURAL_SKY_MCD = 0.174


def sqm_from_mcd(l_mcd: float) -> float:
    return -2.5 * math.log10(l_mcd / 1.08e8)


def mcd_from_sqm(m: float) -> float:
    return 1.08e8 * 10 ** (-0.4 * m)


def bortle_from_sqm(m: float) -> float:
    """Rough Bortle class from an SQM value. Indicative only: Bortle is a visual scale."""
    for threshold, bortle in [
        (21.75, 1), (21.6, 2), (21.3, 3), (20.8, 4),
        (20.3, 4.5), (19.25, 5), (18.5, 6), (18.0, 7),
    ]:
        if m >= threshold:
            return bortle
    return 8
