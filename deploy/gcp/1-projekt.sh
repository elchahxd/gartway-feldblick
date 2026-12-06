#!/usr/bin/env bash
# Schritt 1. Schnittstellen einschalten, Netz ohne offene Standardregeln, Artifact Registry.
#
#   deploy/gcp/1-projekt.sh                 Trockenlauf, gibt die Befehle aus
#   deploy/gcp/1-projekt.sh --ausfuehren    führt sie aus
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

abschnitt "Projekt wählen und Schnittstellen einschalten"
befehl gcloud config set project "$PROJEKT"
befehl gcloud services enable compute.googleapis.com artifactregistry.googleapis.com \
    secretmanager.googleapis.com iam.googleapis.com billingbudgets.googleapis.com \
    cloudresourcemanager.googleapis.com

abschnitt "Eigenes Netz ohne die offenen Standardregeln des Netzes default"
befehl gcloud compute networks create feldblick --subnet-mode=custom
befehl gcloud compute networks subnets create feldblick-"$REGION" --network=feldblick \
    --region="$REGION" --range=10.20.0.0/24

abschnitt "Firewall. Web nur 80 und 443, SSH nur über Identity-Aware Proxy, GPU ohne eingehende Verbindungen"
befehl gcloud compute firewall-rules create feldblick-web --network=feldblick \
    --direction=INGRESS --action=ALLOW --rules=tcp:80,tcp:443 \
    --source-ranges=0.0.0.0/0 --target-tags=feldblick-web
befehl gcloud compute firewall-rules create feldblick-ssh-iap --network=feldblick \
    --direction=INGRESS --action=ALLOW --rules=tcp:22 \
    --source-ranges=35.235.240.0/20 --target-tags=feldblick-web,feldblick-gpu

abschnitt "Artifact Registry für die Abbilder"
befehl gcloud artifacts repositories create "$REPOSITORY" --repository-format=docker \
    --location="$REGION" --description="Abbilder von Feldblick"
