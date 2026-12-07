#!/usr/bin/env bash
# Schritt 5. GPU-Instanz mit einer L4, Geheimnisse und Recht der Anwendung auf diese Instanz.
#
# Vor dem Anlegen prüft das Skript das Kontingent für L4 in der Region. Das Worker-Token
# kommt von der Web-Instanz und geht in den Secret Manager, ein Schlüssel für Modelle mit
# eingeschränktem Zugang nur, wenn HF_TOKEN in der Umgebung steht. Nach dem Anlegen fährt die
# Instanz hoch, lädt die Modelle auf ihren eigenen Datenträger und fährt nach dem Leerlauf
# wieder herunter. Ab dann startet die Anwendung sie bei Bedarf.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

abschnitt "Kontingent für NVIDIA L4 in $REGION"
kontingent=(gcloud compute regions describe "$REGION" --flatten=quotas
    --filter=quotas.metric=NVIDIA_L4_GPUS "--format=value(quotas.limit,quotas.usage)")
if ((trockenlauf)); then
    befehl "${kontingent[@]}"
    echo "# Abbruch, wenn Grenze minus Nutzung kleiner als 1 ist"
else
    read -r grenze nutzung < <("${kontingent[@]}")
    if ! awk -v g="${grenze:-0}" -v n="${nutzung:-0}" 'BEGIN { exit !(g - n >= 1) }'; then
        echo "Das Kontingent für NVIDIA_L4_GPUS in $REGION reicht nicht (Grenze ${grenze:-0}, genutzt ${nutzung:-0}). Eine Erhöhung lässt sich in der Konsole unter IAM und Verwaltung, Kontingente beantragen." >&2
        exit 3
    fi
    echo "Kontingent frei: $(awk -v g="$grenze" -v n="$nutzung" 'BEGIN { print g - n }')"
fi

abschnitt "Worker-Token von der Web-Instanz in den Secret Manager"
token_holen=(gcloud compute ssh "$WEB_INSTANZ" --zone="$ZONE" --tunnel-through-iap
    "--command=sudo docker compose -f /opt/feldblick/compose.yml -f /opt/feldblick/compose.gcp.yml exec -T app cat /geheim/worker_token")
token_ablegen=(gcloud secrets create feldblick-worker-token --replication-policy=user-managed
    "--locations=$REGION" --data-file=-)
if ((trockenlauf)); then
    echo "token=\"\$($(befehl "${token_holen[@]}"))\""
    echo "# Abbruch, wenn das Token leer ist. Besteht das Geheimnis schon, kommt eine neue Version dazu."
    echo "printf '%s' \"\$token\" | $(befehl "${token_ablegen[@]}")"
else
    # Das Token geht nur über die Standardeingabe weiter und erscheint in keiner Ausgabe.
    worker_token="$("${token_holen[@]}")" || {
        echo "Das Worker-Token ließ sich nicht von $WEB_INSTANZ holen. Läuft der Stapel aus Schritt 4? Danach Schritt 5 erneut starten." >&2
        exit 4
    }
    worker_token="${worker_token//[$'\r\n\t ']/}"
    if [[ -z "$worker_token" ]]; then
        echo "Die Web-Instanz $WEB_INSTANZ lieferte ein leeres Worker-Token. Danach Schritt 5 erneut starten." >&2
        exit 4
    fi
    if gcloud secrets describe feldblick-worker-token >/dev/null 2>&1; then
        printf '%s' "$worker_token" | gcloud secrets versions add feldblick-worker-token --data-file=-
    else
        printf '%s' "$worker_token" | "${token_ablegen[@]}"
    fi
    unset worker_token
fi
befehl gcloud secrets add-iam-policy-binding feldblick-worker-token \
    --member="serviceAccount:$konto_gpu" --role=roles/secretmanager.secretAccessor

abschnitt "Schlüssel für Modelle mit eingeschränktem Zugang, nur wenn HF_TOKEN gesetzt ist"
if ((trockenlauf)) || [[ -n "${HF_TOKEN:-}" ]]; then
    befehl_shell "printf '%s' \"\$HF_TOKEN\" | gcloud secrets create feldblick-hf-token --replication-policy=user-managed --locations=$REGION --data-file=-"
    befehl gcloud secrets add-iam-policy-binding feldblick-hf-token \
        --member="serviceAccount:$konto_gpu" --role=roles/secretmanager.secretAccessor
else
    echo "HF_TOKEN ist nicht gesetzt, DINOv3 bleibt aus."
fi

abschnitt "Datenträger für die Modelle, er bleibt beim Stopp der Instanz erhalten"
befehl gcloud compute disks create feldblick-modelle --zone="$ZONE" \
    --size="${MODELLE_DISK_GB}GB" --type=pd-balanced

abschnitt "GPU-Instanz ohne eingehende Verbindungen"
befehl gcloud compute instances create "$GPU_INSTANZ" --zone="$ZONE" \
    --machine-type="$GPU_MASCHINE" --maintenance-policy=TERMINATE \
    --image-family="$GPU_ABBILD_FAMILIE" --image-project=deeplearning-platform-release \
    --boot-disk-size="${GPU_DISK_GB}GB" --boot-disk-type=pd-balanced \
    --disk=name=feldblick-modelle,device-name=modelle,mode=rw,auto-delete=no \
    --subnet="feldblick-$REGION" --tags=feldblick-gpu \
    --service-account="$konto_gpu" --scopes=cloud-platform \
    --metadata="install-nvidia-driver=True,enable-oslogin=TRUE,feldblick-url=https://$DOMAIN,feldblick-registry=$registry,feldblick-leerlauf=$LEERLAUF_MINUTEN,feldblick-bevorzugt=${ANALYSE_BEVORZUGT_GPU:-bioclip-2.5-vith14}" \
    --metadata-from-file="startup-script=$gcp_ordner/gpu-start.sh,feldblick-instanz-start=$wurzel/deploy/gpu/instanz-start.sh"

abschnitt "Die Anwendung darf genau diese Instanz abfragen, starten und stoppen"
befehl gcloud compute instances add-iam-policy-binding "$GPU_INSTANZ" --zone="$ZONE" \
    --member="serviceAccount:$konto_app" --role="$rolle_gpu"
