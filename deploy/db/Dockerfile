# Datenbank für Feldblick: PostgreSQL 16 mit PostGIS und pgvector.
# Das Grundabbild ist auf seinen Digest festgelegt. pgvector bleibt in der Reihe 0.8, weil das
# Paketarchiv von PostgreSQL ältere Fassungen derselben Reihe nicht aufbewahrt.
FROM postgis/postgis:18-3.6@sha256:4a43e3c3e5d55b9208240fc71db543b79c638766280c625a425bd0a2390989c4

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
