# Command-line GIS tools that are awkward to install on Windows:
#   osmium      filter and convert the OpenStreetMap extract (ingest/osm.py)
#   tippecanoe  build vector tiles (PMTiles) for the web map (export/tiles.py)
#
# Build once:  docker build -t lichtkaart-tools tools
# The Python scripts call it with `docker run --rm -v <data dir>:/data lichtkaart-tools ...`
FROM debian:bookworm-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates git libsqlite3-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch 2.79.0 https://github.com/felt/tippecanoe.git /src/tippecanoe \
    && make -C /src/tippecanoe -j"$(nproc)" \
    && make -C /src/tippecanoe install

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        osmium-tool libsqlite3-0 zlib1g \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /usr/local/bin/tippecanoe /usr/local/bin/tile-join /usr/local/bin/
WORKDIR /data
