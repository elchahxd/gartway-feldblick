import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, WifiOff } from "lucide-react";
import { api } from "../api/client";
import { Abzeichen, Knopf, Meldung } from "../components/Grundbausteine";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { useSprache } from "../i18n";
import type { DienstZustand, Dienstliste } from "./typen";

function Zustand({ dienst }: { dienst: DienstZustand }) {
  const { t } = useSprache();
  if (!dienst.configured) return <Abzeichen art="neutral">{t("betrieb.dienstNichtFreigegeben")}</Abzeichen>;
  if (dienst.offline_mode) return <Abzeichen art="warnung">{t("betrieb.dienstOffline")}</Abzeichen>;
  if (dienst.switched_off) return <Abzeichen art="warnung">{t("betrieb.dienstAbgeschaltet")}</Abzeichen>;
  return <Abzeichen art="erfolg">{t("betrieb.dienstAktiv")}</Abzeichen>;
}

function Schalter({
  an,
  gesperrt,
  beschriftung,
  beiWechsel,
}: {
  an: boolean;
  gesperrt: boolean;
  beschriftung: string;
  beiWechsel: (an: boolean) => void;
}) {
  return (
    <button type="button" role="switch" className="kippschalter" aria-checked={an} aria-label={beschriftung} disabled={gesperrt} onClick={() => beiWechsel(!an)}>
      <span className="kippschalter-spur" aria-hidden="true">
        <span className="kippschalter-knopf" />
      </span>
    </button>
  );
}

export function DiensteBereich() {
  const { t, sprache, zahl, datumZeit } = useSprache();
  const client = useQueryClient();
  const abfrage = useQuery({ queryKey: ["betrieb", "dienste"], queryFn: () => api<Dienstliste>("/api/v1/operations/services") });
  const nachAenderung = (neu: Dienstliste) => {
    client.setQueryData(["betrieb", "dienste"], neu);
    void client.invalidateQueries({ queryKey: ["instanz"] });
  };
  const schalten = useMutation({
    mutationFn: ({ name, an }: { name: string; an: boolean }) => api<Dienstliste>(`/api/v1/operations/services/${name}`, { methode: "PUT", body: { enabled: an } }),
    onSuccess: nachAenderung,
  });
  const offline = useMutation({
    mutationFn: (an: boolean) => api<Dienstliste>("/api/v1/operations/offline", { methode: "PUT", body: { offline: an } }),
    onSuccess: nachAenderung,
  });
  const pruefen = useMutation({
    mutationFn: (name: string) => api<Dienstliste>(`/api/v1/operations/services/${name}/probe`, { methode: "POST" }),
    onSuccess: nachAenderung,
  });
  if (abfrage.isPending) return <Skelett zeilen={8} hoehe={24} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  const daten = abfrage.data;
  const fehler = schalten.error ?? offline.error ?? pruefen.error;
  return (
    <div className="betrieb-inhalt">
      <section className="tafel offline-tafel" aria-labelledby="titel-offline" data-an={daten.offline || undefined}>
        <WifiOff aria-hidden="true" className="offline-symbol" />
        <div>
          <h2 id="titel-offline">{t("betrieb.offline")}</h2>
          <p className="abschnitt-text">{daten.offline_from_environment ? t("betrieb.offlineUmgebung") : t("betrieb.offlineText")}</p>
        </div>
        <Schalter an={daten.offline} gesperrt={daten.offline_from_environment || offline.isPending} beschriftung={t("betrieb.offline")} beiWechsel={(an) => offline.mutate(an)} />
      </section>
      {fehler && <Meldung art="fehler">{fehlerText(fehler, sprache, t("betrieb.aktionFehler"))}</Meldung>}
      <ul className="dienstliste" aria-label={t("betrieb.dienste")}>
        {daten.services.map((d) => (
          <li key={d.name} className="tafel dienst" data-aktiv={d.enabled || undefined}>
            <div className="dienst-kopf">
              <div>
                <h3>{t(`betrieb.dienst_${d.name}` as "betrieb.dienst_gbif")}</h3>
                <p className="dienst-zweck">{d.purpose[sprache]}</p>
              </div>
              <div className="dienst-schaltung">
                <Zustand dienst={d} />
                <Schalter
                  an={d.configured && !d.switched_off}
                  gesperrt={!d.configured || schalten.isPending}
                  beschriftung={t("betrieb.dienstSchalter", { dienst: t(`betrieb.dienst_${d.name}` as "betrieb.dienst_gbif") })}
                  beiWechsel={(an) => schalten.mutate({ name: d.name, an })}
                />
              </div>
            </div>
            <dl className="dienst-werte">
              <div>
                <dt>{t("betrieb.dienstSendet")}</dt>
                <dd>{d.sends[sprache]}</dd>
              </div>
              <div>
                <dt>{t("betrieb.lizenz")}</dt>
                <dd>{d.license}</dd>
              </div>
              <div>
                <dt>{t("betrieb.hosts")}</dt>
                <dd>{d.hosts.length ? d.hosts.map((h) => <code key={h.host}>{h.host}</code>) : t("allgemein.keine")}</dd>
              </div>
              <div>
                <dt>{t("betrieb.zwischenspeicher")}</dt>
                <dd>
                  <span>
                    {t("betrieb.eintraege", { anzahl: zahl(d.cache_entries) })}
                    {d.last_retrieved_at && <span className="ergebnis-fein">, {t("betrieb.letzterAbruf", { zeit: datumZeit(d.last_retrieved_at) })}</span>}
                  </span>
                </dd>
              </div>
              <div>
                <dt>{t("betrieb.verbindung")}</dt>
                <dd className="dienst-pruefung">
                  {d.probe ? (
                    d.probe.ok ? (
                      <span>{t("betrieb.latenz", { ms: zahl(d.probe.latency_ms ?? 0) })}</span>
                    ) : (
                      <span className="text-fehler">{t("betrieb.nichtErreichbar")}</span>
                    )
                  ) : (
                    <span className="ergebnis-fein">{t("betrieb.nichtGeprueft")}</span>
                  )}
                  {d.hosts.length > 0 && (
                    <Knopf groesse="klein" art="leise" symbol={<Activity aria-hidden="true" />} disabled={!d.enabled} laedt={pruefen.isPending && pruefen.variables === d.name} onClick={() => pruefen.mutate(d.name)}>
                      {t("betrieb.pruefen")}
                      <span className="nur-vorleser"> {t(`betrieb.dienst_${d.name}` as "betrieb.dienst_gbif")}</span>
                    </Knopf>
                  )}
                </dd>
              </div>
            </dl>
          </li>
        ))}
      </ul>
      <p className="quelle">{t("betrieb.dienstHinweis")}</p>
    </div>
  );
}
