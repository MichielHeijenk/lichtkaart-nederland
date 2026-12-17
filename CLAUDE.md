# CLAUDE.md: Lichtkaart Veluwe

Context voor Claude Code. Lees dit eerst; de README beschrijft het project voor buitenstaanders,
BOUWGIDS.md is de leerroute voor Michiel.

## Wat dit is

Geo-portfolioproject van Michiel (data engineer, Apeldoorn, zoekt een baan met geo-focus).
Doel: de donkerste, bereikbare plekken rond Apeldoorn vinden voor astrofotografie met een Seestar S50.
Pipeline: **Python → PostGIS (Docker) → SQL → GeoJSON → MapLibre-kaart → GitHub Pages**.

**Werkwijze:** Michiel wil het project begrijpen en zelf kunnen nabouwen. Leg bij wijzigingen kort uit
*waarom*, niet alleen *wat*. Vraag of hij iets zelf wil proberen voordat je grote stukken schrijft.
Communiceer in het Nederlands; code, commentaar en commit-messages in het Engels.

## Omgeving (Windows)

- Windows 10/11 Pro, **PowerShell**. Projectmap: `G:\BEWAREN\Astronomie\lichtkaart-veluwe`.
- **Python 3.13** in `.venv` (activeren: `.\.venv\Scripts\Activate.ps1`; execution policy staat op RemoteSigned).
- **Docker Desktop** geïnstalleerd op `E:\Docker`, data in `E:\DockerData`. C: is een kleine SSD (128 GB): zet nooit grote data op C:.
- **Geen `make`** op deze machine. De Makefile is er voor Linux/macOS en CI; gebruik op Windows de PowerShell-commando's hieronder.
- `.env` (niet in git) is gekopieerd van `.env.example`. HORIZON_*-waarden ontbreken mogelijk in `.env`; de code heeft defaults.

PowerShell-hulpjes (per sessie opnieuw definiëren):
```powershell
function psqlk { docker compose exec -T db psql -v ON_ERROR_STOP=1 -U lichtkaart -d lichtkaart @args }
$vars = "-v","xmin=154800","-v","ymin=429200","-v","cell=500","-v","nx=160","-v","ny=160","-v","home_x=194800","-v","home_y=469200","-v","radius=40000"
```
`$vars` hoort bij de defaults in `.env` (middelpunt 194800/469200, straal 40 km, cellen 500 m). Pas mee aan als `.env` verandert.
Let op: in PowerShell een array niet slicen om commando's samen te stellen (daar ging het eerder mis); gebruik de functie.

## Volledige pipeline (volgorde)

```powershell
docker compose up -d --wait
psqlk -f /sql/00_setup.sql
psqlk @vars -f /sql/01_grid.sql
python -m ingest.falchi           # data/raw/World_Atlas_2015.tif (aanwezig)
python -m ingest.blackmarble      # nog geen bestand -> lege tabel (factor neutraal)
python -m ingest.osm              # traag (Overpass), cache in ./cache
python -m ingest.natura2000
foreach ($f in "02_cells","03_features","04_score","05_top_spots","06_validation") { psqlk @vars -f "/sql/$f.sql"; if ($LASTEXITCODE) { break } }
python -m analysis.horizon        # AHN4 via PDOK WCS, cache in data/ahn_cache
python -m analysis.names          # PDOK Locatieserver reverse, cache in data/geocode_cache.json
psqlk -f /sql/07_horizon.sql
python -m export.export_geojson
python -m http.server 8000 -d map # http://localhost:8000
python -m pytest                  # 16 tests, alleen numpy nodig
```

## Architectuur en conventies

- **CRS:** alles in RD New (EPSG:28992), meters. Pas bij export naar EPSG:4326.
- **Grid-conventie (belangrijk):** rasterrij 0 = noordrand; in SQL telt `j` vanaf de zuidrand. `Grid.ij_from_rowcol()` in `lichtkaart/config.py` vertaalt. Getest in `tests/test_grid.py`.
- **SQL-bestanden zijn idempotent** (DROP ... IF EXISTS / CREATE) en genummerd. Psql-variabelen (`:xmin` enz.) komen uit `$vars`.
- **Gewichten** staan in tabel `score_weights` (darkness 0.45, local_dark 0.15, access 0.15, open 0.15, nearby 0.10, horizon 0.25). Aanpassen met UPDATE, dan materialized views verversen.
- **Rekenkern zonder GDAL:** `lichtkaart/horizon.py`, `lichtkaart/units.py` en `lichtkaart/naming.py` gebruiken alleen numpy/stdlib, zodat tests in CI draaien. Houd dat zo.
- **Mappen:** `ingest/` (bronnen → PostGIS), `analysis/` (horizon, namen), `sql/` (analyse), `export/` (→ `map/data/`), `map/` (statische site, geen build-stap).

## Belangrijke tabellen/views

`grid` → `cells` (Falchi + Black Marble, SQM) → `cell_features` (parkeerplaats via KNN, open/bos-aandeel, Natura 2000, afstand huis)
→ `cell_scores` (mat. view, score 0–1) → `spot_candidates` (60 kandidaten, beste cel per blok van 3×3 km, waarnemer = dichtstbijzijnde openbare parkeerplaats)
→ `horizon_summary`/`horizon_profile` + `spot_names` → `top_spots_final` (herrangschikt met horizon). `validation`: model vs. RIVM Radio Kootwijk.

## Keuzes en bekende eigenaardigheden

- **Waarneemplek = parkeerplaats**, omdat veel natuurgebied 's nachts dicht is. Toegangsregels (Hoge Veluwe, Kroondomein, militair terrein) zijn nog NIET uitgesloten; Michiel vond dat voor nu oké.
- **Natuurlijke achtergrond** 0.174 mcd/m² (Falchi 2016) wordt opgeteld bij Falchi-waarden. SQM = −2.5·log10(L/1.08e8).
- **Validatie:** model 20.91 vs. gemeten 20.69 mag/arcsec² (ratio 0.82): goed, meting bevat bewolkte nachten.
- **Top-spots liggen dicht bij elkaar** (Bortle ~4 overal); afstand en open terrein bepalen de volgorde. `open_frac` is gemiddeld hoog (akkers tellen als open).
- **AHN-nodata** is een enorm float-getal: filteren (>1000 of <−100 → NaN).
- **PostgreSQL `round(x, n)`** werkt alleen op `numeric`: altijd `::numeric` casten (eerder bug in export).
- **Privacy:** `HOME_X/HOME_Y` staan op het centrum van Apeldoorn. Zet geen echt huisadres in gecommitte bestanden; de kaart bevat alleen afstanden.
- **Kaart:** afstandsslider (hemelsbreed vanaf centrum) toont de 10 beste plekken binnen X km; popups hebben een polair horizondiagram.
- **Reistijd (client-side, in `map/app.js`):** bezoeker typt een adres → PDOK Locatieserver `/free` → OSRM `table` (FOSSGIS, `routing.openstreetmap.de/routed-car`, géén API-sleutel) → 1×60 matrix. Slider schakelt dan naar minuten; rastercellen worden in die modus niet gefilterd. Laatste adres alleen in de localStorage van de bezoeker. Bewust gekozen boven openrouteservice: een sleutel zou in de openbare site staan. Geen Python/SQL-stap nodig.

## Licenties

Code MIT. Falchi CC BY-NC 4.0 (niet-commercieel, naamsvermelding). OSM ODbL. PDOK-data (Natura 2000, AHN, BRT) open. Ruwe data niet committen (`data/raw`, caches staan in `.gitignore`).

## Volgende stappen (gekozen door Michiel)

1. ~~Reistijd~~: gedaan (2026-12-17), zie "Reistijd" hierboven. Eventueel later: isochronen-laag (vergt ORS of Valhalla).
2. Daarna mogelijk: nachtplanner (Open-Meteo bewolking + maanfase, client-side), toegangsbeperkingen uitsluiten, Black Marble meerdere jaren, orchestratie met Prefect/Dagster, beste waarneempunt binnen 100 m van de parkeerplaats.
3. ~~Git/GitHub/Pages~~: gedaan. Repo `MichielHeijenk/lichtkaart-veluwe` (openbaar), live op https://michielheijenk.github.io/lichtkaart-veluwe/. Elke push naar `main` draait tests en publiceert `map/` (`.github/workflows/pages.yml`).
