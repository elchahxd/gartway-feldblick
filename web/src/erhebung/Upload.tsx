import { CircleAlert, CircleCheck, Clock, Copy, FileArchive, ImageUp, LoaderCircle } from "lucide-react";
import { useId, useRef, useState, type DragEvent } from "react";
import { aktuellesCsrf } from "../api/client";
import { Auswahl, Knopf, Textfeld } from "../components/Grundbausteine";
import { useSprache, type Schluessel } from "../i18n";

/*
 * Upload durch Ziehen und Ablegen oder Auswahl. Jede Datei geht einzeln an die Anwendung,
 * damit Fortschritt und Ergebnis je Datei sichtbar sind. Ein ZIP liefert mehrere Ergebnisse.
 * Lizenz und Urheber gelten für den ganzen Stapel.
 */

export type Lizenz = "CC0-1.0" | "CC-BY-4.0" | "CC-BY-SA-4.0" | "intern";
export const LIZENZEN: Lizenz[] = ["CC-BY-4.0", "CC0-1.0", "CC-BY-SA-4.0", "intern"];
const ANNEHMEN = ".jpg,.jpeg,.png,.tif,.tiff,.zip,image/jpeg,image/png,image/tiff,application/zip";

interface Ergebnis {
  file_name: string;
  status: "angenommen" | "dublette" | "abgelehnt";
  photo_id: string | null;
  code: string | null;
  message: { de: string; en: string } | null;
}

interface Eintrag {
  schluessel: string;
  datei: File;
  anteil: number;
  zustand: "wartet" | "laedt" | "fertig" | "fehler";
  ergebnisse: Ergebnis[];
  meldung?: string;
}

function hochladen(
  ziel: string,
  form: FormData,
  fortschritt: (anteil: number) => void,
): Promise<{ results: Ergebnis[] }> {
  return new Promise((erfuellt, abgelehnt) => {
    const anfrage = new XMLHttpRequest();
    anfrage.open("POST", ziel);
    anfrage.withCredentials = true;
    anfrage.responseType = "json";
    anfrage.setRequestHeader("accept", "application/json");
    const csrf = aktuellesCsrf();
    if (csrf) anfrage.setRequestHeader("x-csrf-token", csrf);
    anfrage.upload.onprogress = (e) => {
      if (e.lengthComputable) fortschritt(e.loaded / e.total);
    };
    anfrage.onload = () => {
      const antwort = anfrage.response as { results?: Ergebnis[]; error?: { message?: { de: string; en: string } } } | null;
      if (anfrage.status >= 200 && anfrage.status < 300 && antwort?.results) erfuellt({ results: antwort.results });
      else abgelehnt(new Error(antwort?.error?.message?.de ?? String(anfrage.status)));
    };
    anfrage.onerror = () => abgelehnt(new Error("netz"));
    anfrage.send(form);
  });
}

/* Ergebnis einer einzelnen Bilddatei, das im Kopf der Zeile steht statt in einer Unterliste. */
function einzeln(eintrag: Eintrag): Ergebnis | null {
  const [erstes] = eintrag.ergebnisse;
  return eintrag.ergebnisse.length === 1 && erstes?.file_name === eintrag.datei.name ? erstes : null;
}

const SYMBOL = {
  angenommen: <CircleCheck aria-hidden="true" />,
  dublette: <Copy aria-hidden="true" />,
  abgelehnt: <CircleAlert aria-hidden="true" />,
};

export function Upload({
  projektId,
  erhebungId,
  lizenz,
  urheber,
  beginnt,
  fertig,
}: {
  projektId: string;
  erhebungId: string;
  lizenz: Lizenz;
  urheber: string;
  beginnt?: () => void;
  fertig: () => void;
}) {
  const { t, sprache, zahl, prozent } = useSprache();
  const dateiId = useId();
  const [stapelLizenz, setzeLizenz] = useState<Lizenz>(lizenz);
  const [stapelUrheber, setzeUrheber] = useState(urheber);
  const [eintraege, setzeEintraege] = useState<Eintrag[]>([]);
  const [ueber, setzeUeber] = useState(false);
  const [laeuft, setzeLaeuft] = useState(false);
  const zaehler = useRef(0);

  const aendern = (schluessel: string, neu: Partial<Eintrag>) =>
    setzeEintraege((alt) => alt.map((e) => (e.schluessel === schluessel ? { ...e, ...neu } : e)));

  const starten = async (dateien: File[]) => {
    if (!dateien.length) return;
    beginnt?.();
    const neu = dateien.map<Eintrag>((datei) => ({
      schluessel: `${(zaehler.current += 1)}`,
      datei,
      anteil: 0,
      zustand: "wartet",
      ergebnisse: [],
    }));
    setzeEintraege((alt) => [...alt, ...neu]);
    setzeLaeuft(true);
    for (const eintrag of neu) {
      aendern(eintrag.schluessel, { zustand: "laedt" });
      const form = new FormData();
      form.append("files", eintrag.datei, eintrag.datei.name);
      form.append("survey_id", erhebungId);
      form.append("license", stapelLizenz);
      if (stapelUrheber.trim()) form.append("creator", stapelUrheber.trim());
      try {
        const antwort = await hochladen(`/api/v1/projects/${projektId}/photos`, form, (anteil) =>
          aendern(eintrag.schluessel, { anteil }),
        );
        aendern(eintrag.schluessel, { zustand: "fertig", anteil: 1, ergebnisse: antwort.results });
      } catch (fehler) {
        const text = fehler instanceof Error && fehler.message !== "netz" ? fehler.message : t("fehler.netz");
        aendern(eintrag.schluessel, { zustand: "fehler", meldung: text });
      }
    }
    setzeLaeuft(false);
    fertig();
  };

  // Lizenzen mit Namensnennung brauchen einen Namen, sonst fehlt er bei jeder Weitergabe.
  const urheberFehlt = stapelLizenz.startsWith("CC-BY") && !stapelUrheber.trim();

  const ablegen = (ereignis: DragEvent<HTMLDivElement>) => {
    ereignis.preventDefault();
    setzeUeber(false);
    if (urheberFehlt) return;
    void starten(Array.from(ereignis.dataTransfer.files));
  };

  const alle = eintraege.flatMap((e) => e.ergebnisse);
  // Wartende Dateien nennen ihren Platz in der Reihe des Uploads.
  const wartende = eintraege.filter((e) => e.zustand === "wartet").map((e) => e.schluessel);
  const summe = (status: Ergebnis["status"]) => alle.filter((e) => e.status === status).length;
  const fehlgeschlagen = eintraege.filter((e) => e.zustand === "fehler").length;

  return (
    <div className="upload">
      <div className="upload-stapel">
        <Auswahl
          beschriftung={t("upload.lizenz")}
          value={stapelLizenz}
          onChange={(e) => setzeLizenz(e.target.value as Lizenz)}
          optionen={LIZENZEN.map((l) => ({ wert: l, text: t(`lizenz.${l}` as Schluessel) }))}
        />
        <Textfeld
          beschriftung={t(stapelLizenz.startsWith("CC-BY") ? "upload.urheberPflicht" : "upload.urheber")}
          hilfe={t("upload.urheberHilfe")}
          fehler={urheberFehlt ? t("upload.urheberFehlt") : undefined}
          value={stapelUrheber}
          onChange={(e) => setzeUrheber(e.target.value)}
          maxLength={200}
          required={stapelLizenz.startsWith("CC-BY")}
        />
      </div>
      <div
        className="upload-flaeche"
        data-ueber={ueber || undefined}
        data-gesperrt={urheberFehlt || undefined}
        onDragOver={(e) => {
          e.preventDefault();
          setzeUeber(true);
        }}
        onDragLeave={() => setzeUeber(false)}
        onDrop={ablegen}
      >
        <ImageUp aria-hidden="true" />
        <p>
          <span data-zeiger="fein">{t("upload.ziehen")}</span>
          <span data-zeiger="grob">{t("upload.aufnehmen")}</span>
        </p>
        <input
          id={dateiId}
          className="nur-vorleser datei-wahl"
          type="file"
          multiple
          disabled={urheberFehlt}
          accept={ANNEHMEN}
          onChange={(e) => {
            const dateien = Array.from(e.target.files ?? []);
            e.target.value = "";
            if (urheberFehlt) return;
            void starten(dateien);
          }}
        />
        <label className="knopf" data-art="haupt" htmlFor={dateiId} aria-disabled={urheberFehlt || undefined}>
          {t("upload.waehlen")}
        </label>
        <p className="upload-hinweis">{t("upload.formate")}</p>
      </div>
      {eintraege.length > 0 && (
        <div className="upload-liste" aria-live="polite">
          <p className="upload-summe">
            {laeuft
              ? t("upload.laeuft")
              : t("upload.summe", {
                  angenommen: zahl(summe("angenommen")),
                  dubletten: zahl(summe("dublette")),
                  abgelehnt: zahl(summe("abgelehnt") + fehlgeschlagen),
                })}
          </p>
          <ul>
            {eintraege.map((e) => (
              <li key={e.schluessel} className="upload-eintrag" data-zustand={e.zustand}>
                <div className="upload-kopf">
                  {e.datei.name.toLowerCase().endsWith(".zip") ? (
                    <FileArchive aria-hidden="true" />
                  ) : e.zustand === "wartet" ? (
                    <Clock aria-hidden="true" />
                  ) : e.zustand === "laedt" ? (
                    <LoaderCircle aria-hidden="true" className="drehend" />
                  ) : e.zustand === "fehler" ? (
                    <CircleAlert aria-hidden="true" />
                  ) : (
                    (SYMBOL[e.ergebnisse[0]?.status ?? "angenommen"])
                  )}
                  <span className="upload-name">{e.datei.name}</span>
                  {einzeln(e) && <span className="upload-status">{t(`upload.status.${einzeln(e)?.status ?? "angenommen"}` as Schluessel)}</span>}
                  {(e.zustand === "laedt" || e.zustand === "wartet") && (
                    <span className="upload-status" aria-live="polite">
                      {e.zustand === "wartet"
                        ? t("upload.wartetPlatz", { platz: wartende.indexOf(e.schluessel) + 1 })
                        : e.anteil >= 1
                          ? t("upload.verarbeitet")
                          : t("upload.uebertragen", { anteil: prozent(e.anteil) })}
                    </span>
                  )}
                  <span className="upload-groesse">{zahl(e.datei.size / 1_000_000, 1)} MB</span>
                </div>
                {einzeln(e)?.message && <p className="upload-meldung">{einzeln(e)?.message?.[sprache]}</p>}
                {(e.zustand === "laedt" || e.zustand === "wartet") && (
                  <progress
                    className="upload-balken"
                    max={1}
                    value={e.zustand === "laedt" && e.anteil >= 1 ? undefined : e.anteil}
                    aria-label={t("upload.fortschritt", { datei: e.datei.name })}
                  />
                )}
                {e.zustand === "fehler" && <p className="upload-meldung">{e.meldung}</p>}
                {e.ergebnisse.length > 0 && !einzeln(e) && (
                  <ul className="upload-ergebnisse">
                    {e.ergebnisse.map((r, i) => (
                      <li key={`${r.file_name}-${i}`} data-status={r.status}>
                        {SYMBOL[r.status]}
                        <span>{r.file_name}</span>
                        <span className="upload-status">{t(`upload.status.${r.status}` as Schluessel)}</span>
                        {r.message && <span className="upload-meldung">{r.message[sprache]}</span>}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
          {!laeuft && (
            <Knopf art="leise" groesse="klein" onClick={() => setzeEintraege([])}>
              {t("upload.leeren")}
            </Knopf>
          )}
        </div>
      )}
    </div>
  );
}
