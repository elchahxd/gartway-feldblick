import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Ban, CircleCheck, LoaderCircle, Power, PowerOff } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { bereitIn, useJetzt } from "../components/bereit";
import { Abzeichen, Knopf, Meldung, Textfeld } from "../components/Grundbausteine";
import { Tabelle } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import { achse, Diagramm, diagrammFarben, DiagrammTafel, tippZeilen, tooltip, type Option } from "../diagramme/Diagramm";
import { useSprache, type Schluessel } from "../i18n";
import { dauerText, euro, type GpuKosten, type GpuSitzung, type GpuZustand } from "./typen";

/* Eine laufende Sitzung kostet immer etwas. Sie zeigt deshalb nie „0,00 €“, sondern „unter 0,01 €“. */
const LAUFEND_MINDESTENS = 0.001;

function Countdown({ zustand, jetzt }: { zustand: GpuZustand; jetzt: number }) {
  const { t } = useSprache();
  const sitzung = zustand.active;
  if (!sitzung || sitzung.state !== "READY") return null;
  const letzte = Date.parse(sitzung.last_job_at ?? sitzung.ready_at ?? sitzung.requested_at);
  const ende = letzte + zustand.idle_minutes * 60_000;
  const rest = Math.max(0, Math.round((ende - jetzt) / 1000));
  const arbeitet = (zustand.queue.gpu_running ?? 0) > 0;
  const text = `${Math.floor(rest / 60)}:${String(rest % 60).padStart(2, "0")}`;
  // Die Restzeit steht mit Einheit unter ihrer Beschriftung, damit sie nicht wie eine Uhrzeit wirkt.
  return (
    <div className="gpu-countdown" data-arbeitet={arbeitet || undefined}>
      <span className="gpu-countdown-text">{arbeitet ? t("betrieb.gpuArbeitet") : t("betrieb.gpuLeerlauf")}</span>
      {!arbeitet && <span className="gpu-countdown-wert">{t("betrieb.gpuRest", { zeit: text })}</span>}
    </div>
  );
}

/* Zustand als Symbol mit Text, nie nur als Farbpunkt. Laufende Übergänge drehen sich. */
function ZustandSymbol({ zustand }: { zustand: string }) {
  if (zustand === "READY") return <CircleCheck className="gpu-zustand-symbol" aria-hidden="true" />;
  if (zustand === "STARTING" || zustand === "STOPPING")
    return <LoaderCircle className="gpu-zustand-symbol" data-dreht aria-hidden="true" />;
  if (zustand === "GESPERRT") return <Ban className="gpu-zustand-symbol" aria-hidden="true" />;
  if (zustand === "FAILED") return <AlertCircle className="gpu-zustand-symbol" aria-hidden="true" />;
  return <PowerOff className="gpu-zustand-symbol" aria-hidden="true" />;
}

/* Lesbarer Name des Anbieters, der Schlüssel aus der Konfiguration bleibt im Hintergrund. */
export function anbieterName(anbieter: string, t: (s: Schluessel) => string): string {
  const bekannt = ["none", "simulator", "gce", "scaleway"];
  return bekannt.includes(anbieter) ? t(`betrieb.anbieter_${anbieter}` as Schluessel) : anbieter;
}

function Budgetanzeige({ zustand }: { zustand: GpuZustand }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const b = zustand.budget;
  const [wert, setzeWert] = useState(String(b.limit_eur));
  const anteil = b.limit_eur > 0 ? Math.min(1, b.spent_eur / b.limit_eur) : 1;
  const speichern = useMutation({
    mutationFn: (limit: number | null) => api<GpuZustand>("/api/v1/operations/gpu/budget", { methode: "PUT", body: { limit_eur: limit } }),
    onSuccess: (neu) => {
      client.setQueryData(["betrieb", "gpu"], neu);
      setzeWert(String(neu.budget.limit_eur));
      void client.invalidateQueries({ queryKey: ["gpu-anzeige"] });
    },
  });
  const zahl = Number(wert.replace(",", "."));
  return (
    <section className="tafel gpu-budget" aria-labelledby="titel-budget">
      <div className="abschnitt-kopf">
        <h2 id="titel-budget">{t("betrieb.budget")}</h2>
        <Abzeichen art={b.level === "ok" ? "erfolg" : b.level === "warnung" ? "warnung" : "fehler"}>{t(`betrieb.budget_${b.level}` as Schluessel)}</Abzeichen>
      </div>
      <p className="budget-zahlen">
        <strong>{euro(b.spent_eur, sprache)}</strong> {t("betrieb.budgetVon", { grenze: euro(b.limit_eur, sprache) })}
      </p>
      <div
        className="budget-balken"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={b.limit_eur}
        aria-valuenow={Math.min(b.spent_eur, b.limit_eur)}
        aria-valuetext={t("betrieb.budgetVerbraucht", { anteil: Math.round(anteil * 100) })}
        aria-label={t("betrieb.budget")}
        data-stufe={b.level}
      >
        <span style={{ inlineSize: `${anteil * 100}%` }} />
      </div>
      <p className="ergebnis-fein">
        {b.price_eur_hour > 0
          ? t("betrieb.budgetRest", { rest: euro(b.remaining_eur, sprache), preis: euro(b.price_eur_hour, sprache) })
          : t("betrieb.budgetOhnePreis")}
      </p>
      <form
        className="budget-formular"
        onSubmit={(e) => {
          e.preventDefault();
          if (Number.isFinite(zahl) && zahl >= 0) speichern.mutate(zahl);
        }}
      >
        <Textfeld
          beschriftung={t("betrieb.budgetMonat")}
          hilfe={zustand.budget_override ? t("betrieb.budgetEigen", { vorgabe: euro(zustand.budget_default_eur, sprache) }) : t("betrieb.budgetVorgabe")}
          inputMode="decimal"
          value={wert}
          onChange={(e) => setzeWert(e.target.value)}
          fehler={wert !== "" && !(Number.isFinite(zahl) && zahl >= 0) ? t("betrieb.budgetUngueltig") : undefined}
        />
        <div className="reihe-eng">
          <Knopf type="submit" art="zweit" laedt={speichern.isPending}>
            {t("betrieb.budgetSpeichern")}
          </Knopf>
          {zustand.budget_override && (
            <Knopf art="leise" onClick={() => speichern.mutate(null)}>
              {t("betrieb.budgetZuruecksetzen")}
            </Knopf>
          )}
        </div>
        {speichern.isError && <Meldung art="fehler">{fehlerText(speichern.error, sprache, t("betrieb.speichernFehler"))}</Meldung>}
      </form>
    </section>
  );
}

function Verlauf({ kosten }: { kosten: GpuKosten }) {
  const { t, sprache, zahl, datumZeit, datum } = useSprache();
  const f = diagrammFarben();
  const tage = new Map<string, { stunden: number; kosten: number; sitzungen: number }>();
  const jetzt = Date.parse(kosten.now);
  const heute = new Date(jetzt);
  for (let i = 89; i >= 0; i -= 1) {
    const tag = new Date(heute.getFullYear(), heute.getMonth(), heute.getDate() - i);
    tage.set(tag.toISOString().slice(0, 10), { stunden: 0, kosten: 0, sitzungen: 0 });
  }
  for (const s of kosten.history) {
    const beginn = new Date(s.requested_at);
    const schluessel = new Date(beginn.getFullYear(), beginn.getMonth(), beginn.getDate()).toISOString().slice(0, 10);
    const eintrag = tage.get(schluessel);
    if (!eintrag) continue;
    const ende = s.stopped_at ? Date.parse(s.stopped_at) : jetzt;
    eintrag.stunden += Math.max(0, ende - beginn.getTime()) / 3_600_000;
    eintrag.kosten += s.cost_eur;
    eintrag.sitzungen += 1;
  }
  const reihen = [...tage.entries()];
  const option: Option = {
    grid: { left: 48, right: 16, top: 16, bottom: 32 },
    xAxis: { ...achse(f), type: "category", data: reihen.map(([d]) => d), axisLabel: { ...achse(f).axisLabel, formatter: (d: string) => datum(d).slice(0, 6), interval: 13 } },
    yAxis: { ...achse(f, t("betrieb.stunden")), type: "value", minInterval: 0.5 },
    tooltip: tooltip(f, (p) => {
      const punkt = (Array.isArray(p) ? p[0] : p) as { dataIndex: number };
      const [tag, w] = reihen[punkt.dataIndex] ?? ["", { stunden: 0, kosten: 0, sitzungen: 0 }];
      return tippZeilen(datum(tag), [
        t("betrieb.verlaufSitzungen", { anzahl: zahl(w.sitzungen) }),
        t("betrieb.verlaufStunden", { wert: zahl(w.stunden, 1) }),
        euro(w.kosten, sprache),
      ]);
    }),
    series: [{ type: "bar", data: reihen.map(([, w]) => Number(w.stunden.toFixed(2))), itemStyle: { color: f.akzent, borderRadius: [2, 2, 0, 0] }, barMaxWidth: 10 }],
  };
  return (
    <DiagrammTafel
      titel={t("betrieb.verlauf")}
      ebene={2}
      unterzeile={t("betrieb.verlaufText")}
      diagramm={kosten.history.length ? <Diagramm option={option} beschriftung={t("betrieb.verlauf")} hoehe={220} /> : <p className="leiste-hinweis">{t("betrieb.keineSitzungen")}</p>}
      tabelle={
        kosten.history.length ? (
          <Tabelle
            spalten={[
              { id: "start", titel: t("betrieb.sitzungStart"), wert: (s: GpuSitzung) => s.requested_at, anzeige: (s: GpuSitzung) => datumZeit(s.requested_at) },
              { id: "kalt", titel: t("betrieb.kaltstart"), wert: (s: GpuSitzung) => s.cold_start_seconds, anzeige: (s: GpuSitzung) => (s.cold_start_seconds !== null ? dauerText(s.cold_start_seconds, t, zahl) : t("allgemein.keine")), zahl: true },
              { id: "ende", titel: t("betrieb.sitzungEnde"), wert: (s: GpuSitzung) => s.stopped_at ?? "", anzeige: (s: GpuSitzung) => (s.stopped_at ? datumZeit(s.stopped_at) : t(`betrieb.sitzung_${s.state}` as Schluessel)) },
              { id: "grund", titel: t("betrieb.sitzungGrund"), wert: (s: GpuSitzung) => s.reason, anzeige: (s: GpuSitzung) => [s.reason, s.stop_reason].filter(Boolean).join(", ") },
              { id: "kosten", titel: t("betrieb.kosten"), wert: (s: GpuSitzung) => s.cost_eur, anzeige: (s: GpuSitzung) => euro(s.cost_eur, sprache), zahl: true },
            ]}
            zeilen={[...kosten.history].reverse()}
            schluessel={(s) => s.id}
            beschriftung={t("betrieb.verlauf")}
          />
        ) : (
          <p className="leiste-hinweis">{t("betrieb.keineSitzungen")}</p>
        )
      }
    />
  );
}

function Kosten({ kosten }: { kosten: GpuKosten }) {
  const { t, sprache, zahl, datumZeit } = useSprache();
  const f = diagrammFarben();
  const monate = kosten.months;
  // Nur Aufträge, die wirklich Kosten tragen. Aufträge ohne GPU-Zeit stehen in keiner Rangliste.
  // Der Server liefert nur Aufträge mit GPU-Zeit, die teuersten zuerst. Sehr kleine Werte stehen als solche da.
  const teure = kosten.jobs;
  const euroAchse = new Intl.NumberFormat(sprache === "de" ? "de-DE" : "en-GB", {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const monatName = new Intl.DateTimeFormat(sprache === "de" ? "de-DE" : "en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
  const option: Option = {
    grid: { left: 56, right: 16, top: 16, bottom: 32 },
    xAxis: { ...achse(f), type: "category", data: monate.map((m) => monatName.format(new Date(`${m.month}-01T00:00:00Z`))) },
    // Beträge mit Einheit an der Achse und in ganzen Cent, statt eines gedrehten Achsentitels.
    yAxis: {
      ...achse(f),
      type: "value",
      minInterval: 0.01,
      axisLabel: { ...achse(f).axisLabel, formatter: (wert: number) => euroAchse.format(wert) },
    },
    tooltip: tooltip(f, (p) => {
      const punkt = (Array.isArray(p) ? p[0] : p) as { dataIndex: number };
      const m = monate[punkt.dataIndex];
      if (!m) return "";
      return tippZeilen(m.month, [euro(m.cost_eur, sprache), t("betrieb.verlaufSitzungen", { anzahl: zahl(m.sessions) }), t("betrieb.verlaufStunden", { wert: zahl(m.hours, 1) })]);
    }),
    series: [{ type: "bar", data: monate.map((m) => m.cost_eur), itemStyle: { color: f.akzent, borderRadius: [2, 2, 0, 0] }, barMaxWidth: 28 }],
  };
  return (
    <>
      <DiagrammTafel
        titel={t("betrieb.kostenMonat")}
        ebene={2}
        unterzeile={t("betrieb.kostenGeschaetzt")}
        diagramm={monate.length ? <Diagramm option={option} beschriftung={t("betrieb.kostenMonat")} hoehe={220} /> : <p className="leiste-hinweis">{t("betrieb.keineKosten")}</p>}
        tabelle={
          <Tabelle
            spalten={[
              { id: "monat", titel: t("betrieb.monat"), wert: (m: GpuKosten["months"][number]) => m.month },
              { id: "sitzungen", titel: t("betrieb.sitzungen"), wert: (m: GpuKosten["months"][number]) => m.sessions, zahl: true },
              { id: "stunden", titel: t("betrieb.stunden"), wert: (m: GpuKosten["months"][number]) => m.hours, anzeige: (m: GpuKosten["months"][number]) => zahl(m.hours, 1), zahl: true },
              { id: "kosten", titel: t("betrieb.kosten"), wert: (m: GpuKosten["months"][number]) => m.cost_eur, anzeige: (m: GpuKosten["months"][number]) => euro(m.cost_eur, sprache), zahl: true },
            ]}
            zeilen={monate}
            schluessel={(m) => m.month}
            beschriftung={t("betrieb.kostenMonat")}
          />
        }
      />
      <div className="betrieb-stapel">
        <section className="tafel abschnitt" aria-labelledby="titel-kosten-projekt">
          <h2 id="titel-kosten-projekt">{t("betrieb.kostenProjekt")}</h2>
          <p className="abschnitt-text">
            {t("betrieb.kostenProjektText")}
            {kosten.provisional && ` ${t("betrieb.kostenVorlaeufig")}`}
          </p>
          {kosten.projects.length ? (
            <Tabelle
              spalten={[
                { id: "projekt", titel: t("betrieb.projekt"), wert: (p: GpuKosten["projects"][number]) => p.name ?? "", anzeige: (p: GpuKosten["projects"][number]) => p.name ?? t("betrieb.ohneProjekt") },
                { id: "auftraege", titel: t("betrieb.auftraege"), wert: (p: GpuKosten["projects"][number]) => p.jobs, zahl: true },
                { id: "zeit", titel: t("betrieb.gpuZeit"), wert: (p: GpuKosten["projects"][number]) => p.gpu_seconds, anzeige: (p: GpuKosten["projects"][number]) => dauerText(p.gpu_seconds, t, zahl), zahl: true },
                { id: "kosten", titel: t("betrieb.kosten"), wert: (p: GpuKosten["projects"][number]) => p.cost_eur, anzeige: (p: GpuKosten["projects"][number]) => euro(p.cost_eur, sprache), zahl: true },
              ]}
              zeilen={kosten.projects}
              schluessel={(p) => p.project_id ?? "ohne"}
              beschriftung={t("betrieb.kostenProjekt")}
            />
          ) : (
            <p className="leiste-hinweis">{t("betrieb.keineKosten")}</p>
          )}
        </section>
        <section className="tafel abschnitt" aria-labelledby="titel-kosten-auftrag">
          <h2 id="titel-kosten-auftrag">{t("betrieb.kostenAuftrag")}</h2>
          {teure.length ? (
            <Tabelle
              spalten={[
                { id: "art", titel: t("betrieb.auftragsart"), wert: (j: GpuKosten["jobs"][number]) => j.kind, anzeige: (j: GpuKosten["jobs"][number]) => t(`auftragsart.${j.kind}` as Schluessel) },
                { id: "projekt", titel: t("betrieb.projekt"), wert: (j: GpuKosten["jobs"][number]) => j.project_name ?? "", anzeige: (j: GpuKosten["jobs"][number]) => j.project_name ?? t("betrieb.ohneProjekt") },
                { id: "ende", titel: t("betrieb.fertig"), wert: (j: GpuKosten["jobs"][number]) => j.finished_at ?? "", anzeige: (j: GpuKosten["jobs"][number]) => (j.finished_at ? datumZeit(j.finished_at) : ""), zahl: true },
                { id: "zeit", titel: t("betrieb.gpuZeit"), wert: (j: GpuKosten["jobs"][number]) => j.gpu_seconds, anzeige: (j: GpuKosten["jobs"][number]) => (j.gpu_seconds < 0.1 ? t("betrieb.unterZehntel") : dauerText(j.gpu_seconds, t, zahl)), zahl: true },
                {
                  id: "kosten",
                  titel: t("betrieb.kosten"),
                  wert: (j: GpuKosten["jobs"][number]) => j.cost_eur,
                  anzeige: (j: GpuKosten["jobs"][number]) => (j.provisional ? t("betrieb.betragVorlaeufig", { betrag: euro(j.cost_eur, sprache) }) : euro(j.cost_eur, sprache)),
                  zahl: true,
                },
              ]}
              zeilen={teure}
              schluessel={(j) => j.id}
              beschriftung={t("betrieb.kostenAuftrag")}
            />
          ) : (
            <p className="leiste-hinweis">{t("betrieb.keineAuftragskosten")}</p>
          )}
        </section>
      </div>
    </>
  );
}

export function GpuBereich() {
  const { t, sprache, zahl, datumZeit, zeit } = useSprache();
  const client = useQueryClient();
  const zustand = useQuery({
    queryKey: ["betrieb", "gpu"],
    queryFn: () => api<GpuZustand>("/api/v1/operations/gpu"),
    refetchInterval: (q) => (q.state.data?.active && q.state.data.active.state !== "READY" ? 2000 : 10_000),
  });
  const kosten = useQuery({
    queryKey: ["betrieb", "gpu", "kosten"],
    queryFn: () => api<GpuKosten>("/api/v1/operations/gpu/costs"),
  });
  const schalten = useMutation({
    mutationFn: (richtung: "start" | "stop") => api<GpuZustand>(`/api/v1/operations/gpu/${richtung}`, { methode: "POST" }),
    onSuccess: (neu) => {
      client.setQueryData(["betrieb", "gpu"], neu);
      void client.invalidateQueries({ queryKey: ["gpu-anzeige"] });
      void client.invalidateQueries({ queryKey: ["betrieb", "gpu", "kosten"] });
    },
  });
  const jetzt = useJetzt(Boolean(zustand.data?.active));
  // Ändert sich der Zustand hier, fragt auch die Anzeige im Kopf neu, damit beide dasselbe zeigen.
  const stand = zustand.data?.active?.state ?? "AUS";
  useEffect(() => {
    void client.invalidateQueries({ queryKey: ["gpu-anzeige"] });
  }, [stand, client]);
  if (zustand.isPending) return <Skelett zeilen={6} hoehe={24} />;
  if (zustand.isError) return <FehlerZustand fehler={zustand.error} erneut={() => void zustand.refetch()} />;
  const z = zustand.data;
  if (!z.controlled) {
    return <LeerZustand titel={t("betrieb.gpuOhneSteuerung")} text={t("betrieb.gpuOhneSteuerungText")} />;
  }
  const sitzung = z.active;
  const laufend = sitzung ? Math.max(0, (jetzt - Date.parse(sitzung.requested_at)) / 1000) : 0;
  const bereitSatz = (ziel: string, median: number) => {
    const dauer = bereitIn(ziel, jetzt, t, zahl);
    const werte = { dauer: dauerText(median, t, zahl) };
    return dauer ? t("betrieb.bereitIn", { ...werte, zeit: dauer }) : t("betrieb.bereitGegen", { ...werte, zeit: zeit(ziel) });
  };
  const gesperrt = z.budget.level === "ueberschritten";
  return (
    <div className="betrieb-inhalt">
      <div className="betrieb-raster">
        <section className="tafel gpu-zustand" aria-labelledby="titel-gpu-zustand" data-zustand={sitzung?.state ?? (gesperrt ? "GESPERRT" : "AUS")}>
          <div className="abschnitt-kopf">
            <h2 id="titel-gpu-zustand">{t("betrieb.gpuZustand")}</h2>
            <span className="ergebnis-fein">{t("betrieb.anbieter", { anbieter: anbieterName(z.provider, t) })}</span>
          </div>
          <div className="gpu-zustand-kern">
            <ZustandSymbol zustand={sitzung?.state ?? (gesperrt ? "GESPERRT" : "AUS")} />
            <div>
              <p className="gpu-zustand-wort" role="status">
                {sitzung ? t(`betrieb.sitzung_${sitzung.state}` as Schluessel) : gesperrt ? t("gpu.gesperrt") : t("betrieb.gpuAus")}
              </p>
              {sitzung && (
                <p className="ergebnis-fein">
                  {t("betrieb.seit", { zeit: datumZeit(sitzung.requested_at) })}, {t("betrieb.laufendeKosten", { kosten: euro(Math.max((laufend / 3600) * sitzung.price_eur_hour, LAUFEND_MINDESTENS), sprache) })}
                </p>
              )}
              {sitzung?.state === "STARTING" && (
                <p className="gpu-warten">
                  {z.cold_start_median_seconds !== null
                    ? bereitSatz(new Date(Date.parse(sitzung.requested_at) + z.cold_start_median_seconds * 1000).toISOString(), z.cold_start_median_seconds)
                    : t("betrieb.bereitUnbekannt")}{" "}
                  {t((z.queue.gpu_queued ?? 0) === 0 ? "betrieb.wartenKeine" : (z.queue.gpu_queued ?? 0) === 1 ? "betrieb.wartetEins" : "betrieb.wartenViele", { anzahl: zahl(z.queue.gpu_queued ?? 0) })}
                </p>
              )}
            </div>
            <Countdown zustand={z} jetzt={jetzt} />
          </div>
          {z.hint && <Meldung art="hinweis">{z.hint[sprache] ?? z.hint.de}</Meldung>}
          {schalten.isError && <Meldung art="fehler">{fehlerText(schalten.error, sprache, t("betrieb.gpuFehler"))}</Meldung>}
          <div className="reihe-eng">
            <Knopf art="haupt" symbol={<Power aria-hidden="true" />} disabled={Boolean(sitzung) || gesperrt} laedt={schalten.isPending && schalten.variables === "start"} onClick={() => schalten.mutate("start")}>
              {t("betrieb.gpuStarten")}
            </Knopf>
            <Knopf art="zweit" symbol={<PowerOff aria-hidden="true" />} disabled={!sitzung || sitzung.state === "STOPPING"} laedt={schalten.isPending && schalten.variables === "stop"} onClick={() => schalten.mutate("stop")}>
              {t("betrieb.gpuStoppen")}
            </Knopf>
          </div>
          <p className="ergebnis-fein">{t("betrieb.gpuRegeln", { leerlauf: zahl(z.idle_minutes), hoechstens: zahl(z.max_session_minutes) })}</p>
        </section>
        <Budgetanzeige key={`${z.budget.limit_eur}-${z.budget_override}`} zustand={z} />
      </div>
      <dl className="kennzahlen" aria-label={t("betrieb.gpuKennzahlen")}>
        <div>
          <dt>{t("betrieb.kaltstartMedian")}</dt>
          <dd>{z.cold_start_median_seconds !== null ? dauerText(z.cold_start_median_seconds, t, zahl) : t("allgemein.keine")}</dd>
        </div>
        <div>
          <dt>{t("betrieb.gpuWartend")}</dt>
          <dd>{zahl(z.queue.gpu_queued ?? 0)}</dd>
        </div>
        <div>
          <dt>{t("betrieb.gpuLaufend")}</dt>
          <dd>{zahl(z.queue.gpu_running ?? 0)}</dd>
        </div>
        <div>
          <dt>{t("betrieb.gpuWorker")}</dt>
          <dd>
            {zahl(z.workers.length)}
            {!sitzung && z.workers.length > 0 && <span className="kennzahl-zusatz">{t("betrieb.gpuWorkerOhneInstanz")}</span>}
          </dd>
        </div>
      </dl>
      {kosten.isPending ? (
        <Skelett zeilen={6} hoehe={24} />
      ) : kosten.isError ? (
        <FehlerZustand fehler={kosten.error} erneut={() => void kosten.refetch()} />
      ) : (
        <>
          <Verlauf kosten={kosten.data} />
          <Kosten kosten={kosten.data} />
        </>
      )}
    </div>
  );
}
