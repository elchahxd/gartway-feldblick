import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { api } from "../api/client";
import type { Deckungsklasse } from "../begutachtung/typen";
import { Auswahl, Knopf, Meldung, Textbereich } from "../components/Grundbausteine";
import { fehlerText, LeerZustand } from "../components/Zustaende";
import { useSprache } from "../i18n";
import type { Struktur } from "./typen";

/* Fachleute benennen Cluster mit einer Deckungsklasse, in der Begutachtung und in der Fotoansicht. */

export function useDeckungsklassen() {
  return useQuery({
    queryKey: ["deckungsklassen"],
    queryFn: () => api<Deckungsklasse[]>("/api/v1/cover-classes"),
    staleTime: Infinity,
  });
}

/* Anzeigename eines Clusters: Deckungsklasse, wissenschaftlicher Name oder die Nummer. */
export function useClustername() {
  const { t, sprache } = useSprache();
  const deckung = useDeckungsklassen();
  return useCallback(
    (c: Struktur["clusters"][number]) => {
      if (c.label === null) return t("struktur.clusterNr", { nummer: c.index + 1 });
      if (c.label_taxon_id !== null) return c.label;
      return deckung.data?.find((k) => k.key === c.label)?.label[sprache] ?? c.label;
    },
    [deckung.data, sprache, t],
  );
}
export function Clusterbenennung({ struktur, klassen }: { struktur: Struktur | undefined; klassen: Deckungsklasse[] }) {
  const { t, prozent, sprache } = useSprache();
  const client = useQueryClient();
  const [namen, setzeNamen] = useState<Record<number, string>>({});
  const [kommentar, setzeKommentar] = useState("");
  const benennen = useMutation({
    mutationFn: ({ index, klasse }: { index: number; klasse: string }) =>
      api(`/api/v1/structure/${struktur?.id}/clusters/${index}`, {
        methode: "PUT",
        body: { cover_class: klasse || null, comment: kommentar },
      }),
    onSuccess: () => {
      setzeKommentar("");
      void client.invalidateQueries({ queryKey: ["foto"] });
    },
  });
  if (!struktur) return <LeerZustand titel={t("fall.keineStruktur")} text={t("fall.keineStrukturText")} />;
  const name = (schluessel: string | null) =>
    klassen.find((k) => k.key === schluessel)?.label[sprache] ?? schluessel ?? t("fall.unbenannt");
  return (
    <div className="stapel">
      <p className="leise">{t("fall.clusterHilfe")}</p>
      <ul className="cluster-benennung">
        {struktur.clusters.map((c) => {
          const wert = namen[c.index] ?? (klassen.some((k) => k.key === c.label) ? (c.label as string) : "");
          return (
            <li key={c.index}>
              <span className="cluster-farbe" style={{ background: c.color }} aria-hidden="true" />
              <span className="cluster-titel">
                {t("struktur.clusterNr", { nummer: c.index + 1 })} <span className="leise">{prozent(c.area_fraction)}</span>
                <span className="leise"> · {name(c.label)}</span>
              </span>
              <Auswahl
                beschriftung={t("fall.clusterName", { nummer: c.index + 1 })}
                value={wert}
                onChange={(e) => setzeNamen((alt) => ({ ...alt, [c.index]: e.target.value }))}
                optionen={[{ wert: "", text: t("fall.ohneBenennung") }, ...klassen.map((k) => ({ wert: k.key, text: k.label[sprache] }))]}
              />
              <Knopf
                groesse="klein"
                laedt={benennen.isPending && benennen.variables?.index === c.index}
                onClick={() => benennen.mutate({ index: c.index, klasse: wert })}
              >
                {t("fall.benennen")}
              </Knopf>
            </li>
          );
        })}
      </ul>
      <Textbereich beschriftung={t("fall.kommentar")} rows={2} value={kommentar} onChange={(e) => setzeKommentar(e.target.value)} />
      {benennen.isError && <Meldung art="fehler">{fehlerText(benennen.error, sprache, t("fehler.unbekannt"))}</Meldung>}
      {benennen.isSuccess && <Meldung art="erfolg">{t("fall.benannt")}</Meldung>}
    </div>
  );
}
