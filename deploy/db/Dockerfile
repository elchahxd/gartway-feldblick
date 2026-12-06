# Datenbank für Feldblick: PostgreSQL 16 mit PostGIS und pgvector.
# Das Grundabbild ist auf seinen Digest festgelegt. pgvector bleibt in der Reihe 0.8, weil das
# Paketarchiv von PostgreSQL ältere Fassungen derselben Reihe nicht aufbewahrt.
FROM postgis/postgis:16-3.6@sha256:d07ce3f06f657b6516c7511412232e97174d7e9dcf4c9fe520109b682b44a201

RUN apt-get update \
    && apt-get install -y --no-install-recommends "postgresql-16-pgvector=0.8.*" \
    && rm -rf /var/lib/apt/lists/*

COPY --chmod=0644 init/ /docker-entrypoint-initdb.d/

# Der Server läuft als Nutzer postgres. Das Datenverzeichnis im Abbild gehört ihm, ein neues
# Volume übernimmt diese Rechte.
USER postgres

ARG VERSION=0.1.0
ARG COMMIT=unbekannt
LABEL org.opencontainers.image.title="feldblick-db" \
      org.opencontainers.image.description="PostgreSQL 16 mit PostGIS und pgvector für Feldblick" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}"
