import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ScanSearch } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import { Auswahl, Knopf, Meldung } from "../components/Grundbausteine";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import type { Projekt } from "../pages/Projekte";
import { GEMESSENE_GRUPPE, type Kandidatenliste, type ListenWahl, type Markierung } from "./typen";

// Wert der Auswahl, mit dem die Bildzuordnung die Liste wählt.
const AUTOMATISCH = "";

/*
 * Kandidatenliste einer Artbestimmung mit dem Grund ihrer Wahl. Für Artengruppen ohne Prüfsatz
 * sagt ein Hinweis, dass ihre Werte nicht kalibriert und nicht gemessen sind.
 */
export function Listenwahl({ wahl }: { wahl: ListenWahl | null }) {
  const { t } = useSprache();
  if (!wahl?.name) return null;
  const motiv = wahl.subject ? t(`artengruppe.motiv.${wahl.subject}` as Schluessel) : "";
  const grund =
    wahl.reason === "standard" && wahl.not_loaded
      ? t("artengruppe.grund.nichtGeladen", { liste: wahl.not_loaded })
      : t(`artengruppe.grund.${wahl.reason ?? "standard"}` as Schluessel, { motiv });
  return (
    <>
      <p className="ergebnis-fein" data-liste={wahl.slug ?? undefined}>
        {t("artengruppe.liste", { name: wahl.name, grund })}
      </p>
      {wahl.group !== GEMESSENE_GRUPPE && <Meldung art="hinweis">{t("artengruppe.nichtGemessen")}</Meldung>}
    </>
  );
}

/* Knopf in der Liste der Markierungen, der den Rahmen als Ausschnitt bestimmt. */
export function MarkierungBestimmen({
  markierung,
  name,
  laeuft,
  bestimmen,
}: {
  markierung: Markierung;
  name: string;
  laeuft: boolean;
  bestimmen: (m: Markierung) => void;
}) {
  const { t } = useSprache();
  return (
    <Knopf
      art="leise"
      groesse="klein"
      nurSymbol
      laedt={laeuft}
      symbol={<ScanSearch aria-hidden="true" />}
      onClick={() => bestimmen(markierung)}
      title={t("artengruppe.bestimmen")}
    >
      {t("artengruppe.bestimmenFuer", { objekt: name })}
    </Knopf>
  );
}

/* Kandidatenliste eines Projekts. Ohne Festlegung wählt die Bildzuordnung je Foto. */
export function ProjektListe({ projekt, darfAendern }: { projekt: Projekt; darfAendern: boolean }) {
  const { t, zahl, sprache } = useSprache();
  const client = useQueryClient();
  const [wahl, setzeWahl] = useState<string | null>(null);
  const listen = useQuery({
    queryKey: ["kandidatenlisten"],
    queryFn: () => api<Kandidatenliste[]>("/api/v1/candidate-lists"),
    staleTime: 300_000,
  });
  const speichern = useMutation({
    mutationFn: (slug: string | null) =>
      api<{ project: Projekt }>(`/api/v1/projects/${projekt.id}`, { methode: "PATCH", body: { candidate_list: slug } }),
    onSuccess: (antwort) => {
      client.setQueryData(["projekt", projekt.id], antwort.project);
      setzeWahl(null);
    },
  });
  if (listen.isPending) return <Skelett zeilen={3} hoehe={20} />;
  if (listen.isError) return <FehlerZustand fehler={listen.error} erneut={() => void listen.refetch()} />;
  const aktuell = wahl ?? projekt.candidate_list ?? AUTOMATISCH;
  const senden = (e: FormEvent) => {
    e.preventDefault();
    speichern.mutate(aktuell === AUTOMATISCH ? null : aktuell);
  };
  const optionen = [
    { wert: AUTOMATISCH, text: t("artengruppe.automatisch") },
    ...listen.data.map((l) => ({
      wert: l.slug,
      text: t("artengruppe.option", { name: l.name, anzahl: zahl(l.size) }),
    })),
  ];
  return (
    <form className="stapel" onSubmit={senden}>
      <p className="ergebnis-fein">{t("artengruppe.projektText")}</p>
      <div className="reihe-formular">
        <Auswahl
          beschriftung={t("artengruppe.projektListe")}
          optionen={optionen}
          value={aktuell}
          onChange={(e) => setzeWahl(e.target.value)}
          disabled={!darfAendern}
        />
        {darfAendern && (
          <Knopf type="submit" laedt={speichern.isPending} disabled={aktuell === (projekt.candidate_list ?? AUTOMATISCH)}>
            {t("artengruppe.speichern")}
          </Knopf>
        )}
      </div>
      {speichern.isError && <Meldung art="fehler">{fehlerText(speichern.error, sprache, t("fehler.unbekannt"))}</Meldung>}
      {speichern.isSuccess && <Meldung art="erfolg">{t("artengruppe.gespeichert")}</Meldung>}
      {aktuell !== AUTOMATISCH && listen.data.find((l) => l.slug === aktuell)?.group !== GEMESSENE_GRUPPE && (
        <Meldung art="hinweis">{t("artengruppe.nichtGemessen")}</Meldung>
      )}
    </form>
  );
}
