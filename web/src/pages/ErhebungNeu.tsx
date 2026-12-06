import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, Shuffle } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router";
import { api } from "../api/client";
import { Auswahl, Datumsfeld, Knopf, Meldung, Textbereich, Textfeld } from "../components/Grundbausteine";
import { Tabelle, type Spalte } from "../components/Struktur";
import { fehlerText } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import { GebietWahl, umfangVon, type Flaeche } from "../karte/Gebiet";
import { farbwert, Karte, type KartenEbene } from "../karte/Karte";
import { useBrotkrumen } from "../shell/Pfad";
import type { Erhebung } from "./Projekt";
import type { Projekt } from "./Projekte";

type Methode = Erhebung["method"];
type Plan = Erhebung["sampling_design"];

interface Flaechen {
  type: "FeatureCollection";
  features: GeoJSON.Feature<GeoJSON.Polygon, { code: string; area_m2: number; origin: string; photos: number }>[];
}

const METHODEN: Methode[] = ["QUADRAT", "TRANSECT", "FREE", "AERIAL"];
const PLAENE: Plan[] = ["SYSTEMATIC", "RANDOM", "OPPORTUNISTIC"];
const SCHRITTE = ["angaben", "gebiet", "flaechen"] as const;
type Schritt = (typeof SCHRITTE)[number];

function zahlOderNull(text: string): number | null {
  const wert = Number(text.replace(",", "."));
  return text.trim() && Number.isFinite(wert) ? wert : null;
}

export function ErhebungNeu() {
  const { projektId = "" } = useParams();
  const { t, sprache, zahl } = useSprache();
  const weiter = useNavigate();
  const projekt = useQuery({
    queryKey: ["projekt", projektId],
    queryFn: () => api<Projekt>(`/api/v1/projects/${projektId}`),
  });
  useBrotkrumen([
    ...(projekt.data ? [{ text: projekt.data.name, ziel: `/projekte/${projektId}` }] : []),
    { text: t("erhebung.neu") },
  ]);

  const [schritt, setzeSchritt] = useState<Schritt>("angaben");
  const [erhebung, setzeErhebung] = useState<Erhebung | null>(null);
  const [name, setzeName] = useState("");
  const [beschreibung, setzeBeschreibung] = useState("");
  const [methode, setzeMethode] = useState<Methode>("QUADRAT");
  const [plan, setzePlan] = useState<Plan>("SYSTEMATIC");
  const [beginn, setzeBeginn] = useState("");
  const [ende, setzeEnde] = useState("");
  const [groesse, setzeGroesse] = useState("1");
  const [beobachtende, setzeBeobachtende] = useState("");
  const [gebiet, setzeGebiet] = useState<Flaeche | null>(null);
  const [abstand, setzeAbstand] = useState("25");
  const [drehung, setzeDrehung] = useState("0");
  const [anzahl, setzeAnzahl] = useState("12");
  const [mindestabstand, setzeMindestabstand] = useState("5");
  const [saat, setzeSaat] = useState(1);
  const [flaechen, setzeFlaechen] = useState<Flaechen | null>(null);

  const angaben = () => ({
    name: name.trim(),
    description: beschreibung.trim() || null,
    method: methode,
    sampling_design: plan,
    start_date: beginn || null,
    end_date: ende || null,
    plot_size_m2: zahlOderNull(groesse),
    observers: beobachtende
      .split(",")
      .map((b) => b.trim())
      .filter(Boolean),
    area: gebiet,
  });

  const speichern = useMutation({
    mutationFn: () =>
      erhebung
        ? api<Erhebung>(`/api/v1/surveys/${erhebung.id}`, { methode: "PATCH", body: angaben() })
        : api<Erhebung>(`/api/v1/projects/${projektId}/surveys`, { methode: "POST", body: angaben() }),
    onSuccess: (gespeichert) => {
      setzeErhebung(gespeichert);
      if (plan === "OPPORTUNISTIC") void weiter(`/erhebungen/${gespeichert.id}`);
      else setzeSchritt("flaechen");
    },
  });

  const erzeugen = useMutation({
    mutationFn: (startwert: number) =>
      api<{ plan: Record<string, unknown>; plots: Flaechen }>(`/api/v1/surveys/${erhebung?.id ?? ""}/plots/generate`, {
        methode: "POST",
        body:
          plan === "SYSTEMATIC"
            ? {
                design: "systematisch",
                plot_size_m2: zahlOderNull(groesse),
                spacing_m: zahlOderNull(abstand),
                rotation_deg: zahlOderNull(drehung) ?? 0,
                seed: startwert,
                replace: true,
              }
            : {
                design: "zufaellig",
                plot_size_m2: zahlOderNull(groesse),
                count: zahlOderNull(anzahl),
                min_distance_m: zahlOderNull(mindestabstand) ?? 0,
                seed: startwert,
                replace: true,
              },
      }),
    onSuccess: (antwort) => setzeFlaechen(antwort.plots),
  });

  const ebenen = useMemo<KartenEbene[]>(
    () => [
      {
        id: "plan-gebiet",
        art: "flaechen",
        daten: { type: "FeatureCollection", features: gebiet ? [{ type: "Feature", properties: {}, geometry: gebiet }] : [] },
        farbe: farbwert("akzent", "#2a4d80"),
        deckkraft: 0.08,
      },
      {
        id: "plan-flaechen",
        art: "flaechen",
        daten: flaechen ?? { type: "FeatureCollection", features: [] },
        farbe: farbwert("daten-2", "#e69f00"),
        rand: farbwert("grau-900", "#161a18"),
        deckkraft: 0.55,
      },
    ],
    [gebiet, flaechen],
  );

  const index = SCHRITTE.indexOf(schritt);
  const sichtbareSchritte = plan === "OPPORTUNISTIC" ? SCHRITTE.slice(0, 2) : SCHRITTE;
  const fehler = speichern.error ?? erzeugen.error;

  const zuGebiet = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) setzeSchritt("gebiet");
  };
  const gebietFertig = (e: FormEvent) => {
    e.preventDefault();
    if (plan !== "OPPORTUNISTIC" && !gebiet) return;
    speichern.mutate();
  };

  const spalten: Spalte<Flaechen["features"][number]>[] = [
    { id: "code", titel: t("flaechen.code"), wert: (f) => f.properties.code },
    { id: "flaeche", titel: t("flaechen.flaeche"), wert: (f) => f.properties.area_m2, anzeige: (f) => `${zahl(f.properties.area_m2, 1)} m²`, zahl: true },
    {
      id: "mitte",
      titel: t("flaechen.mitte"),
      wert: (f) => f.properties.code,
      anzeige: (f) => {
        const u = umfangVon(f.geometry);
        return u ? `${zahl((u[1] + u[3]) / 2, 5)}, ${zahl((u[0] + u[2]) / 2, 5)}` : "";
      },
      sortierbar: false,
    },
  ];

  return (
    <div className="seite seite-schmal">
      <div className="seite-kopf">
        <h1>{t("erhebung.neu")}</h1>
      </div>
      <ol className="schritte" aria-label={t("assistent.schritte")}>
        {sichtbareSchritte.map((s, i) => (
          <li key={s} aria-current={s === schritt ? "step" : undefined} data-erledigt={i < index || undefined}>
            <span className="schritt-zahl">{i < index ? <Check aria-hidden="true" /> : i + 1}</span>
            {t(`assistent.${s}` as Schluessel)}
          </li>
        ))}
      </ol>

      {schritt === "angaben" && (
        <form className="formular tafel" onSubmit={zuGebiet}>
          <Textfeld beschriftung={t("erhebung.name")} value={name} onChange={(e) => setzeName(e.target.value)} required maxLength={200} />
          <Textbereich
            beschriftung={t("erhebung.beschreibung")}
            value={beschreibung}
            onChange={(e) => setzeBeschreibung(e.target.value)}
            rows={2}
          />
          <div className="raster-2">
            <Auswahl
              beschriftung={t("erhebung.methode")}
              value={methode}
              onChange={(e) => setzeMethode(e.target.value as Methode)}
              optionen={METHODEN.map((m) => ({ wert: m, text: t(`methode.${m}` as Schluessel) }))}
            />
            <Auswahl
              beschriftung={t("erhebung.plan")}
              hilfe={t(`plan.${plan}.hilfe` as Schluessel)}
              value={plan}
              onChange={(e) => setzePlan(e.target.value as Plan)}
              optionen={PLAENE.map((p) => ({ wert: p, text: t(`plan.${p}` as Schluessel) }))}
            />
            <Datumsfeld beschriftung={t("erhebung.beginn")} value={beginn} onChange={(e) => setzeBeginn(e.target.value)} />
            <Datumsfeld beschriftung={t("erhebung.ende")} value={ende} onChange={(e) => setzeEnde(e.target.value)} min={beginn || undefined} />
            <Textfeld
              beschriftung={t("erhebung.flaechengroesse")}
              hilfe={t("erhebung.flaechengroesseHilfe")}
              inputMode="decimal"
              value={groesse}
              onChange={(e) => setzeGroesse(e.target.value)}
            />
            <Textfeld
              beschriftung={t("erhebung.beobachtende")}
              hilfe={t("erhebung.beobachtendeHilfe")}
              value={beobachtende}
              onChange={(e) => setzeBeobachtende(e.target.value)}
            />
          </div>
          <div className="reihe reihe-ende">
            <Knopf art="leise" onClick={() => void weiter(`/projekte/${projektId}`)}>
              {t("aktion.abbrechen")}
            </Knopf>
            <Knopf art="haupt" type="submit" disabled={!name.trim()}>
              {t("assistent.weiter")}
            </Knopf>
          </div>
        </form>
      )}

      {schritt === "gebiet" && (
        <form className="stapel" onSubmit={gebietFertig}>
          <p className="seite-unterzeile">{plan === "OPPORTUNISTIC" ? t("gebiet.hilfeFrei") : t("gebiet.hilfe")}</p>
          <GebietWahl wert={gebiet} aendern={setzeGebiet} />
          {fehler && <Meldung art="fehler">{fehlerText(fehler, sprache, t("fehler.unbekannt"))}</Meldung>}
          <div className="reihe reihe-ende">
            <Knopf art="leise" onClick={() => setzeSchritt("angaben")}>
              {t("assistent.zurueck")}
            </Knopf>
            <Knopf
              art="haupt"
              type="submit"
              laedt={speichern.isPending}
              disabled={plan !== "OPPORTUNISTIC" && !gebiet}
            >
              {plan === "OPPORTUNISTIC" ? t("erhebung.anlegen") : t("assistent.weiter")}
            </Knopf>
          </div>
        </form>
      )}

      {schritt === "flaechen" && erhebung && (
        <div className="stapel">
          <p className="seite-unterzeile">{t(`plan.${plan}.hilfe` as Schluessel)}</p>
          <div className="raster-plan">
            <form
              className="formular tafel"
              onSubmit={(e) => {
                e.preventDefault();
                erzeugen.mutate(saat);
              }}
            >
              {plan === "SYSTEMATIC" ? (
                <>
                  <Textfeld beschriftung={t("flaechen.abstand")} inputMode="decimal" value={abstand} onChange={(e) => setzeAbstand(e.target.value)} />
                  <Textfeld beschriftung={t("flaechen.drehung")} inputMode="decimal" value={drehung} onChange={(e) => setzeDrehung(e.target.value)} />
                </>
              ) : (
                <>
                  <Textfeld beschriftung={t("flaechen.anzahl")} inputMode="numeric" value={anzahl} onChange={(e) => setzeAnzahl(e.target.value)} />
                  <Textfeld
                    beschriftung={t("flaechen.mindestabstand")}
                    inputMode="decimal"
                    value={mindestabstand}
                    onChange={(e) => setzeMindestabstand(e.target.value)}
                  />
                </>
              )}
              <Textfeld beschriftung={t("erhebung.flaechengroesse")} inputMode="decimal" value={groesse} onChange={(e) => setzeGroesse(e.target.value)} />
              <p className="feld-hilfe">{t("flaechen.startwert", { wert: saat })}</p>
              <div className="reihe">
                <Knopf art="haupt" type="submit" laedt={erzeugen.isPending}>
                  {t("flaechen.vorschau")}
                </Knopf>
                <Knopf
                  art="zweit"
                  symbol={<Shuffle aria-hidden="true" />}
                  onClick={() => {
                    const neu = saat + 1;
                    setzeSaat(neu);
                    erzeugen.mutate(neu);
                  }}
                >
                  {t("flaechen.neuerStart")}
                </Knopf>
              </div>
            </form>
            <Karte
              beschriftung={t("flaechen.karte")}
              ebenen={ebenen}
              umfang={umfangVon(gebiet)}
              hoehe={420}
            />
          </div>
          {fehler && <Meldung art="fehler">{fehlerText(fehler, sprache, t("fehler.unbekannt"))}</Meldung>}
          {flaechen && (
            <>
              <p aria-live="polite">{t("flaechen.erzeugt", { anzahl: zahl(flaechen.features.length) })}</p>
              <Tabelle
                spalten={spalten}
                zeilen={flaechen.features}
                schluessel={(f) => f.properties.code}
                beschriftung={t("flaechen.titel")}
                hoehe={240}
              />
            </>
          )}
          <div className="reihe reihe-ende">
            <Knopf art="leise" onClick={() => setzeSchritt("gebiet")}>
              {t("assistent.zurueck")}
            </Knopf>
            <Knopf art="haupt" disabled={!flaechen?.features.length} onClick={() => void weiter(`/erhebungen/${erhebung.id}`)}>
              {t("assistent.fertig")}
            </Knopf>
          </div>
        </div>
      )}
    </div>
  );
}
