#!/usr/bin/env bash
# Schritt 2. Dienstkonten mit den kleinsten nötigen Rechten.
#
# feldblick-app läuft auf der Web-Instanz. Es darf Abbilder lesen und über die eigene Rolle
# feldblickGpuSteuerung genau eine Instanz abfragen, starten und stoppen. Die Bindung an die
# GPU-Instanz selbst setzt 5-gpu-instanz.sh, wenn die Instanz existiert.
#
# feldblick-gpu läuft auf der GPU-Instanz. Es darf Abbilder lesen und die Geheimnisse
# feldblick-worker-token und feldblick-hf-token lesen, sonst nichts.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

abschnitt "Eigene Rolle nur für Abfrage, Start und Stopp einer Instanz"
befehl gcloud iam roles create feldblickGpuSteuerung --project="$PROJEKT" \
    --title="Feldblick GPU-Steuerung" \
    --description="Abfrage, Start und Stopp der GPU-Instanz" \
    --permissions=compute.instances.get,compute.instances.start,compute.instances.stop \
    --stage=GA

abschnitt "Dienstkonten"
befehl gcloud iam service-accounts create feldblick-app --display-name="Feldblick Anwendung"
befehl gcloud iam service-accounts create feldblick-gpu --display-name="Feldblick GPU-Worker"

abschnitt "Lesen der Abbilder für beide Konten, nur im eigenen Repository"
for konto in "$konto_app" "$konto_gpu"; do
    befehl gcloud artifacts repositories add-iam-policy-binding "$REPOSITORY" \
        --location="$REGION" --member="serviceAccount:$konto" \
        --role=roles/artifactregistry.reader
done
