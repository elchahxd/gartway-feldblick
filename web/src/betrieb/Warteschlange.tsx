import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { Abzeichen, Knopf, Meldung } from "../components/Grundbausteine";
import { Tabelle } from "../components/Struktur";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { uebersetzt } from "../foto/Ergebnisse";
import { useSprache, type Schluessel } from "../i18n";
import type { Analysezustand } from "../shell/AnalyseAnzeige";
import type { Auftrag, AuftragsStatus, Warteschlangen, WorkerEintrag } from "./typen";

const QUEUES = ["GPU", "CPU", "APP"] as const;
const STATUS: AuftragsStatus[] = ["QUEUED", "RUNNING", "FAILED", "SUCCEEDED", "CANCELLED"];

function statusArt(status: AuftragsStatus) {
  if (status === "FAILED") return "fehler" as const;
  if (status === "SUCCEEDED") return "erfolg" as const;
  if (status === "RUNNING") return "hinweis" as const;
  return "neutral" as const;
}

function seit(zeitpunkt: string, jetzt: string, t: (s: Schluessel, w?: Record<string, string | number>) => string): string {
  const sekunden = Math.max(0, (Date.parse(jetzt) - Date.parse(zeitpunkt)) / 1000);
  if (sekunden < 60) return t("betrieb.vorSekunden", { wert: Math.round(sekunden) });
  if (sekunden < 3600) return t("betrieb.vorMinuten", { wert: Math.round(sekunden / 60) });
  if (sekunden < 86_400) return t("betrieb.vorStunden", { wert: Math.round(sekunden / 3600) });
  return t("betrieb.vorTagen", { wert: Math.round(sekunden / 86_400) });
}

function Faehigkeiten({ worker }: { worker: WorkerEintrag }) {
  const arten = Array.isArray(worker.capabilities.kinds) ? (worker.capabilities.kinds as string[]) : [];
  const modelle = worker.capabilities.models && typeof worker.capabilities.models === "object" ? Object.keys(worker.capabilities.models) : [];
  const { t } = useSprache();
  return (
    <span className="zellenliste-fliessend">
      {arten.map((a) => (
        <Abzeichen key={a} art="neutral">
          {uebersetzt(t, `auftragsart.${a}`, a)}
        </Abzeichen>
      ))}
      {modelle.length > 0 && <span className="ergebnis-fein">{modelle.join(", ")}</span>}
    </span>
  );
}

export function WarteschlangeBereich() {
  const { t, sprache, zahl, datumZeit } = useSprache();
  const client = useQueryClient();
  const [queue, setzeQueue] = useState<string>("");
  const [status, setzeStatus] = useState<string>("");
  const [seite, setzeSeite] = useState(0);
  const parameter = new URLSearchParams();
  if (queue) parameter.set("queue", queue);
  if (status) parameter.set("status", status);
  if (seite) parameter.set("offset", String(seite * 50));
  const abfrage = useQuery({
    queryKey: ["betrieb", "warteschlange", queue, status, seite],
    queryFn: () => api<Warteschlangen>(`/api/v1/operations/queues?${parameter.toString()}`),
    refetchInterval: 5000,
  });
  // Dieselbe Abfrage wie die Anzeige im Kopf. Sie nennt, ob die Zeile GPU eine GPU hat.
  const analyse = useQuery({
    queryKey: ["gpu-anzeige"],
    queryFn: () => api<Analysezustand>("/api/v1/interface/gpu"),
    refetchInterval: 10_000,
  });
  const betriebsart = analyse.data?.mode;
  const aktion = useMutation({
    mutationFn: ({ id, art }: { id: string; art: "retry" | "cancel" }) => api<Auftrag>(`/api/v1/operations/jobs/${id}/${art}`, { methode: "POST" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["betrieb", "warteschlange"] }),
  });
  if (abfrage.isPending) return <Skelett zeilen={8} hoehe={24} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  const daten = abfrage.data;
  const zahlFuer = (q: string, s: AuftragsStatus) => daten.counts.find((c) => c.queue === q && c.status === s)?.count ?? 0;
  const filtern = (q: string, s: string) => {
    setzeQueue(q);
    setzeStatus(s);
    setzeSeite(0);
  };
  return (
    <div className="betrieb-inhalt">
      <section className="tafel abschnitt" aria-labelledby="titel-queues">
        <div className="abschnitt-kopf">
          <h2 id="titel-queues">{t("betrieb.queues")}</h2>
          <span className="ergebnis-fein">{t("betrieb.queuesZeitraum", { tage: daten.recent_days })}</span>
        </div>
        <div className="tabelle-rahmen">
          <table className="tabelle queue-matrix">
            <caption className="nur-vorleser">{t("betrieb.queues")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("betrieb.queue")}</th>
                {STATUS.map((s) => (
                  <th key={s} scope="col" data-zahl="">
                    {uebersetzt(t, `auftragsstatus.${s}`, s)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {QUEUES.map((q) => (
                <tr key={q}>
                  <th scope="row">{t(`betrieb.queue_${q}` as Schluessel)}</th>
                  {STATUS.map((s) => {
                    const n = zahlFuer(q, s);
                    const gewaehlt = queue === q && status === s;
                    return (
                      <td key={s} data-zahl="" data-stufe={n > 0 && s === "FAILED" ? "fehler" : undefined}>
                        {n > 0 ? (
                          <button type="button" className="zahl-knopf" aria-pressed={gewaehlt} onClick={() => (gewaehlt ? filtern("", "") : filtern(q, s))}>
                            {zahl(n)}
                            <span className="nur-vorleser"> {t("betrieb.filternNach", { queue: t(`betrieb.queue_${q}` as Schluessel), status: uebersetzt(t, `auftragsstatus.${s}`, s) })}</span>
                          </button>
                        ) : (
                          <span className="zahl-null">0</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {(betriebsart === "cpu" || betriebsart === "kein_worker") && (
          <p className="ergebnis-fein">
            {t(betriebsart === "cpu" ? "betrieb.queueHinweisCpu" : "betrieb.queueHinweisKeinWorker")}
          </p>
        )}
      </section>

      <section className="tafel abschnitt" aria-labelledby="titel-auftraege">
        <div className="abschnitt-kopf">
          <h2 id="titel-auftraege">{t("betrieb.auftraege")}</h2>
          <span className="reihe-eng">
            {(queue || status) && (
              <>
                <Abzeichen art="hinweis">
                  {[queue && t(`betrieb.queue_${queue}` as Schluessel), status && uebersetzt(t, `auftragsstatus.${status}`, status)].filter(Boolean).join(", ")}
                </Abzeichen>
                <Knopf art="leise" groesse="klein" onClick={() => filtern("", "")}>
                  {t("betrieb.filterAufheben")}
                </Knopf>
              </>
            )}
            <span className="ergebnis-fein">{t("betrieb.auftraegeZahl", { anzahl: zahl(daten.total) })}</span>
          </span>
        </div>
        {aktion.isError && <Meldung art="fehler">{fehlerText(aktion.error, sprache, t("betrieb.aktionFehler"))}</Meldung>}
        {daten.jobs.length ? (
          <Tabelle
            spalten={[
              { id: "erstellt", titel: t("betrieb.erstellt"), wert: (j: Auftrag) => j.created_at, anzeige: (j: Auftrag) => datumZeit(j.created_at) },
              { id: "art", titel: t("betrieb.auftragsart"), wert: (j: Auftrag) => j.kind, anzeige: (j: Auftrag) => uebersetzt(t, `auftragsart.${j.kind}`, j.kind) },
              { id: "queue", titel: t("betrieb.queue"), wert: (j: Auftrag) => j.queue, anzeige: (j: Auftrag) => t(`betrieb.queue_${j.queue}` as Schluessel) },
              {
                id: "status",
                titel: t("betrieb.status"),
                wert: (j: Auftrag) => j.status,
                anzeige: (j: Auftrag) => (
                  <span className="zellenliste-fliessend">
                    <Abzeichen art={statusArt(j.status)}>{uebersetzt(t, `auftragsstatus.${j.status}`, j.status)}</Abzeichen>
                    {j.status === "RUNNING" && j.progress !== null && <span className="ergebnis-fein">{Math.round(j.progress * 100)} %</span>}
                  </span>
                ),
              },
              { id: "versuche", titel: t("betrieb.versuche"), wert: (j: Auftrag) => j.attempts, anzeige: (j: Auftrag) => `${j.attempts} / ${j.max_attempts}`, zahl: true },
              {
                id: "bezug",
                titel: t("betrieb.bezug"),
                wert: (j: Auftrag) => j.project_name ?? "",
                anzeige: (j: Auftrag) =>
                  j.photo_id ? (
                    <Link to={`/fotos/${j.photo_id}`}>
                      {j.project_name ?? t("betrieb.foto")}
                      <span className="nur-vorleser"> {t("betrieb.fotoOeffnen")}</span>
                    </Link>
                  ) : (
                    (j.project_name ?? "")
                  ),
              },
              {
                id: "fehler",
                titel: t("betrieb.fehler"),
                wert: (j: Auftrag) => j.error_class ?? "",
                anzeige: (j: Auftrag) =>
                  j.error_class ? (
                    <span className="auftrag-fehler" title={j.error_message ?? undefined}>
                      {uebersetzt(t, `fehlerklasse.${j.error_class}`, j.error_class)}
                    </span>
                  ) : null,
              },
              {
                id: "aktion",
                titel: t("betrieb.aktion"),
                wert: () => null,
                sortierbar: false,
                anzeige: (j: Auftrag) =>
                  j.status === "FAILED" || j.status === "CANCELLED" ? (
                    <Knopf groesse="klein" art="zweit" symbol={<RotateCcw aria-hidden="true" />} laedt={aktion.isPending && aktion.variables.id === j.id} onClick={() => aktion.mutate({ id: j.id, art: "retry" })}>
                      {t("betrieb.wiederholen")}
                      <span className="nur-vorleser"> {uebersetzt(t, `auftragsart.${j.kind}`, j.kind)}</span>
                    </Knopf>
                  ) : j.status === "QUEUED" || j.status === "RUNNING" ? (
                    <Knopf groesse="klein" art="leise" symbol={<X aria-hidden="true" />} laedt={aktion.isPending && aktion.variables.id === j.id} onClick={() => aktion.mutate({ id: j.id, art: "cancel" })}>
                      {t("betrieb.abbrechen")}
                      <span className="nur-vorleser"> {uebersetzt(t, `auftragsart.${j.kind}`, j.kind)}</span>
                    </Knopf>
                  ) : null,
              },
            ]}
            zeilen={daten.jobs}
            schluessel={(j) => j.id}
            beschriftung={t("betrieb.auftraege")}
          />
        ) : (
          <p className="leiste-hinweis">{t("betrieb.keineAuftraege")}</p>
        )}
        {daten.total > 50 && (
          <div className="reihe-eng seitenwahl">
            <Knopf art="leise" groesse="klein" disabled={seite === 0} onClick={() => setzeSeite((s) => Math.max(0, s - 1))}>
              {t("betrieb.neuere")}
            </Knopf>
            <span className="ergebnis-fein">{t("betrieb.seiteVon", { seite: seite + 1, seiten: Math.ceil(daten.total / 50) })}</span>
            <Knopf art="leise" groesse="klein" disabled={(seite + 1) * 50 >= daten.total} onClick={() => setzeSeite((s) => s + 1)}>
              {t("betrieb.aeltere")}
            </Knopf>
          </div>
        )}
      </section>

      <section className="tafel abschnitt" aria-labelledby="titel-worker">
        <h2 id="titel-worker">{t("betrieb.worker")}</h2>
        {daten.workers.length ? (
          <Tabelle
            spalten={[
              { id: "id", titel: t("betrieb.workerName"), wert: (w: WorkerEintrag) => w.id, anzeige: (w: WorkerEintrag) => <code>{w.id}</code> },
              {
                id: "zustand",
                titel: t("betrieb.herzschlag"),
                wert: (w: WorkerEintrag) => w.last_seen_at,
                anzeige: (w: WorkerEintrag) => (
                  <span className="zellenliste-fliessend">
                    <Abzeichen art={w.online ? "erfolg" : "neutral"}>{w.online ? t("betrieb.verbunden") : t("betrieb.getrennt")}</Abzeichen>
                    <span className="ergebnis-fein">{seit(w.last_seen_at, daten.now, t)}</span>
                  </span>
                ),
              },
              { id: "queues", titel: t("betrieb.queues"), wert: (w: WorkerEintrag) => w.queues.join(", "), anzeige: (w: WorkerEintrag) => w.queues.map((q) => uebersetzt(t, `betrieb.queue_${q}`, q)).join(", ") },
              { id: "geraet", titel: t("betrieb.geraet"), wert: (w: WorkerEintrag) => w.device ?? "" },
              { id: "faehigkeiten", titel: t("betrieb.faehigkeiten"), wert: () => null, sortierbar: false, anzeige: (w: WorkerEintrag) => <Faehigkeiten worker={w} /> },
              { id: "version", titel: t("betrieb.codeversion"), wert: (w: WorkerEintrag) => w.code_version ?? "" },
            ]}
            zeilen={daten.workers}
            schluessel={(w) => w.id}
            beschriftung={t("betrieb.worker")}
          />
        ) : (
          <p className="leiste-hinweis">{t("betrieb.keineWorker")}</p>
        )}
      </section>
    </div>
  );
}
