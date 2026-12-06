import { useQuery } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { api } from "../api/client";
import { Abzeichen, Knopf } from "../components/Grundbausteine";
import { FehlerZustand } from "../components/Zustaende";
import { useSprache } from "../i18n";

export interface Bildbeschreibung {
  beleg_id: string;
  de: string;
  en: string;
  modell: string | null;
  revision: string | null;
  prompt_version: string | null;
  erstellt: string;
  automatisch: boolean;
  geprueft: boolean;
}

/* Kurze Beschreibung des Fotos durch ein Bild-Sprach-Modell. Die Analyse läuft nur auf Wunsch.
   Ohne Beschreibung bleibt der Abschnitt deshalb weg, statt einen leeren Zustand zu zeigen. */
export function BildbeschreibungAbschnitt({
  fotoId,
  belegZeigen,
}: {
  fotoId: string;
  belegZeigen: (id: string) => void;
}) {
  const { t, sprache, datum } = useSprache();
  const abfrage = useQuery({
    queryKey: ["bildbeschreibung", fotoId],
    queryFn: () =>
      api<Bildbeschreibung | null>(`/api/v1/photos/${fotoId}/image-description`),
  });
  const beschreibung = abfrage.data;
  if (abfrage.isPending || (!abfrage.isError && !beschreibung)) return null;
  return (
    <section className="ergebnis-abschnitt" data-abschnitt="bildbeschreibung">
      <div className="ergebnis-kopf">
        <h2 id="uebersicht-bildbeschreibung">{t("bildbeschreibung.titel")}</h2>
        <span className="abzeichen-reihe">
          <Abzeichen art="automatisch">{t("ergebnis.automatisch")}</Abzeichen>
          <Abzeichen art="unsicher">{t("bildbeschreibung.ungeprueft")}</Abzeichen>
        </span>
      </div>
      {abfrage.isError || !beschreibung ? (
        <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
      ) : (
        <>
          <blockquote className="bildbeschreibung" lang={sprache}>
            {sprache === "en" ? beschreibung.en : beschreibung.de}
          </blockquote>
          <div className="bildbeschreibung-fuss">
            <p className="ergebnis-fein">
              {t("bildbeschreibung.herkunft", {
                modell: beschreibung.modell ?? t("allgemein.unbekannt"),
                datum: datum(beschreibung.erstellt),
              })}
            </p>
            <Knopf
              art="leise"
              groesse="klein"
              symbol={<FileText aria-hidden="true" />}
              onClick={() => belegZeigen(beschreibung.beleg_id)}
            >
              {t("belege.oeffnen")}
            </Knopf>
          </div>
        </>
      )}
    </section>
  );
}
