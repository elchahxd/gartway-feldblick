import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SquareDashedMousePointer, Trash2, X } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { Abzeichen, Knopf, Meldung, Textfeld } from "../components/Grundbausteine";
import { fehlerText, Skelett } from "../components/Zustaende";
import { useSprache } from "../i18n";
import type { FotoDaten, Region } from "./typen";

/*
 * Zählen nach Beispielen. Fachleute markieren zwei bis fünf Beispiele eines Objekts im Foto und
 * speichern sie als Vorlage des Projekts. Eine Vorlage lässt sich auf das Foto oder auf alle Fotos
 * der Erhebung anwenden. Das Modell sucht dann per Bildabfrage nach ähnlichen Objekten, das
 * Ergebnis erscheint als gewöhnliche Zählung ohne Kalibrierung.
 */

export const MIN_BEISPIELE = 2;
export const MAX_BEISPIELE = 5;

export interface Vorlage {
  id: string;
  name: string;
  object_set: string;
  examples: { photo_id: string; box: [number, number, number, number] }[];
  created_at: string;
}

interface Angewendet {
  job_ids: string[];
}

export function Vorlagen({
  foto,
  beispiele,
  markieren,
  setzeMarkieren,
  entfernen,
  leeren,
}: {
  foto: FotoDaten;
  beispiele: Region[];
  markieren: boolean;
  setzeMarkieren: (an: boolean) => void;
  entfernen: (index: number) => void;
  leeren: () => void;
}) {
  const { t, sprache, zahl } = useSprache();
  const client = useQueryClient();
  const darf = useSitzung().hatRolle("REVIEWER");
  const [name, setzeName] = useState("");
  const [meldung, setzeMeldung] = useState<string | null>(null);
  const schluessel = ["projekt", foto.project_id, "vorlagen"];
  const vorlagen = useQuery({
    queryKey: schluessel,
    queryFn: () => api<Vorlage[]>(`/api/v1/projects/${foto.project_id}/templates`),
  });
  const speichern = useMutation({
    mutationFn: () =>
      api<Vorlage>(`/api/v1/projects/${foto.project_id}/templates`, {
        methode: "POST",
        body: {
          name,
          examples: beispiele.map((r) => ({ photo_id: foto.id, box: [r.x0, r.y0, r.x1, r.y1] })),
        },
      }),
    onSuccess: (vorlage) => {
      setzeMeldung(t("vorlage.gespeichert", { name: vorlage.name }));
      setzeName("");
      leeren();
      void client.invalidateQueries({ queryKey: schluessel });
    },
  });
  const anwenden = useMutation({
    mutationFn: ({ vorlage, erhebung }: { vorlage: Vorlage; erhebung: boolean }) =>
      api<Angewendet>(`/api/v1/templates/${vorlage.id}/apply`, {
        methode: "POST",
        body: erhebung ? { survey_id: foto.survey_id } : { photo_ids: [foto.id] },
      }),
    onSuccess: (antwort) => {
      const anzahl = antwort.job_ids.length;
      setzeMeldung(anzahl === 1 ? t("vorlage.angewendetEins") : t("vorlage.angewendet", { anzahl: zahl(anzahl) }));
      void client.invalidateQueries({ queryKey: ["foto", foto.id, "auftraege"] });
    },
  });
  const loeschen = useMutation({
    mutationFn: (vorlage: Vorlage) => api(`/api/v1/templates/${vorlage.id}`, { methode: "DELETE" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: schluessel }),
  });
  const fehler = speichern.error ?? anwenden.error ?? loeschen.error;
  const bereit = name.trim().length > 0 && beispiele.length >= MIN_BEISPIELE;

  return (
    <section className="ergebnis-abschnitt vorlagen" aria-labelledby="vorlagen-titel">
      <div className="ergebnis-kopf">
        <h2 id="vorlagen-titel">{t("vorlage.titel")}</h2>
        <Abzeichen art="automatisch">{t("vorlage.ohneKalibrierung")}</Abzeichen>
      </div>
      <p className="ergebnis-fein">{t("vorlage.einleitung")}</p>
      {meldung && (
        <Meldung art="erfolg" schliessen={() => setzeMeldung(null)}>
          {meldung}
        </Meldung>
      )}
      {fehler && <Meldung art="fehler">{fehlerText(fehler, sprache, t("fehler.unbekannt"))}</Meldung>}

      {darf ? (
        <div className="vorlage-neu">
          <Knopf
            art={markieren ? "haupt" : "zweit"}
            symbol={<SquareDashedMousePointer aria-hidden="true" />}
            aria-pressed={markieren}
            disabled={beispiele.length >= MAX_BEISPIELE}
            onClick={() => setzeMarkieren(!markieren)}
          >
            {markieren ? t("vorlage.markierenBeenden") : t("vorlage.markieren")}
          </Knopf>
          <p className="ergebnis-fein" aria-live="polite">
            {t("vorlage.stand", { anzahl: zahl(beispiele.length), hoechstens: zahl(MAX_BEISPIELE) })}
          </p>
          {beispiele.length > 0 && (
            <ol className="vorlage-beispiele">
              {beispiele.map((r, i) => (
                <li key={`${r.x0}-${r.y0}-${r.x1}-${r.y1}`}>
                  <span className="vorlage-nummer" aria-hidden="true">
                    {i + 1}
                  </span>
                  <span>
                    {t("vorlage.beispiel", {
                      nr: zahl(i + 1),
                      breite: zahl(Math.round(r.x1 - r.x0)),
                      hoehe: zahl(Math.round(r.y1 - r.y0)),
                    })}
                  </span>
                  <Knopf art="leise" groesse="klein" nurSymbol symbol={<X aria-hidden="true" />} onClick={() => entfernen(i)}>
                    {t("vorlage.beispielEntfernen", { nr: zahl(i + 1) })}
                  </Knopf>
                </li>
              ))}
            </ol>
          )}
          <form
            className="vorlage-speichern"
            onSubmit={(e) => {
              e.preventDefault();
              if (bereit) speichern.mutate();
            }}
          >
            <Textfeld
              beschriftung={t("vorlage.name")}
              hilfe={t("vorlage.nameHilfe")}
              value={name}
              maxLength={80}
              onChange={(e) => setzeName(e.target.value)}
            />
            <Knopf art="haupt" type="submit" disabled={!bereit} laedt={speichern.isPending}>
              {t("vorlage.speichern")}
            </Knopf>
          </form>
        </div>
      ) : (
        <p className="ergebnis-fein">{t("vorlage.nurFachleute")}</p>
      )}

      <h3 className="vorlagen-liste-titel">{t("vorlage.liste")}</h3>
      {vorlagen.isPending ? (
        <Skelett zeilen={2} hoehe={24} />
      ) : !vorlagen.data?.length ? (
        <p className="ergebnis-fein">{t("vorlage.keine")}</p>
      ) : (
        <ul className="vorlagen-liste">
          {vorlagen.data.map((v) => (
            <li key={v.id}>
              <div className="vorlage-name">
                <strong>{v.name}</strong>
                <span className="ergebnis-fein">{t("vorlage.beispiele", { anzahl: zahl(v.examples.length) })}</span>
              </div>
              {darf && (
                <div className="vorlage-aktionen">
                  <Knopf
                    groesse="klein"
                    laedt={anwenden.isPending && anwenden.variables?.vorlage.id === v.id && !anwenden.variables.erhebung}
                    onClick={() => anwenden.mutate({ vorlage: v, erhebung: false })}
                  >
                    {t("vorlage.aufFoto")}
                  </Knopf>
                  {foto.survey_id && (
                    <Knopf
                      art="zweit"
                      groesse="klein"
                      laedt={anwenden.isPending && anwenden.variables?.vorlage.id === v.id && anwenden.variables.erhebung}
                      onClick={() => anwenden.mutate({ vorlage: v, erhebung: true })}
                    >
                      {t("vorlage.aufErhebung")}
                    </Knopf>
                  )}
                  <Knopf
                    art="leise"
                    groesse="klein"
                    nurSymbol
                    symbol={<Trash2 aria-hidden="true" />}
                    laedt={loeschen.isPending && loeschen.variables?.id === v.id}
                    onClick={() => loeschen.mutate(v)}
                  >
                    {t("vorlage.entfernen", { name: v.name })}
                  </Knopf>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
