import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api/client";
import { Abzeichen, Meldung } from "../components/Grundbausteine";
import { FehlerZustand, Skelett } from "../components/Zustaende";
import { useSprache } from "../i18n";
import { bytesText, dauerText, type Stoerungen, type Systemzustand } from "./typen";

function Ueberwachung() {
  const { t, sprache, datumZeit } = useSprache();
  const abfrage = useQuery({
    queryKey: ["betrieb", "stoerungen"],
    queryFn: () => api<Stoerungen>("/api/v1/operations/alerts"),
    refetchInterval: 30_000,
  });
  return (
    <section className="tafel abschnitt" aria-labelledby="titel-ueberwachung">
      <div className="abschnitt-kopf">
        <h2 id="titel-ueberwachung">{t("ueberwachung.titel")}</h2>
      </div>
      {abfrage.isPending ? (
        <Skelett zeilen={2} hoehe={24} />
      ) : abfrage.isError ? (
        <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
      ) : (
        <>
          <dl className="wertliste">
            <div>
              <dt>{t("ueberwachung.email")}</dt>
              <dd>{abfrage.data.email ? t("ueberwachung.eingerichtet") : t("ueberwachung.nichtEingerichtet")}</dd>
            </div>
            <div>
              <dt>{t("ueberwachung.webhook")}</dt>
              <dd>{abfrage.data.webhook ? t("ueberwachung.eingerichtet") : t("ueberwachung.nichtEingerichtet")}</dd>
            </div>
            <div>
              <dt>{t("ueberwachung.prometheus")}</dt>
              <dd>
                <code>/metrics</code>
              </dd>
            </div>
          </dl>
          {abfrage.data.alerts.length === 0 ? (
            <p>{t("ueberwachung.ruhig")}</p>
          ) : (
            <ul className="stoerungen">
              {abfrage.data.alerts.map((a) => (
                <li key={a.key} data-aktiv={a.active || undefined}>
                  <Abzeichen art={!a.active ? "erfolg" : a.severity === "kritisch" ? "fehler" : "warnung"}>
                    {!a.active ? t("ueberwachung.behoben") : a.severity === "kritisch" ? t("ueberwachung.kritisch") : t("ueberwachung.warnung")}
                  </Abzeichen>
                  <span>{sprache === "de" ? a.text_de : a.text_en}</span>
                  <span className="ergebnis-fein">
                    {a.active
                      ? t("ueberwachung.seit", { zeit: datumZeit(a.first_at) })
                      : t("ueberwachung.behobenUm", { zeit: datumZeit(a.resolved_at ?? a.last_seen_at) })}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <p className="ergebnis-fein">{t("ueberwachung.regeln")}</p>
        </>
      )}
    </section>
  );
}

export function SystemBereich() {
  const { t, zahl, datumZeit } = useSprache();
  const abfrage = useQuery({
    queryKey: ["betrieb", "system"],
    queryFn: () => api<Systemzustand>("/api/v1/operations/system"),
    refetchInterval: 15_000,
  });
  if (abfrage.isPending) return <Skelett zeilen={6} hoehe={24} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  const s = abfrage.data;
  const db = s.database;
  return (
    <div className="betrieb-inhalt">
      <dl className="kennzahlen" aria-label={t("betrieb.anwendung")}>
        <div>
          <dt>{t("betrieb.version")}</dt>
          <dd>{s.version}</dd>
        </div>
        <div>
          <dt>{t("betrieb.commit")}</dt>
          <dd>{s.commit ? <code title={s.commit}>{s.commit.slice(0, 12)}</code> : t("allgemein.unbekannt")}</dd>
        </div>
        <div>
          <dt>{t("betrieb.laufzeit")}</dt>
          <dd>{dauerText(s.uptime_seconds, t, zahl)}</dd>
        </div>
        <div>
          <dt>{t("betrieb.python")}</dt>
          <dd>{s.python}</dd>
        </div>
      </dl>

      <div className="betrieb-raster">
        <section className="tafel abschnitt" aria-labelledby="titel-datenbank">
          <div className="abschnitt-kopf">
            <h2 id="titel-datenbank">{t("betrieb.datenbank")}</h2>
            <Abzeichen art={db.reachable ? "erfolg" : "fehler"}>{db.reachable ? t("betrieb.erreichbar") : t("betrieb.nichtErreichbar")}</Abzeichen>
          </div>
          <dl className="wertliste">
            <div>
              <dt>{t("betrieb.dbVersion")}</dt>
              <dd>{db.server_version ?? t("allgemein.unbekannt")}</dd>
            </div>
            <div>
              <dt>{t("betrieb.dbGroesse")}</dt>
              <dd>{db.size_bytes !== null ? bytesText(db.size_bytes, zahl) : t("allgemein.unbekannt")}</dd>
            </div>
            <div>
              <dt>{t("betrieb.dbRevision")}</dt>
              <dd>
                <code>{db.revision ?? t("allgemein.unbekannt")}</code>
              </dd>
            </div>
            <div>
              <dt>{t("betrieb.dbVerbindungen")}</dt>
              <dd>{db.connections !== null ? zahl(db.connections) : t("allgemein.unbekannt")}</dd>
            </div>
            <div>
              <dt>{t("betrieb.dbLatenz")}</dt>
              <dd>{db.latency_ms !== null ? t("betrieb.latenz", { ms: zahl(db.latency_ms, 1) }) : t("allgemein.unbekannt")}</dd>
            </div>
          </dl>
        </section>

        <section className="tafel abschnitt" aria-labelledby="titel-platte">
          <div className="abschnitt-kopf">
            <h2 id="titel-platte">{t("betrieb.platte")}</h2>
            {s.disk && <Abzeichen art={s.disk.warning ? "warnung" : "erfolg"}>{s.disk.warning ? t("betrieb.platteKnapp") : t("betrieb.platteGenug")}</Abzeichen>}
          </div>
          {s.disk ? (
            <>
              <div
                className="budget-balken"
                role="meter"
                aria-label={t("betrieb.platteBelegt")}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(s.disk.used_share * 100)}
                aria-valuetext={t("betrieb.platteText", { frei: bytesText(s.disk.free_bytes, zahl), gesamt: bytesText(s.disk.total_bytes, zahl) })}
                data-stufe={s.disk.warning ? "warnung" : "ok"}
              >
                <span style={{ inlineSize: `${s.disk.used_share * 100}%` }} />
              </div>
              <p>{t("betrieb.platteText", { frei: bytesText(s.disk.free_bytes, zahl), gesamt: bytesText(s.disk.total_bytes, zahl) })}</p>
              <p className="ergebnis-fein">
                {t("betrieb.datenverzeichnis")} <code>{s.disk.path}</code>
              </p>
            </>
          ) : (
            <Meldung art="warnung">{t("betrieb.platteUnbekannt")}</Meldung>
          )}
        </section>
      </div>

      <section className="tafel abschnitt" aria-labelledby="titel-arbeit">
        <h2 id="titel-arbeit">{t("betrieb.arbeit")}</h2>
        <dl className="wertliste wertliste-reihe">
          <div>
            <dt>{t("betrieb.workerVerbunden")}</dt>
            <dd>{zahl(s.workers_online)}</dd>
          </div>
          <div>
            <dt>{t("betrieb.auftraegeOffen")}</dt>
            <dd>{zahl(s.jobs_open)}</dd>
          </div>
          <div>
            <dt>{t("betrieb.auftraegeGescheitert")}</dt>
            <dd data-stufe={s.jobs_failed_day > 0 ? "fehler" : undefined}>{zahl(s.jobs_failed_day)}</dd>
          </div>
        </dl>
        <p>
          <Link to="/betrieb/warteschlange">{t("betrieb.zurWarteschlange")}</Link>
        </p>
        <p className="ergebnis-fein">{t("betrieb.stand", { zeit: datumZeit(s.now) })}</p>
      </section>

      <Ueberwachung />
    </div>
  );
}
