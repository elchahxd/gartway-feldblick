# Prüfumgebung für die End-to-End-Tests in Containern. Playwright mit Chromium, Python 3.12 und
# die Pakete des Arbeitsbereichs ohne die Bildmodelle. Die Tests laufen gegen den
# Entwicklungsbetrieb mit Analyse-Simulator, Sprachmodell-Simulator und Dienst-Attrappen, die
# Datenbank kommt aus compose.test.yml.
#
#   docker compose -f compose.test.yml run --rm --build e2e
#
# Hinter einem Proxy mit eigener Zertifizierungsstelle wird deren Zertifikat als
# Build-Geheimnis übergeben: --secret id=ca_bundle,src=/pfad/zur/ca.crt
FROM mcr.microsoft.com/playwright:v1.65.1-noble
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_FROZEN=1 \
    UV_NO_SYNC=1 \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    CI=1
WORKDIR /src
# Der Hauptweg liest am Ende einen Abzug der Datenbank mit psql und sucht darin Köderwerte.
RUN apt-get update && \
    apt-get install --yes --no-install-recommends postgresql-client && \
    rm -rf /var/lib/apt/lists/*
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca_bundle; fi && \
    npm install --global pnpm@10.28.0
COPY pyproject.toml uv.lock ./
COPY app/pyproject.toml app/pyproject.toml
COPY protokoll/pyproject.toml protokoll/pyproject.toml
COPY analyse/pyproject.toml analyse/pyproject.toml
COPY tools/analyse-simulator/pyproject.toml tools/analyse-simulator/pyproject.toml
COPY tools/dienst-attrappen/pyproject.toml tools/dienst-attrappen/pyproject.toml
COPY tools/llm-simulator/pyproject.toml tools/llm-simulator/pyproject.toml
# Nur Anwendung, Simulatoren und Attrappen. PyTorch und die Bildmodelle braucht der Test nicht.
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi && \
    uv sync --no-dev --no-install-workspace --package feldblick --package feldblick-analyse-simulator \
      --package feldblick-llm-simulator --package feldblick-dienst-attrappen
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY web/package.json web/package.json
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca_bundle; fi && \
    pnpm install --frozen-lockfile --filter web
COPY . .
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi && \
    uv sync --no-dev --package feldblick --package feldblick-analyse-simulator \
      --package feldblick-llm-simulator --package feldblick-dienst-attrappen && \
    pnpm build && chown -R pwuser:pwuser /src /opt/venv
ENV PATH=/opt/venv/bin:$PATH
USER pwuser
CMD ["pnpm", "e2e", "--trace", "off"]
