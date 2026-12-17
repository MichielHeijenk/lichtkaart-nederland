"""Step 8: give the candidate spots a readable name.

Most car parks in OSM have no name. For those, ask the PDOK Locatieserver for
the nearest road (reverse geocoding) and use "Street, Place".
The OSM name, when there is one, still wins (see sql/07_horizon.sql).

Output: spot_names (cell_id, display_name, straatnaam, woonplaats, afstand_m)
Answers are cached in data/geocode_cache.json.

Run: python -m analysis.names
"""
from __future__ import annotations

import json
import time

import psycopg
import requests

from lichtkaart.config import ROOT, conninfo
from lichtkaart.naming import format_name

REVERSE_URL = "https://api.pdok.nl/bzk/locatieserver/search/v3_1/reverse"
CACHE = ROOT / "data" / "geocode_cache.json"
FIELDS = "weergavenaam,straatnaam,woonplaatsnaam,gemeentenaam,afstand,type"


def reverse(lat: float, lon: float, cache: dict) -> dict | None:
    """Nearest road; if none is found, the nearest address."""
    key = f"{lat:.6f},{lon:.6f}"
    if key in cache:
        return cache[key]
    doc = None
    for kind in ("weg", "adres"):
        resp = requests.get(
            REVERSE_URL,
            params={"lat": lat, "lon": lon, "type": kind, "rows": 1, "fl": FIELDS},
            timeout=30,
        )
        resp.raise_for_status()
        docs = resp.json().get("response", {}).get("docs", [])
        if docs:
            doc = docs[0]
            break
        time.sleep(0.2)
    cache[key] = doc
    time.sleep(0.2)  # be polite to the free service
    return doc


def main() -> None:
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}

    with psycopg.connect(conninfo()) as conn:
        candidates = conn.execute(
            """
            SELECT cell_id, parking_lat, parking_lon, parking_name
            FROM spot_candidates
            WHERE parking_lat IS NOT NULL
            ORDER BY score DESC
            """
        ).fetchall()

    rows = []
    for cell_id, lat, lon, osm_name in candidates:
        try:
            doc = reverse(lat, lon, cache)
        except requests.RequestException as exc:
            print(f"cel {cell_id}: geen naam opgehaald ({exc})")
            doc = None
        name = format_name(doc)
        afstand = doc.get("afstand") if doc else None
        rows.append((cell_id, name, (doc or {}).get("straatnaam"), (doc or {}).get("woonplaatsnaam"), afstand))
        shown = osm_name or name or "(geen naam gevonden)"
        print(f"cel {cell_id}: {shown}" + (f"  [OSM-naam, adres: {name}]" if osm_name else ""))

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

    with psycopg.connect(conninfo()) as conn, conn.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS spot_names CASCADE")
        cur.execute(
            """
            CREATE TABLE spot_names (
                cell_id      int PRIMARY KEY,
                display_name text,
                straatnaam   text,
                woonplaats   text,
                afstand_m    double precision
            )
            """
        )
        with cur.copy("COPY spot_names (cell_id, display_name, straatnaam, woonplaats, afstand_m) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)
    print(f"{len(rows)} namen geschreven naar spot_names")


if __name__ == "__main__":
    main()
