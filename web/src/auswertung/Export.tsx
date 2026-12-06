import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { Abzeichen, Auswahl, Knopf, Kontrollkasten, Meldung } from "../components/Grundbausteine";
import { Tabelle } from "../components/Struktur";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { uebersetzt } from "../foto/Ergebnisse";
import { useSprache, type Sprache } from "../i18n";
import type { Export } from "./typen";

const FORMATE = ["dwca", "csv", "geojson"] as const;
type Format = (typeof FORMATE)[number];

function groesse(bytes: number | null, zahl: (w: number, s?: number) => string): string {
  if (bytes === null) return "";
  if (bytes < 1024 * 1024) return `${zahl(bytes / 1024, 1)} KB`;
  return `${zahl(bytes / 1024 / 1024, 1)} MB`;
}

export function ExportTafel({ erhebungId, projektId }: { erhebungId: string; projektId: string }) {
  const { t, sprache, zahl, datumZeit } = useSprache();
  const client = useQueryClient();
  const [format, setzeFormat] = useState<Format>("dwca");
  const [nurBestaetigt, setzeNurBestaetigt] = useState(false);
  const [verallgemeinern, setzeVerallgemeinern] = useState(false);
  const [mitFotos, setzeMitFotos] = useState(true);
  const [exportSprache, setzeExportSprache] = useState<Sprache>(sprache);
  const liste = useQuery({
    queryKey: ["projekt", projektId, "exporte"],
    queryFn: () => api<Export[]>(`/api/v1/projects/${projektId}/exports`),
    enabled: Boolean(projektId),
    refetchInterval: (q) => (q.state.data?.some((e) => e.status === "QUEUED" || e.status === "RUNNING") ? 1500 : false),
  });
  const anfordern = useMutation({
    mutationFn: () =>
      api<Export>(`/api/v1/surveys/${erhebungId}/exports`, {
        methode: "POST",
        body: { format, confirmed_only: nurBestaetigt, generalize: verallgemeinern, include_photos: mitFotos, language: exportSprache },
      }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["projekt", projektId, "exporte"] }),
  });
  const eigene = (liste.data ?? []).filter((e) => e.scope === "survey" && e.scope_id === erhebungId);
  const statusArt = (s: Export["status"]) => (s === "SUCCEEDED" ? "erfolg" : s === "FAILED" ? "fehler" : s === "CANCELLED" ? "neutral" : "hinweis");
  return (
    <section id="export" className="tafel auswertung-abschnitt" aria-labelledby="titel-export">
      <div className="abschnitt-kopf">
        <div>
          <h2 id="titel-export">{t("auswertung.export")}</h2>
          <p className="abschnitt-text">{t("export.text")}</p>
        </div>
      </div>
      <div className="export-raster">
        <form
          className="export-formular"
          onSubmit={(e) => {
            e.preventDefault();
            anfordern.mutate();
          }}
        >
          <fieldset className="formatwahl">
            <legend>{t("export.format")}</legend>
            {FORMATE.map((f) => (
              <label key={f} className="formatwahl-eintrag">
                <input type="radio" name="format" value={f} checked={format === f} onChange={() => setzeFormat(f)} />
                <span className="formatwahl-text">
                  <span className="formatwahl-name">{t(`export.format_${f}`)}</span>
                  <span className="formatwahl-hilfe">{t(`export.formatHilfe_${f}`)}</span>
                </span>
              </label>
            ))}
          </fieldset>
          <div className="export-optionen">
            <Kontrollkasten beschriftung={t("export.nurBestaetigt")} hilfe={t("export.nurBestaetigtHilfe")} checked={nurBestaetigt} onChange={(e) => setzeNurBestaetigt(e.target.checked)} />
            <Kontrollkasten beschriftung={t("export.verallgemeinern")} hilfe={t("export.verallgemeinernHilfe")} checked={verallgemeinern} onChange={(e) => setzeVerallgemeinern(e.target.checked)} />
            <Kontrollkasten beschriftung={t("export.mitFotos")} hilfe={t("export.mitFotosHilfe")} checked={mitFotos} onChange={(e) => setzeMitFotos(e.target.checked)} />
            <Auswahl
              beschriftung={t("export.sprache")}
              value={exportSprache}
              onChange={(e) => setzeExportSprache(e.target.value as Sprache)}
              optionen={[
                { wert: "de", text: t("sprache.de") },
                { wert: "en", text: t("sprache.en") },
              ]}
            />
          </div>
          {anfordern.isError && <Meldung art="fehler">{fehlerText(anfordern.error, sprache, t("export.fehler"))}</Meldung>}
          <div>
            <Knopf art="haupt" type="submit" laedt={anfordern.isPending}>
              {t("export.anfordern")}
            </Knopf>
          </div>
        </form>
        <div className="export-liste">
          <h3>{t("export.bisher")}</h3>
          {liste.isPending ? (
            <Skelett zeilen={3} hoehe={20} />
          ) : liste.isError ? (
            <FehlerZustand fehler={liste.error} erneut={() => void liste.refetch()} />
          ) : eigene.length ? (
            <Tabelle
              spalten={[
                { id: "zeit", titel: t("export.zeit"), wert: (e: Export) => e.created_at, anzeige: (e: Export) => datumZeit(e.created_at) },
                { id: "format", titel: t("export.format"), wert: (e: Export) => e.format, anzeige: (e: Export) => t(`export.formatKurz_${e.format as Format}`) },
                {
                  id: "status",
                  titel: t("export.status"),
                  wert: (e: Export) => e.status,
                  anzeige: (e: Export) => <Abzeichen art={statusArt(e.status)}>{uebersetzt(t, `auftragsstatus.${e.status}`, e.status)}</Abzeichen>,
                },
                {
                  id: "inhalt",
                  titel: t("export.inhalt"),
                  wert: (e: Export) => Object.values(e.counts).reduce((s, n) => s + n, 0),
                  anzeige: (e: Export) =>
                    Object.entries(e.counts)
                      .map(([name, n]) => `${uebersetzt(t, `exportteil.${name}`, name)} ${zahl(n)}`)
                      .join(", "),
                },
                {
                  id: "datei",
                  titel: t("export.datei"),
                  wert: () => null,
                  sortierbar: false,
                  anzeige: (e: Export) =>
                    e.status === "SUCCEEDED" ? (
                      <span className="export-datei">
                        <a className="knopf" data-art="zweit" data-groesse="klein" href={`/api/v1/exports/${e.id}/file`} download={e.file_name}>
                          <Download aria-hidden="true" />
                          {t("export.herunterladen")}
                        </a>
                        <span className="export-pruefsumme" title={e.sha256 ?? ""}>
                          {groesse(e.bytes, zahl)} · SHA-256 <code>{(e.sha256 ?? "").slice(0, 12)}</code>
                        </span>
                      </span>
                    ) : e.status === "FAILED" ? (
                      <span className="ergebnis-fein">{e.error ?? t("export.fehler")}</span>
                    ) : null,
                },
              ]}
              zeilen={eigene}
              schluessel={(e) => e.id}
              beschriftung={t("export.bisher")}
            />
          ) : (
            <p className="leiste-hinweis">{t("export.keine")}</p>
          )}
        </div>
      </div>
    </section>
  );
}
