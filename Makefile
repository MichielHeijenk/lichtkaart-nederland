# Lichtkaart Veluwe: pipeline for Linux/macOS (and CI).
# On Windows without make, use the PowerShell commands in CLAUDE.md / BOUWGIDS.md.
#
#   make all     -> start PostGIS, ingest, analyse, validate, export
#   make serve   -> http://localhost:8000

# Settings come from .env (copy .env.example). No comments after values in .env!
ifneq (,$(wildcard .env))
include .env
export
endif

PYTHON ?= python
PSQL   := docker compose exec -T db psql -v ON_ERROR_STOP=1 -U $(POSTGRES_USER) -d $(POSTGRES_DB)

# Grid derived from centre, radius and cell size, so it always matches .env
XMIN := $(shell echo $$(( $(CENTER_X) - $(RADIUS_M) )))
YMIN := $(shell echo $$(( $(CENTER_Y) - $(RADIUS_M) )))
NX   := $(shell echo $$(( 2 * $(RADIUS_M) / $(CELL_M) )))
NY   := $(NX)

SQL_VARS := -v xmin=$(XMIN) -v ymin=$(YMIN) -v cell=$(CELL_M) -v nx=$(NX) -v ny=$(NY) \
            -v home_x=$(HOME_X) -v home_y=$(HOME_Y) -v radius=$(RADIUS_M)

ANALYSIS_SQL := 02_cells 03_features 04_score 05_top_spots

.PHONY: all up down psql init ingest falchi blackmarble osm natura2000 \
        sql validate horizon names export rescore serve test clean-db

all: up init ingest sql validate horizon export

# --- Database --------------------------------------------------------------

up:
	docker compose up -d --wait

down:
	docker compose down

psql:
	docker compose exec db psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)

init: up
	$(PSQL) -f /sql/00_setup.sql
	$(PSQL) $(SQL_VARS) -f /sql/01_grid.sql

# Removes the database volume: everything has to be ingested again
clean-db:
	docker compose down -v

# --- Ingest (sources -> PostGIS) -------------------------------------------

ingest: falchi blackmarble osm natura2000

falchi:
	$(PYTHON) -m ingest.falchi

blackmarble:
	$(PYTHON) -m ingest.blackmarble

osm:
	$(PYTHON) -m ingest.osm

natura2000:
	$(PYTHON) -m ingest.natura2000

# --- Analysis --------------------------------------------------------------

sql:
	@for f in $(ANALYSIS_SQL); do \
		echo "== $$f"; \
		$(PSQL) $(SQL_VARS) -f /sql/$$f.sql || exit 1; \
	done

validate:
	$(PSQL) $(SQL_VARS) -f /sql/06_validation.sql

# Horizon (AHN4) and place names for the candidates, then final ranking
horizon:
	$(PYTHON) -m analysis.horizon
	$(PYTHON) -m analysis.names
	$(PSQL) -f /sql/07_horizon.sql

# After changing score_weights: rebuild scores and candidates (keeps the weights),
# redo horizon/names for possibly new candidates (cached), export again
rescore: sql horizon export

# --- Output ----------------------------------------------------------------

export:
	$(PYTHON) -m export.export_geojson

serve:
	$(PYTHON) -m http.server 8000 -d map

test:
	$(PYTHON) -m pytest
