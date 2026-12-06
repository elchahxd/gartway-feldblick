#!/usr/bin/env bash
# Schritt 3. Abbilder bauen und in die Artifact Registry schieben.
#
# Baut aus dem Wurzelverzeichnis des Repositorys feldblick-app, feldblick-db und den
# Analyse-Worker für CPU und CUDA. Version und Commit stehen als Label in jedem Abbild.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

commit="$(git -C "$wurzel" rev-parse --short HEAD 2>/dev/null || echo unbekannt)"

abschnitt "Anmeldung von Docker an der Artifact Registry"
befehl gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet

abschnitt "Bauen"
befehl docker build --file "$wurzel/deploy/app/Dockerfile" \
    --build-arg VERSION="$VERSION" --build-arg COMMIT="$commit" \
    --tag "$registry/feldblick-app:$VERSION" "$wurzel"
befehl docker build --build-arg VERSION="$VERSION" --build-arg COMMIT="$commit" \
    --tag "$registry/feldblick-db:16-$VERSION" "$wurzel/deploy/db"
befehl docker build --file "$wurzel/deploy/analyse/Dockerfile" \
    --build-arg VARIANTE=cpu --build-arg VERSION="$VERSION" --build-arg COMMIT="$commit" \
    --tag "$registry/feldblick-analyse:$VERSION-cpu" "$wurzel"
# Die GPU-Instanz holt beim Start das Abbild mit dem Tag gpu, die Version steht als zweiter Tag
# daneben, damit ein Rückfall auf die vorige Version möglich bleibt.
befehl docker build --file "$wurzel/deploy/analyse/Dockerfile" \
    --build-arg VARIANTE=cu128 --build-arg VERSION="$VERSION" --build-arg COMMIT="$commit" \
    --tag "$registry/feldblick-analyse:$VERSION-gpu" --tag "$registry/feldblick-analyse:gpu" "$wurzel"

abschnitt "Hochladen"
for abbild in "feldblick-app:$VERSION" "feldblick-db:16-$VERSION" "feldblick-analyse:$VERSION-cpu" \
    "feldblick-analyse:$VERSION-gpu" feldblick-analyse:gpu; do
    befehl docker push "$registry/$abbild"
done
