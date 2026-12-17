# CLAUDE.md: Lichtkaart Nederland (repo: lichtkaart-nederland)

Context voor Claude Code. Lees dit eerst; de README beschrijft het project voor buitenstaanders,
BOUWGIDS.md is de leerroute voor Michiel (bijgewerkt voor de landelijke versie).
De lokale map heet nog `lichtkaart-veluwe`; de GitHub-repo heet sinds 2026-12-17 `lichtkaart-nederland`.

## Wat dit is

Geo-portfolioproject van Michiel (data engineer, Apeldoorn, zoekt een baan met geo-focus).
Doel: de donkerste, bereikbare plekken van **heel Nederland** vinden voor astrofotografie met een Seestar S50.
Begon als 80×80 km rond Apeldoorn; sinds 2026-12-17 landelijk.
Pipeline: **Python → PostGIS (Docker) → SQL → PMTiles + GeoJSON → MapLibre-kaart → GitHub Pages**.

**Werkwijze:** Michiel wil het project begrijpen en zelf kunnen nabouwen. Leg bij wijzigingen kort uit
*waarom*, niet alleen *wat*. Vraag of hij iets zelf wil proberen voordat je grote stukken schrijft.
Communiceer in het Nederlands; code, commentaar en commit-messages in het Engels.

## Omgeving (Windows)

- Windows 11 Pro, **PowerShell**. Projectmap: `G:\BEWAREN\Astronomie\lichtkaart-veluwe`.
- **Python 3.13** in `.venv` (activeren: `.\.venv\Scripts\Activate.ps1`).
- **Docker Desktop** op `E:\Docker`, data in `E:\DockerData`. C: is een kleine SSD: zet nooit grote data op C:.
- **Docker-image `lichtkaart-tools`** (osmium + tippecanoe), bouwen met `docker build -t lichtkaart-tools tools`.
- **Git** op `G:\Git`, **gh** in `C:\Program Files\GitHub CLI` (ingelogd als MichielHeijenk). Oude shells: PATH verversen.
- **Geen `make`** op deze machine. De Makefile is er voor Linux/macOS en CI; gebruik op Windows de PowerShell-commando's hieronder.
- `.env` (niet in git) = `.env.example`. De Apeldoorn-instellingen staan als back-up in `.env.bak-apeldoorn`.

PowerShell-hulpjes (per sessie opnieuw definiëren):
```powershell
function psqlk { docker compose exec -T db psql -v ON_ERROR_STOP=1 -U lichtkaart -d lichtkaart @args }
$vars = "-v","xmin=10000","-v","ymin=305000","-v","cell=500","-v","nx=540","-v","ny=640"
```
`$vars` hoort bij de bbox in `.env` (XMIN..YMAX in RD, cellen 500 m). Pas mee aan als `.env` verandert.
Let op: in PowerShell een array niet slicen om commando's samen te stellen; gebruik de functie.

## Volledige pipeline (volgorde)

```powershell
docker compose up -d --wait
docker build -q -t lichtkaart-tools tools      # eenmalig
psqlk -f /sql/00_setup.sql
python -m ingest.boundary         # CBS-gemeenten (PDOK) -> nl_land: landmasker
psqlk @vars -f /sql/01_grid.sql   # ~144.000 landcellen
python -m ingest.falchi           # data/raw/World_Atlas_2015.tif (aanwezig)
python -m ingest.blackmarble      # nog geen bestand -> lege tabel (factor neutraal)
python -m ingest.osm              # Geofabrik-PBF (~1,3 GB, data/raw) -> osmium (Docker) -> parkings + open/forest_values
python -m ingest.natura2000
foreach ($f in "02_cells","03_features","04_score","05_top_spots","06_validation") { psqlk @vars -f "/sql/$f.sql"; if ($LASTEXITCODE) { break } }
python -m analysis.horizon        # AHN4 via PDOK WCS, 4 parallel, cache in data/ahn_cache (~3 MB/kandidaat)
python -m analysis.names          # PDOK Locatieserver reverse, cache in data/geocode_cache.json
psqlk -f /sql/07_horizon.sql
python -m export.export_geojson   # -> map/data/lichtkaart.pmtiles (tippecanoe) + top_spots.geojson
python -m export.serve            # http://localhost:8000 (met range requests, nodig voor PMTiles)
python -m pytest                  # 18 tests, alleen numpy nodig
```

## Architectuur en conventies

- **CRS:** alles in RD New (EPSG:28992), meters. Pas bij export naar EPSG:4326.
- **Grid:** bbox `XMIN/YMIN/XMAX/YMAX` in `.env` (oude middelpunt+straal werkt nog als fallback). `01_grid.sql` houdt alleen cellen die `nl_land_sub` raken; `cell_id = j*nx+i` blijft gelijk aan de rasterpositie.
- **Grid-conventie (belangrijk):** rasterrij 0 = noordrand; in SQL telt `j` vanaf de zuidrand. `Grid.ij_from_rowcol()` in `lichtkaart/config.py` vertaalt. Getest in `tests/test_grid.py`.
- **Rasterbronnen → tabel `(i, j, val)`** via `write_grid_values()`: Falchi, Black Marble, en ook OSM-landgebruik (`open_values`, `forest_values`: polygonen gerasteriseerd op 25 m, gemiddeld per 500 m-cel). Dat vervangt een polygoon-intersectie die landelijk uren zou duren.
- **SQL-bestanden zijn idempotent** en genummerd. Psql-variabelen (`:xmin` enz.) komen uit `$vars`.
- **Gewichten** in tabel `score_weights`: darkness 0.45, local_dark 0.15, access 0.15, open 0.15, horizon 0.25. `nearby` (afstand huis) is verwijderd: afstand regelt de bezoeker zelf met reistijd.
- **Rekenkern zonder GDAL:** `lichtkaart/horizon.py`, `units.py`, `naming.py` gebruiken alleen numpy/stdlib, zodat tests in CI draaien. Houd dat zo.
- **Mappen:** `ingest/`, `analysis/`, `sql/`, `export/` (→ `map/data/`, plus `serve.py`), `map/` (statische site, geen build-stap), `tools/` (Dockerfile), `data/work/` (tussenbestanden, niet in git).

## Belangrijke tabellen/views

`nl_land(_sub)` → `grid` → `cells` (Falchi + Black Marble, SQM) → `cell_features` (parkeerplaats via KNN, open/bos uit rastertabellen, Natura 2000)
→ `cell_scores` (mat. view) → `spot_candidates` (1000: beste cel per blok van 3×3 km, één per parkeerplaats, elke regio van 15×15 km gegarandeerd haar beste 2, rest op score)
→ `horizon_summary`/`horizon_profile` + `spot_names` → `top_spots_final`. `validation` + `validation_summary`: model vs. 9 RIVM-meetstations.

## Keuzes en bekende eigenaardigheden

- **Waarneemplek = parkeerplaats**, omdat veel natuurgebied 's nachts dicht is. Toegangsregels zijn nog NIET uitgesloten.
- **osmium export schrijft gesloten ways dubbel** (lijn + vlak): `ingest/osm.py` ontdubbelt; `parkings.osm_id` is primary key zodat het luid faalt.
- **Spreiding kandidaten:** puur op score zouden ze allemaal in Drenthe/Friesland/Veluwe liggen; daarom de regio-garantie in `05_top_spots.sql`.
- **Natuurlijke achtergrond** 0.174 mcd/m² (Falchi 2016). SQM = −2.5·log10(L/1.08e8).
- **Validatie:** 9 RIVM-meetstations (2011–2012, mediaan hele nacht zonder maan, tabel `rivm_stations`).
  r(log) = 0.93 over 8 betrouwbare stations; platteland model 0.2–0.4 mag te donker, Arnhem/Utrecht 1.5 mag.
  Vlaardingen staat op `reliable = false` (waarde in het RIVM-document lijkt gekopieerd van Utrecht).
- **AHN-nodata** is een enorm float-getal: filteren (>1000 of <−100 → NaN).
- **PostgreSQL `round(x, n)`** werkt alleen op `numeric`: altijd `::numeric` casten.
- **Export:** geen `set_precision` op tile-lagen (breekt Waddenzee-polygonen); tippecanoe met `--coalesce-densest-as-needed`. PMTiles ~15 MB.
- **Privacy:** er staat geen thuisadres meer in de configuratie; de bezoeker vult zelf een adres in (alleen in diens localStorage).
- **Kaart (`map/app.js`):** zonder adres de 10 beste plekken van NL; met adres: PDOK-geocoding → 200 kandidaten (150 dichtstbij + 50 best scorend binnen 200 km) → één OSRM-tabelverzoek (FOSSGIS, géén sleutel; getest tot 200 punten) → slider in minuten. Markers alleen voor zichtbare plekken.
- **Lokaal serveren** met `python -m export.serve`, niet `http.server`: PMTiles vraagt byte-ranges.

## Licenties

Code MIT. Falchi CC BY-NC 4.0 (niet-commercieel, naamsvermelding). OSM ODbL. PDOK-data (CBS, Natura 2000, AHN, BRT) open. Ruwe data niet committen (`data/raw`, `data/work`, caches staan in `.gitignore`).

## Status en volgende stappen

- Gedaan: reistijd (client-side OSRM), Git/GitHub/Pages (`MichielHeijenk/lichtkaart-nederland`, live op https://michielheijenk.github.io/lichtkaart-nederland/; elke push naar `main` test en publiceert `map/`), landelijke uitbreiding, validatie tegen 9 RIVM-stations, BOUWGIDS landelijk.
- Mogelijk: nachtplanner (Open-Meteo + maanfase), toegangsbeperkingen uitsluiten, Black Marble meerdere jaren, eigen SQM/Seestar-metingen als validatiepunten, orchestratie met Prefect/Dagster.
