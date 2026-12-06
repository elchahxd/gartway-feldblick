import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, GitCompareArrows, LoaderCircle, Play } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { Abzeichen, Auswahl, Knopf, Kontrollkasten, Meldung } from "../components/Grundbausteine";
import { Dialog, Tabelle, type Spalte } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import { ablaufName, Fortschritt, Intervallstrich, Pruefartabzeichen, useFormat, useLaeufe } from "./gemeinsam";
import type { Ablauf, Laufoptionen, Laufuebersicht } from "./typen";

export function Statusabzeichen({ lauf }: { lauf: Laufuebersicht }) {
  const { t, prozent } = useSprache();
  if (lauf.status === "SUCCEEDED") {
    return (
      <Abzeichen art="erfolg" symbol={<CircleCheck aria-hidden="true" />}>
        {t("laufstatus.SUCCEEDED")}
      </Abzeichen>
    );
  }
  if (lauf.status === "FAILED") {
    return (
      <Abzeichen art="fehler" symbol={<CircleAlert aria-hidden="true" />}>
        {t("laufstatus.FAILED")}
      </Abzeichen>
    );
  }
  return (
    <span className="laufstatus-offen">
      <Abzeichen art="hinweis" symbol={<LoaderCircle aria-hidden="true" className="dreht" />}>
        {t(`laufstatus.${lauf.status}` as Schluessel)}
      </Abzeichen>
      <Fortschritt anteil={lauf.progress} beschriftung={t("qualitaet.fortschritt", { anteil: prozent(lauf.progress) })} />
    </span>
  );
}

export function Leitwert({ lauf }: { lauf: Laufuebersicht }) {
  const { t } = useSprache();
  const { anteil } = useFormat();
  const h = lauf.headline;
  if (!h || h.value === null) return <span className="leise">{t("qualitaet.nochOffen")}</span>;
  return (
    <span className="leitwert">
      <span className="leitwert-zahl">
        <span className="leitwert-name">{t(`kennzahl.${h.key}` as Schluessel)}</span> {anteil(h.value)}
      </span>
      <Intervallstrich
        wert={h.value}
        unten={h.low}
        oben={h.high}
        beschriftung={
          h.low !== null && h.high !== null
            ? t("qualitaet.intervallBeschriftung", { unten: anteil(h.low), oben: anteil(h.high) })
            : t("qualitaet.ohneIntervall")
        }
      />
    </span>
  );
}

function LaufStarten({ offen, schliessen }: { offen: boolean; schliessen: () => void }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const navigieren = useNavigate();
  const optionen = useQuery({
    queryKey: ["qualitaet", "optionen"],
    queryFn: () => api<Laufoptionen>("/api/v1/quality/options"),
    enabled: offen,
  });
  const [pruefsatz, setzePruefsatz] = useState("");
  const [ablauf, setzeAblauf] = useState<Ablauf | "">("");
  const [konfiguration, setzeKonfiguration] = useState("");
  const [simulator, setzeSimulator] = useState<boolean | null>(null);
  const o = optionen.data;
  const satz = o?.datasets.find((d) => d.id === pruefsatz) ?? o?.datasets[0];
  const passende = useMemo(() => (o && satz ? o.workflows.filter((w) => w.dataset_kinds.includes(satz.kind)) : []), [o, satz]);
  const gewaehlterAblauf = passende.find((w) => w.workflow === ablauf)?.workflow ?? passende[0]?.workflow;
  const gewaehlteKonfiguration = o?.configs.find((c) => c.name === konfiguration) ?? o?.configs.find((c) => c.name === "standard") ?? o?.configs[0];
  const gegenSimulator = simulator ?? Boolean(o?.simulator_connected);
  const starten = useMutation({
    mutationFn: () =>
      api<Laufuebersicht>("/api/v1/quality/runs", {
        methode: "POST",
        body: { dataset_id: satz?.id, workflow: gewaehlterAblauf, config: gewaehlteKonfiguration?.name, simulator: gegenSimulator },
      }),
    onSuccess: (lauf) => {
      void client.invalidateQueries({ queryKey: ["qualitaet", "laeufe"] });
      schliessen();
      void navigieren(`/qualitaet/laeufe/${lauf.id}`);
    },
  });
  return (
    <Dialog
      offen={offen}
      schliessen={schliessen}
      titel={t("laeufe.startenTitel")}
      fuss={
        <>
          <Knopf art="leise" onClick={schliessen}>
            {t("aktion.abbrechen")}
          </Knopf>
          <Knopf art="haupt" symbol={<Play aria-hidden="true" />} disabled={!satz || !gewaehlterAblauf || !gewaehlteKonfiguration} laedt={starten.isPending} onClick={() => starten.mutate()}>
            {t("laeufe.starten")}
          </Knopf>
        </>
      }
    >
      {optionen.isPending ? (
        <Skelett zeilen={4} hoehe={32} />
      ) : optionen.isError ? (
        <FehlerZustand fehler={optionen.error} erneut={() => void optionen.refetch()} />
      ) : o && o.datasets.length === 0 ? (
        <LeerZustand titel={t("laeufe.keinPruefsatz")} text={t("laeufe.keinPruefsatzText")} />
      ) : (
        o && (
          <div className="abschnitt">
            <p>{t("laeufe.startenText")}</p>
            <Auswahl
              beschriftung={t("laeufe.pruefsatz")}
              value={satz?.id ?? ""}
              onChange={(e) => setzePruefsatz(e.target.value)}
              optionen={o.datasets.map((d) => ({ wert: d.id, text: `${d.name} (${d.slug}@${d.version})` }))}
            />
            <Auswahl
              beschriftung={t("laeufe.ablauf")}
              value={gewaehlterAblauf ?? ""}
              onChange={(e) => setzeAblauf(e.target.value as Ablauf)}
              optionen={passende.map((w) => ({ wert: w.workflow, text: ablaufName(t, w.workflow) }))}
            />
            <Auswahl
              beschriftung={t("laeufe.konfiguration")}
              hilfe={gewaehlteKonfiguration?.reason}
              value={gewaehlteKonfiguration?.name ?? ""}
              onChange={(e) => setzeKonfiguration(e.target.value)}
              optionen={o.configs.map((c) => ({ wert: c.name, text: `${c.label} (${c.file})` }))}
            />
            <Kontrollkasten
              beschriftung={t("laeufe.simulator")}
              hilfe={o.simulator_connected ? t("laeufe.simulatorVerbunden") : t("laeufe.simulatorHilfe")}
              checked={gegenSimulator}
              onChange={(e) => setzeSimulator(e.target.checked)}
            />
            {starten.isError && <Meldung art="fehler">{fehlerText(starten.error, sprache, t("laeufe.startFehler"))}</Meldung>}
          </div>
        )
      )}
    </Dialog>
  );
}

export function LaeufeBereich() {
  const { t, datumZeit } = useSprache();
  const navigieren = useNavigate();
  const verwaltung = useSitzung().hatRolle("ADMIN");
  const abfrage = useLaeufe();
  const [auswahl, setzeAuswahl] = useState<string[]>([]);
  const [starten, setzeStarten] = useState(false);
  const umschalten = (id: string, an: boolean) => setzeAuswahl((alt) => (an ? [...alt.filter((a) => a !== id), id].slice(-2) : alt.filter((a) => a !== id)));
  const spalten: Spalte<Laufuebersicht>[] = [
    {
      id: "wahl",
      titel: t("laeufe.vergleichen"),
      sortierbar: false,
      wert: () => null,
      anzeige: (l) => (
        <input
          type="checkbox"
          className="zeilenwahl"
          aria-label={t("laeufe.waehlen", { ablauf: ablaufName(t, l.workflow), datum: datumZeit(l.created_at) })}
          checked={auswahl.includes(l.id)}
          onChange={(e) => umschalten(l.id, e.target.checked)}
        />
      ),
    },
    {
      id: "ablauf",
      titel: t("laeufe.ablauf"),
      wert: (l) => ablaufName(t, l.workflow),
      anzeige: (l) => (
        <Link to={`/qualitaet/laeufe/${l.id}`} className="tabellen-verweis">
          {ablaufName(t, l.workflow)}
        </Link>
      ),
    },
    {
      id: "pruefsatz",
      titel: t("laeufe.pruefsatz"),
      wert: (l) => l.dataset?.slug ?? null,
      anzeige: (l) =>
        l.dataset ? (
          <span className="zweizeilig">
            <span>{l.dataset.name}</span>
            <code>
              {l.dataset.slug}@{l.dataset.version}
            </code>
          </span>
        ) : (
          t("laeufe.pruefsatzEntfernt")
        ),
    },
    { id: "konfiguration", titel: t("laeufe.konfiguration"), wert: (l) => l.config_version, anzeige: (l) => <code>{l.config_version}</code> },
    { id: "pruefung", titel: t("laeufe.pruefung"), wert: (l) => l.check, anzeige: (l) => <Pruefartabzeichen check={l.check} /> },
    { id: "leitwert", titel: t("laeufe.leitwert"), wert: (l) => l.headline?.value ?? null, anzeige: (l) => <Leitwert lauf={l} />, zahl: true },
    { id: "status", titel: t("laeufe.status"), wert: (l) => l.status, anzeige: (l) => <Statusabzeichen lauf={l} /> },
    { id: "angelegt", titel: t("laeufe.angelegt"), wert: (l) => l.created_at, anzeige: (l) => datumZeit(l.created_at) },
  ];
  const zwei = auswahl.length === 2;
  return (
    <section className="abschnitt" aria-labelledby="laeufe-titel">
      <div className="abschnitt-kopf laeufe-kopf">
        <div>
          <h2 id="laeufe-titel">{t("laeufe.titel")}</h2>
          <p className="abschnitt-text">{t("laeufe.text")}</p>
        </div>
        <div className="knopfreihe">
          <Knopf
            art="zweit"
            symbol={<GitCompareArrows aria-hidden="true" />}
            disabled={!zwei}
            onClick={() => void navigieren(`/qualitaet/vergleich?a=${auswahl[0] ?? ""}&b=${auswahl[1] ?? ""}`)}
          >
            {zwei ? t("laeufe.zweiVergleichen") : t("laeufe.auswahlHinweis", { anzahl: auswahl.length })}
          </Knopf>
          {verwaltung && (
            <Knopf art="haupt" symbol={<Play aria-hidden="true" />} onClick={() => setzeStarten(true)}>
              {t("laeufe.startenTitel")}
            </Knopf>
          )}
        </div>
      </div>
      {abfrage.isPending ? (
        <Skelett zeilen={6} hoehe={40} />
      ) : abfrage.isError ? (
        <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
      ) : abfrage.data.length === 0 ? (
        <LeerZustand
          titel={t("laeufe.leer")}
          text={verwaltung ? t("laeufe.leerText") : t("laeufe.leerTextOhneRecht")}
          aktion={
            verwaltung ? (
              <Knopf art="haupt" symbol={<Play aria-hidden="true" />} onClick={() => setzeStarten(true)}>
                {t("laeufe.startenTitel")}
              </Knopf>
            ) : undefined
          }
        />
      ) : (
        <Tabelle spalten={spalten} zeilen={abfrage.data} schluessel={(l) => l.id} beschriftung={t("laeufe.titel")} />
      )}
      {verwaltung && <LaufStarten offen={starten} schliessen={() => setzeStarten(false)} />}
    </section>
  );
}
