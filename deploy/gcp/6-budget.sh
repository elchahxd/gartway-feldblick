#!/usr/bin/env bash
# Schritt 6. Budgetwarnung der Abrechnung als zweite Sicherung.
#
# Die erste Sicherung ist die GPU-Steuerung der Anwendung. Sie startet die GPU nicht mehr, wenn
# die geschätzten Kosten des Monats GPU_BUDGET_EUR_MONTH erreichen. Die Budgetwarnung hier
# zählt die tatsächlich abgerechneten Kosten des ganzen Projekts und schreibt bei 50, 90 und
# 100 Prozent an die Abrechnungsverantwortlichen. Sie hält nichts an.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

abschnitt "Budget für das Projekt $PROJEKT"
befehl gcloud billing budgets create --billing-account="$ABRECHNUNGSKONTO" \
    --display-name="Feldblick $PROJEKT" --budget-amount="${BUDGET_EUR}EUR" \
    --filter-projects="projects/$PROJEKT" \
    --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0
