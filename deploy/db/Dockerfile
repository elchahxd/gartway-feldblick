# Datenbank für Feldblick: PostgreSQL 16 mit PostGIS und pgvector.
# Das Grundabbild ist auf seinen Digest festgelegt. pgvector bleibt in der Reihe 0.8, weil das
# Paketarchiv von PostgreSQL ältere Fassungen derselben Reihe nicht aufbewahrt.
FROM postgis/postgis:18-3.7@sha256:50e0ff06abeb94b6722ec9b64ae06adea4271b0c7f200934b81be72a2d7a827a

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
