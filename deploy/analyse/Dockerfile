# Analyse-Worker von Feldblick.
#
#   docker build -f deploy/analyse/Dockerfile -t feldblick-analyse:cpu .
#   docker build -f deploy/analyse/Dockerfile --build-arg VARIANTE=cu128 -t feldblick-analyse:gpu .
#
# VARIANTE=cpu nutzt PyTorch für die CPU aus dem Lockfile. Jede andere Variante ersetzt
# PyTorch und torchvision durch die CUDA-Fassung derselben Version. Modellgewichte gehören
# nicht ins Abbild, sie liegen im Volume /modelle und werden beim Start gegen
# deploy/modelle.lock geprüft. Der Befehl `laden` statt `worker` lädt fehlende Gewichte.
#
# Hinter einem Proxy mit eigener Zertifizierungsstelle wird deren Zertifikat als
# Build-Geheimnis übergeben: --secret id=ca_bundle,src=/pfad/zur/ca.crt
ARG PYTHON=python:3.12-slim-trixie

FROM ${PYTHON} AS bau
ARG VARIANTE=cpu
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /src
COPY pyproject.toml uv.lock ./
COPY app/pyproject.toml app/pyproject.toml
COPY protokoll/pyproject.toml protokoll/pyproject.toml
COPY analyse/pyproject.toml analyse/pyproject.toml
COPY tools/analyse-simulator/pyproject.toml tools/analyse-simulator/pyproject.toml
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi && \
    uv sync --frozen --no-dev --package feldblick-analyse --no-install-workspace
COPY protokoll/src protokoll/src
COPY analyse/src analyse/src
# Ein Quellstand unter `umask 077` soll keine Dateimodi ins Abbild tragen, die Nutzer 10001 aussperren.
RUN chmod -R a+rX /src/protokoll /src/analyse
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi && \
    uv sync --frozen --no-dev --package feldblick-analyse --no-editable
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi && \
    if [ "$VARIANTE" != "cpu" ]; then \
      version="$(.venv/bin/python -c 'import torch; print(torch.__version__.split("+")[0])')" && \
      vision="$(.venv/bin/python -c 'import torchvision; print(torchvision.__version__.split("+")[0])')" && \
      uv pip install --python .venv/bin/python --reinstall --no-deps \
        --index-url "https://download.pytorch.org/whl/$VARIANTE" \
        "torch==$version" "torchvision==$vision"; \
    fi

FROM ${PYTHON}
ARG VARIANTE=cpu
ARG VERSION=0.1.2
ARG COMMIT=unbekannt
LABEL org.opencontainers.image.title="feldblick-analyse" \
      org.opencontainers.image.description="Analyse-Worker von Feldblick, Variante ${VARIANTE}" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}"
RUN useradd --create-home --uid 10001 feldblick \
    && mkdir /modelle /zwischenspeicher /app /app/deploy \
    && chown feldblick /modelle /zwischenspeicher
COPY --from=bau /src/.venv /app/.venv
# Fester Modus, damit ein Quellstand mit `umask 077` kein unlesbares Abbild ergibt. Das Verzeichnis
# legt der Schritt davor an, sonst bekäme es von `--chmod` denselben Modus ohne Ausführrecht.
COPY --chmod=0644 deploy/modelle.lock /app/deploy/modelle.lock
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    MODELLE_VERZEICHNIS=/modelle \
    MODELLE_SPERRE=/app/deploy/modelle.lock \
    HF_HUB_OFFLINE=1 \
    XDG_CACHE_HOME=/tmp/cache \
    ANALYSE_ZWISCHENSPEICHER=/zwischenspeicher
USER feldblick
# Im Zwischenspeicher liegen die Textmerkmale der Kandidatenlisten. Das Dateisystem des
# Containers ist schreibgeschützt, ohne eingebundenes Volume legt Docker ein anonymes an.
VOLUME ["/modelle", "/zwischenspeicher"]
ENTRYPOINT ["python", "-m", "feldblick_analyse"]
CMD ["worker"]
