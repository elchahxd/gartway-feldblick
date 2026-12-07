# Datenbank für Feldblick: PostgreSQL 16 mit PostGIS und pgvector.
# Das Grundabbild ist auf seinen Digest festgelegt. pgvector bleibt in der Reihe 0.8, weil das
# Paketarchiv von PostgreSQL ältere Fassungen derselben Reihe nicht aufbewahrt.
FROM postgis/postgis:16-3.7@sha256:81a9ca54f7679a22e18d5098f2bd87ff9985c2a67ac71630d2a2fa1ca1bf0e68

RUN apt-get update \
    && apt-get install -y --no-install-recommends "postgresql-16-pgvector=0.8.*" \
    && rm -rf /var/lib/apt/lists/*

COPY --chmod=0644 init/ /docker-entrypoint-initdb.d/

# Der Server läuft als Nutzer postgres. Das Datenverzeichnis im Abbild gehört ihm, ein neues
# Volume übernimmt diese Rechte.
USER postgres

ARG VERSION=0.1.1
ARG COMMIT=unbekannt
LABEL org.opencontainers.image.title="feldblick-db" \
      org.opencontainers.image.description="PostgreSQL 16 mit PostGIS und pgvector für Feldblick" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}"
