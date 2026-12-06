import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Gauge, ImageOff } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { Legende } from "../components/Daten";
import { Knopf, Meldung, Textbereich } from "../components/Grundbausteine";
import { Dialog, Tabelle, type Spalte } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import { Diagramm, diagrammFarben, DiagrammTafel } from "../diagramme/Diagramm";
import { useSprache, type Schluessel } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";
import {
  enthaltungOption,
  matrixOption,
  mengenOption,
  REIHE,
  zuverlaessigkeitOption,
  klassenIntervall,
} from "./diagramme";
import {
  ablaufName,
  Fortschritt,
  Pruefartabzeichen,
  useFormat,
  useLauf,
} from "./gemeinsam";
import { Statusabzeichen } from "./Laeufe";
import type {
  ArtKennzahlen,
  Artzeile,
  BeschreibungKennzahlen,
  Fehlerbeispiel,
  Intervallwerte,
  Laufdetail,
  Laufzeitgeraet,
  Mengenstufe,
  RahmenKennzahlen,
  StrukturKennzahlen,
  ZuordnungKennzahlen,
} from "./typen";
import { Artpaar } from "../components/Artname";
import { euro } from "../betrieb/typen";

/* --- Bausteine ------------------------------------------------------------------------------ */

export interface Kachel {
  titel: string;
  wert: string;
  zusatz?: string;
}

export function Kacheln({
  kacheln,
  beschriftung,
}: {
  kacheln: Kachel[];
  beschriftung: string;
}) {
  return (
    <dl className="kennzahlen lauf-kennzahlen" aria-label={beschriftung}>
      {kacheln.map((k) => (
        <div key={k.titel}>
          <dt>{k.titel}</dt>
          <dd>
            {k.wert}
            {k.zusatz && <span className="kennzahl-zusatz">{k.zusatz}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Abschnitt({
  id,
  titel,
  text,
  children,
}: {
  id: string;
  titel: string;
  text?: string;
  children: ReactNode;
}) {
  return (
    <section className="lauf-abschnitt" aria-labelledby={`${id}-titel`}>
      <div className="abschnitt-kopf">
        <div>
          <h2 id={`${id}-titel`}>{titel}</h2>
          {text && <p className="abschnitt-text">{text}</p>}
        </div>
      </div>
      {children}
    </section>
  );
}

function Galerie({ lauf }: { lauf: Laufdetail }) {
  const { t } = useSprache();
  const { anteil } = useFormat();
  const abfrage = useQuery({
    queryKey: ["qualitaet", "lauf", lauf.id, "fehler"],
    queryFn: () =>
      api<Fehlerbeispiel[]>(`/api/v1/quality/runs/${lauf.id}/errors`),
  });
  const zaehlen = lauf.workflow === "kronen" || lauf.workflow === "blueten";
  const name = (wert: string | number | null) =>
    lauf.workflow === "bildzuordnung" && typeof wert === "string"
      ? t(`aufnahmeart.${wert}` as Schluessel)
      : String(wert ?? "");
  return (
    <Abschnitt
      id="galerie"
      titel={t("bericht.galerie")}
      text={zaehlen ? t("bericht.galerieZaehlung") : t("bericht.galerieText")}
    >
      {abfrage.isPending ? (
        <Skelett zeilen={2} hoehe={120} />
      ) : abfrage.isError ? (
        <FehlerZustand
          fehler={abfrage.error}
          erneut={() => void abfrage.refetch()}
        />
      ) : abfrage.data.length === 0 ? (
        <LeerZustand
          titel={t("bericht.galerieLeer")}
          text={t("bericht.galerieLeerText")}
        />
      ) : (
        <ul className="fehlergalerie">
          {abfrage.data.map((f) => (
            <li key={f.entry}>
              <figure>
                {f.image && f.item_id ? (
                  <img
                    src={`/api/v1/quality/items/${f.item_id}/image`}
                    alt={t("bericht.bildAlt", { eintrag: f.entry })}
                    loading="lazy"
                  />
                ) : (
                  <span className="fehlergalerie-ohne">
                    <ImageOff aria-hidden="true" />
                    {t("bericht.ohneBild")}
                  </span>
                )}
                <figcaption>
                  {zaehlen ? (
                    <span className="fehler-paar">
                      {t("bericht.zaehlungPaar", {
                        erwartet: String(f.expected ?? ""),
                        gefunden: String(f.predicted ?? ""),
                      })}
                    </span>
                  ) : (
                    <>
                      <span className="fehler-paar">
                        <span className="fehler-richtig">
                          <span className="fehler-etikett">
                            {t("bericht.richtig")}
                          </span>
                          <i>{name(f.expected)}</i>
                        </span>
                        <span className="fehler-falsch">
                          <span className="fehler-etikett">
                            {t("bericht.vorgeschlagen")}
                          </span>
                          <i>{name(f.predicted)}</i>
                        </span>
                      </span>
                      <span className="fehler-wert">
                        {f.probability !== null &&
                          t("bericht.mitWahrscheinlichkeit", {
                            wert: anteil(f.probability, 0),
                          })}
                        {f.in_set !== null &&
                          ` · ${f.in_set ? t("bericht.inMenge") : t("bericht.nichtInMenge")}`}
                      </span>
                    </>
                  )}
                  <span className="fehler-nachweis">
                    {[f.creator, f.license, f.source_dataset ?? f.source]
                      .filter(Boolean)
                      .join(", ")}
                    {f.media_url && (
                      <>
                        {" "}
                        <a
                          href={f.media_url}
                          target="_blank"
                          rel="noreferrer noopener"
                        >
                          {t("bericht.quelle")}
                        </a>
                      </>
                    )}
                  </span>
                </figcaption>
              </figure>
            </li>
          ))}
        </ul>
      )}
    </Abschnitt>
  );
}

function Laufzeit({ lauf }: { lauf: Laufdetail }) {
  const { t, zahl, sprache } = useSprache();
  const l = lauf.metrics.laufzeit;
  if (!l) return null;
  const zeilen = Object.entries(l.je_geraet).map(([geraet, w]) => ({
    geraet,
    ...w,
  }));
  const sekunden = (ms: number | null | undefined) =>
    ms === null || ms === undefined
      ? t("qualitaet.nichtBestimmt")
      : t("bericht.sekunden", { wert: zahl(ms / 1000, ms < 10_000 ? 2 : 1) });
  const spalten: Spalte<{ geraet: string } & Laufzeitgeraet>[] = [
    {
      id: "geraet",
      titel: t("bericht.geraet"),
      wert: (z) => z.geraet,
      anzeige: (z) => <code>{z.geraet}</code>,
    },
    {
      id: "auftraege",
      titel: t("bericht.auftraege"),
      wert: (z) => z.auftraege,
      zahl: true,
    },
    {
      id: "median",
      titel: t("bericht.median"),
      wert: (z) => z.median_ms ?? null,
      anzeige: (z) => sekunden(z.median_ms),
      zahl: true,
    },
    {
      id: "p90",
      titel: t("bericht.p90"),
      wert: (z) => z.p90_ms ?? null,
      anzeige: (z) => sekunden(z.p90_ms),
      zahl: true,
    },
    {
      id: "durchsatz",
      titel: t("bericht.durchsatz"),
      wert: (z) => z.durchsatz_je_stunde,
      anzeige: (z) =>
        z.durchsatz_je_stunde === null ? "" : zahl(z.durchsatz_je_stunde, 0),
      zahl: true,
    },
  ];
  return (
    <Abschnitt
      id="laufzeit"
      titel={t("bericht.laufzeit")}
      text={t("bericht.laufzeitText")}
    >
      <div className="bericht-zwei">
        <Tabelle
          spalten={spalten}
          zeilen={zeilen}
          schluessel={(z) => z.geraet}
          beschriftung={t("bericht.laufzeit")}
        />
        <dl className="kennzahlen-klein">
          <div>
            <dt>{t("bericht.kosten")}</dt>
            <dd>
              {l.kosten_je_100_eur === null
                ? t("bericht.keineKosten")
                : euro(l.kosten_je_100_eur, sprache)}
            </dd>
          </div>
          <div>
            <dt>{t("bericht.kostenGrundlage")}</dt>
            <dd className="leise">{l.kosten_hinweis}</dd>
          </div>
        </dl>
      </div>
    </Abschnitt>
  );
}

/* --- Artbestimmung ---------------------------------------------------------------------------- */

function mengenText(
  m: Mengenstufe | undefined,
  anteil: (w: number | null | undefined, s?: number) => string,
  zahl: (w: number, s?: number) => string,
  t: (s: Schluessel, w?: Record<string, string | number>) => string,
) {
  if (!m) return "";
  return t("bericht.mengeZusatz", {
    groesse: m.mittlere_groesse === null ? "" : zahl(m.mittlere_groesse, 1),
    soll: anteil(m.niveau, 0),
  });
}

function Artbestimmung({ lauf, k }: { lauf: Laufdetail; k: ArtKennzahlen }) {
  const { t, zahl, prozent, sprache } = useSprache();
  const { anteil, intervall, wert } = useFormat();
  const f = diagrammFarben();
  const leit = k.mengen["90"] ?? Object.values(k.mengen)[0];
  const kacheln = [
    {
      titel: t("kennzahl.top1"),
      wert: anteil(k.top1),
      zusatz: intervall(k.top1_ki),
    },
    {
      titel: t("kennzahl.top5"),
      wert: anteil(k.top5),
      zusatz: intervall(k.top5_ki),
    },
    // Gleiche Anteile sehen ohne Erklärung wie ein Fehler aus. Sie heißen, dass jede falsche Art
    // auch in einer anderen Gattung oder Familie lag.
    {
      titel: t("bericht.gattung"),
      wert: anteil(k.gattung),
      zusatz: t(k.gattung !== null && k.gattung === k.top1 ? "bericht.gattungGleich" : "bericht.gattungZusatz"),
    },
    {
      titel: t("bericht.familie"),
      wert: anteil(k.familie),
      zusatz: t(k.familie !== null && k.familie === k.gattung ? "bericht.familieGleich" : "bericht.familieZusatz"),
    },
    {
      titel: t("kennzahl.ece"),
      wert: wert(k.ece_nachher, 3),
      zusatz: t("bericht.eceZusatz", {
        vorher: k.ece_vorher_ki ? `${wert(k.ece_vorher, 3)} (${intervall(k.ece_vorher_ki, false, 3)})` : wert(k.ece_vorher, 3),
        ki: intervall(k.ece_nachher_ki, false, 3),
      }),
    },
    {
      titel: t("bericht.abdeckungMenge", {
        niveau: prozent(leit?.niveau ?? 0.9),
      }),
      wert: anteil(leit?.abdeckung),
      zusatz: mengenText(leit, anteil, zahl, t),
    },
    {
      titel: t("bericht.pruefteil"),
      wert: zahl(k.anzahl.pruefteil),
      zusatz: t("bericht.kalibrierteil", {
        anzahl: zahl(k.anzahl.kalibrierteil),
        temperatur: wert(k.temperatur, 2),
      }),
    },
  ];
  const vorher = {
    name: t("bericht.vorKalibrierung"),
    farbe: f.daten[REIHE.vorher] ?? f.akzent,
    punkte: k.zuverlaessigkeit_vorher,
  };
  const nachher = {
    name: t("bericht.nachKalibrierung"),
    farbe: f.daten[REIHE.nachher] ?? f.akzent,
    punkte: k.zuverlaessigkeit_nachher,
  };
  const zuverlaessigkeit = zuverlaessigkeitOption([vorher, nachher], {
    x: t("bericht.achseWahrscheinlichkeit"),
    y: t("bericht.achseRichtig"),
    anzahl: t("bericht.achseAnzahl"),
    tipp: (_r, b) => [
      t("bericht.tippWahrscheinlichkeit", {
        wert: prozent(b.wahrscheinlichkeit, 1),
      }),
      t("bericht.tippRichtig", { wert: prozent(b.trefferquote, 1) }),
      t("bericht.tippIntervall", {
        unten: prozent(klassenIntervall(b)[0], 1),
        oben: prozent(klassenIntervall(b)[1], 1),
      }),
      t("bericht.tippAnzahl", { anzahl: zahl(b.anzahl) }),
    ],
  });
  const vorwissen =
    k.vorwissen?.status === "gemessen" ? k.vorwissen : undefined;
  const mengenReihen = [
    {
      name: vorwissen
        ? t("bericht.ohneVorwissen")
        : t("bericht.vorhersagemengen"),
      farbe: f.daten[REIHE.ohne] ?? f.akzent,
      form: "circle" as const,
      punkte: Object.values(vorwissen?.ohne?.mengen ?? k.mengen),
    },
    ...(vorwissen?.mit
      ? [
          {
            name: t("bericht.mitVorwissen"),
            farbe: f.daten[REIHE.mit] ?? f.akzent,
            form: "diamond" as const,
            punkte: Object.values(vorwissen.mit.mengen),
          },
        ]
      : []),
  ];
  // Decken die Mengen deutlich mehr ab als ihr Niveau, sind sie größer als nötig.
  const ueberdeckt = [
    ...new Set(
      mengenReihen.flatMap((r) =>
        r.punkte.filter((m) => m.abdeckung !== null && m.abdeckung - m.niveau > 0.05).map((m) => m.niveau),
      ),
    ),
  ].sort((a, b) => a - b);
  const mengen = mengenOption(mengenReihen, {
    x: t("bericht.achseGroesse"),
    y: t("bericht.achseAbdeckung"),
    soll: t("bericht.soll"),
    niveau: (wert) => prozent(wert, 0),
    tipp: (_r, m) => [
      t("bericht.tippNiveau", { wert: prozent(m.niveau, 0) }),
      t("bericht.tippAbdeckung", {
        wert: anteil(m.abdeckung),
        ki: intervall(m.abdeckung_ki),
      }),
      t("bericht.tippGroesse", {
        wert: m.mittlere_groesse === null ? "" : zahl(m.mittlere_groesse, 2),
      }),
    ],
  });
  const enthaltung = enthaltungOption(k.enthaltung, {
    x: t("bericht.achseAntwortanteil"),
    y: t("bericht.achseTop1Anteil"),
    reihe: t("kennzahl.top1"),
    tipp: (p) => [
      t("bericht.tippAntwortanteil", { wert: prozent(p.abdeckung, 0) }),
      t("bericht.tippTop1", { wert: prozent(p.genauigkeit, 1) }),
    ],
  });
  const artSpalten: Spalte<Artzeile>[] = [
    {
      id: "name",
      titel: t("bericht.art"),
      wert: (a) => a.name,
      anzeige: (a) => <i>{a.name}</i>,
    },
    {
      id: "anzahl",
      titel: t("bericht.bilder"),
      wert: (a) => a.anzahl,
      zahl: true,
    },
    {
      id: "top1",
      titel: t("kennzahl.top1"),
      wert: (a) => a.top1,
      anzeige: (a) => anteil(a.top1, 0),
      zahl: true,
    },
    {
      id: "top5",
      titel: t("kennzahl.top5"),
      wert: (a) => a.top5,
      anzeige: (a) => anteil(a.top5, 0),
      zahl: true,
    },
    {
      id: "verwechselt",
      titel: t("bericht.haeufigsteVerwechslung"),
      wert: (a) => a.verwechselt_mit,
      anzeige: (a) =>
        a.verwechselt_mit ? (
          <span>
            <i>{a.verwechselt_mit}</i>{" "}
            <span className="leise">({zahl(a.verwechselt_anzahl)})</span>
          </span>
        ) : (
          ""
        ),
    },
  ];
  const groessteVerwechslung = Math.max(
    1,
    ...k.verwechslungen.map((v) => v.anzahl),
  );
  return (
    <>
      {/* Die Kacheln zeigen das Bild allein. Mit Vorwissen folgt ein eigener Abschnitt. */}
      {vorwissen?.ohne && vorwissen.mit && <p className="bericht-pruefart-text">{t("bericht.kennzahlenOhneVorwissen")}</p>}
      <Kacheln kacheln={kacheln} beschriftung={t("bericht.kennzahlen")} />
      {/* Eine Anmerkung zu den Kennzahlen, kein eigener Hinweiskasten. Die Diagramme rücken so nach oben. */}
      {k.nicht_unter_kandidaten > 0 && (
        <p className="bericht-anmerkung">
          {k.nicht_unter_kandidaten === 1
            ? t("bericht.nichtUnterKandidatenEins")
            : t("bericht.nichtUnterKandidaten", { anzahl: zahl(k.nicht_unter_kandidaten) })}
        </p>
      )}
      <Abschnitt
        id="kalibrierung"
        titel={t("bericht.kalibrierungTitel")}
        text={t("bericht.kalibrierungText")}
      >
        {ueberdeckt.length > 0 && (
          <Meldung art="warnung">
            {t(ueberdeckt.length === 1 ? "bericht.mengenUeberEins" : "bericht.mengenUeber", {
              niveaus: new Intl.ListFormat(sprache, { type: "conjunction" }).format(ueberdeckt.map((n) => prozent(n, 0))),
            })}
          </Meldung>
        )}
        <div className="bericht-zwei">
          <DiagrammTafel
            titel={t("bericht.zuverlaessigkeit")}
            unterzeile={t("bericht.zuverlaessigkeitText")}
            diagramm={
              <Diagramm
                option={zuverlaessigkeit}
                beschriftung={t("bericht.zuverlaessigkeit")}
                hoehe={360}
              />
            }
            legende={
              <Legende
                eintraege={[
                  { text: vorher.name, farbe: vorher.farbe, form: "linie" },
                  { text: nachher.name, farbe: nachher.farbe, form: "linie" },
                  {
                    text: t("bericht.diagonale"),
                    farbe: f.textZwei,
                    form: "strich",
                  },
                  { text: t("bericht.intervallWilson"), farbe: f.textZwei, form: "intervall" },
                  { text: t("bericht.punktHohl"), farbe: f.textZwei, form: "ring" },
                  { text: t("bericht.punktGroesse"), farbe: f.textZwei, form: "punkt" },
                ]}
              />
            }
            tabelle={
              <Tabelle
                spalten={[
                  {
                    id: "reihe",
                    titel: t("bericht.reihe"),
                    wert: (z: {
                      reihe: string;
                      p: number;
                      r: number;
                      ki: [number, number];
                      n: number;
                    }) => z.reihe,
                  },
                  {
                    id: "p",
                    titel: t("bericht.achseWahrscheinlichkeit"),
                    wert: (z) => z.p,
                    anzeige: (z) => prozent(z.p, 1),
                    zahl: true,
                  },
                  {
                    id: "r",
                    titel: t("bericht.achseRichtig"),
                    wert: (z) => z.r,
                    anzeige: (z) => prozent(z.r, 1),
                    zahl: true,
                  },
                  {
                    id: "ki",
                    titel: t("bericht.intervallSpalte"),
                    wert: (z) => z.ki[0],
                    anzeige: (z) =>
                      t("bericht.intervallBis", { unten: prozent(z.ki[0], 1), oben: prozent(z.ki[1], 1) }),
                    zahl: true,
                  },
                  {
                    id: "n",
                    titel: t("bericht.achseAnzahl"),
                    wert: (z) => z.n,
                    zahl: true,
                  },
                ]}
                zeilen={[vorher, nachher].flatMap((r) =>
                  r.punkte.map((b) => ({
                    reihe: r.name,
                    p: b.wahrscheinlichkeit,
                    r: b.trefferquote,
                    ki: klassenIntervall(b),
                    n: b.anzahl,
                  })),
                )}
                schluessel={(z) => `${z.reihe}-${z.p}`}
                beschriftung={t("bericht.zuverlaessigkeit")}
              />
            }
          />
          <DiagrammTafel
            titel={t("bericht.mengen")}
            unterzeile={t("bericht.mengenText")}
            diagramm={
              <Diagramm
                option={mengen}
                beschriftung={t("bericht.mengen")}
                hoehe={360}
              />
            }
            legende={
              <Legende
                eintraege={[
                  ...mengenReihen.map((r) => ({
                    text: r.name,
                    farbe: r.farbe,
                    form: r.form === "diamond" ? ("raute" as const) : ("punkt" as const),
                  })),
                  {
                    text: t("bericht.sollMarke"),
                    farbe: f.textZwei,
                    form: "kerbe",
                  },
                ]}
              />
            }
            tabelle={
              <Tabelle
                spalten={[
                  {
                    id: "reihe",
                    titel: t("bericht.reihe"),
                    wert: (z: { reihe: string; m: Mengenstufe }) => z.reihe,
                  },
                  {
                    id: "niveau",
                    titel: t("bericht.soll"),
                    wert: (z) => z.m.niveau,
                    anzeige: (z) => prozent(z.m.niveau, 0),
                    zahl: true,
                  },
                  {
                    id: "abdeckung",
                    titel: t("bericht.achseAbdeckung"),
                    wert: (z) => z.m.abdeckung,
                    anzeige: (z) => anteil(z.m.abdeckung),
                    zahl: true,
                  },
                  {
                    id: "ki",
                    titel: t("bericht.intervall"),
                    wert: (z) => z.m.abdeckung_ki.unten,
                    anzeige: (z) => intervall(z.m.abdeckung_ki),
                  },
                  {
                    id: "groesse",
                    titel: t("bericht.achseGroesse"),
                    wert: (z) => z.m.mittlere_groesse,
                    anzeige: (z) =>
                      z.m.mittlere_groesse === null
                        ? ""
                        : zahl(z.m.mittlere_groesse, 2),
                    zahl: true,
                  },
                ]}
                zeilen={mengenReihen.flatMap((r) =>
                  r.punkte.map((m) => ({ reihe: r.name, m })),
                )}
                schluessel={(z) => `${z.reihe}-${z.m.niveau}`}
                beschriftung={t("bericht.mengen")}
              />
            }
          />
        </div>
        <div className="bericht-zwei">
          <DiagrammTafel
            titel={t("bericht.enthaltung")}
            unterzeile={t("bericht.enthaltungText")}
            diagramm={
              <Diagramm
                option={enthaltung}
                beschriftung={t("bericht.enthaltung")}
                hoehe={300}
              />
            }
            tabelle={
              <Tabelle
                spalten={[
                  {
                    id: "a",
                    titel: t("bericht.achseAntwortanteil"),
                    wert: (z: { abdeckung: number; genauigkeit: number }) =>
                      z.abdeckung,
                    anzeige: (z) => prozent(z.abdeckung, 0),
                    zahl: true,
                  },
                  {
                    id: "g",
                    titel: t("bericht.achseTop1Anteil"),
                    wert: (z) => z.genauigkeit,
                    anzeige: (z) => prozent(z.genauigkeit, 1),
                    zahl: true,
                  },
                ]}
                zeilen={k.enthaltung}
                schluessel={(z) => String(z.abdeckung)}
                beschriftung={t("bericht.enthaltung")}
              />
            }
          />
          <section
            className="diagramm-tafel"
            aria-labelledby="verwechslungen-titel"
          >
            <div className="diagramm-kopf">
              <div>
                <h3 id="verwechslungen-titel">{t("bericht.verwechslungen")}</h3>
                <p className="diagramm-unterzeile">
                  {t("bericht.verwechslungenText")}
                </p>
              </div>
            </div>
            {k.verwechslungen.length === 0 ? (
              <p className="leise">{t("bericht.keineVerwechslungen")}</p>
            ) : (
              <ol className="verwechslungen">
                {k.verwechslungen.map((v) => (
                  <li key={`${v.richtig}-${v.vorhergesagt}`}>
                    <span className="verwechslung-paar">
                      <Artpaar wissenschaftlich={v.richtig} volksname={lauf.taxon_names?.[v.richtig]?.[sprache]} />
                      <span
                        className="verwechslung-pfeil"
                        aria-label={t("bericht.alsBestimmt")}
                      >
                        →
                      </span>
                      <Artpaar wissenschaftlich={v.vorhergesagt} volksname={lauf.taxon_names?.[v.vorhergesagt]?.[sprache]} />
                    </span>
                    <span className="verwechslung-balken" aria-hidden="true">
                      <span
                        style={{
                          width: `${(v.anzahl / groessteVerwechslung) * 100}%`,
                        }}
                      />
                    </span>
                    <span className="verwechslung-zahl">{zahl(v.anzahl)}</span>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      </Abschnitt>
      {vorwissen?.ohne && vorwissen.mit && (
        <Abschnitt
          id="vorwissen"
          titel={t("bericht.vorwissen")}
          text={t("bericht.vorwissenText", {
            gewicht: zahl(vorwissen.gewicht ?? 0, 2),
            anzahl: zahl(vorwissen.eintraege_pruefteil ?? 0),
          })}
        >
          <Kacheln
            beschriftung={t("bericht.vorwissen")}
            kacheln={[
              {
                titel: t("bericht.top1Ohne"),
                wert: anteil(vorwissen.ohne.top1),
                zusatz: intervall(vorwissen.ohne.top1_ki),
              },
              {
                titel: t("bericht.top1Mit"),
                wert: anteil(vorwissen.mit.top1),
                zusatz: intervall(vorwissen.mit.top1_ki),
              },
              {
                titel: t("bericht.mengeOhne"),
                wert: anteil(vorwissen.ohne.mengen["90"]?.abdeckung),
                zusatz: mengenText(
                  vorwissen.ohne.mengen["90"],
                  anteil,
                  zahl,
                  t,
                ),
              },
              {
                titel: t("bericht.mengeMit"),
                wert: anteil(vorwissen.mit.mengen["90"]?.abdeckung),
                zusatz: mengenText(vorwissen.mit.mengen["90"], anteil, zahl, t),
              },
            ]}
          />
        </Abschnitt>
      )}
      {k.je_art && (
        <Abschnitt
          id="je-art"
          titel={t("bericht.jeArt")}
          text={t("bericht.jeArtText", { anzahl: zahl(k.je_art.length) })}
        >
          <Tabelle
            spalten={artSpalten}
            zeilen={k.je_art}
            schluessel={(a) => String(a.taxon_key)}
            beschriftung={t("bericht.jeArtTabelle")}
            start={{ spalte: "top1", richtung: "ascending" }}
            hoehe={420}
          />
        </Abschnitt>
      )}
      <Galerie lauf={lauf} />
    </>
  );
}

/* --- Bildzuordnung, Kronen, Blüten, Struktur, Beschreibung ------------------------------------- */

function Bildzuordnung({
  lauf,
  k,
}: {
  lauf: Laufdetail;
  k: ZuordnungKennzahlen;
}) {
  const { t, zahl, prozent } = useSprache();
  const { anteil, intervall, wert } = useFormat();
  const namen = k.klassen.map((c) => t(`aufnahmeart.${c}` as Schluessel));
  const option = matrixOption(k.klassen, namen, k.verwechslungsmatrix, {
    x: t("bericht.vorgeschlagen"),
    y: t("bericht.richtig"),
    tipp: (_r, v, anzahl, anteilZeile) => [
      t("bericht.tippAlsKlasse", {
        klasse: v,
        anzahl: zahl(anzahl),
        anteil: prozent(anteilZeile, 0),
      }),
    ],
  });
  return (
    <>
      <Kacheln
        beschriftung={t("bericht.kennzahlen")}
        kacheln={[
          {
            titel: t("kennzahl.genauigkeit"),
            wert: anteil(k.genauigkeit),
            zusatz: intervall(k.genauigkeit_ki),
          },
          { titel: t("bericht.makroF1"), wert: wert(k.makro_f1, 3) },
          {
            titel: t("kennzahl.ece"),
            wert: wert(k.ece, 3),
            zusatz: t("bericht.eceOhneKalibrierung"),
          },
          {
            titel: t("bericht.pruefteil"),
            wert: zahl(k.anzahl.pruefteil),
            zusatz: t("bericht.kalibrierteilKurz", {
              anzahl: zahl(k.anzahl.kalibrierteil),
            }),
          },
        ]}
      />
      <Abschnitt
        id="zuordnung"
        titel={t("bericht.zuordnungTitel")}
        text={t("bericht.zuordnungText")}
      >
        <div className="bericht-zwei">
          <DiagrammTafel
            titel={t("bericht.matrix")}
            unterzeile={t("bericht.matrixText")}
            diagramm={
              <Diagramm
                option={option}
                beschriftung={t("bericht.matrix")}
                hoehe={380}
              />
            }
            legende={
              <Legende
                titel={t("bericht.anteilZeile")}
                verlauf={{ von: "0 %", bis: "100 %" }}
              />
            }
            tabelle={
              // Breite Matrizen rollen seitlich, der Rahmen nimmt dafür den Tastaturfokus an.
              <div className="tabelle-rahmen" tabIndex={0} role="group" aria-label={t("bericht.matrix")}>
                <table className="tabelle">
                  <caption className="nur-vorleser">
                    {t("bericht.matrix")}
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">{t("bericht.richtig")}</th>
                      {namen.map((n) => (
                        <th key={n} scope="col" data-zahl>
                          {n}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {k.verwechslungsmatrix.map((zeile, i) => (
                      <tr key={namen[i]}>
                        <th scope="row">{namen[i]}</th>
                        {zeile.map((w, j) => (
                          <td key={j} data-zahl>
                            {zahl(w)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            }
          />
          <section className="diagramm-tafel" aria-labelledby="klassen-titel">
            <div className="diagramm-kopf">
              <div>
                <h3 id="klassen-titel">{t("bericht.jeKlasse")}</h3>
                <p className="diagramm-unterzeile">
                  {t("bericht.jeKlasseText")}
                </p>
              </div>
            </div>
            <ul className="klassenbalken">
              {k.klassen.map((c, i) => {
                const z = k.je_klasse[c];
                return (
                  <li key={c}>
                    <span>{namen[i]}</span>
                    <span className="klassenbalken-spur" aria-hidden="true">
                      <span
                        style={{ width: `${(z?.trefferquote ?? 0) * 100}%` }}
                      />
                    </span>
                    <span className="klassenbalken-wert">
                      {anteil(z?.trefferquote ?? null, 0)}{" "}
                      <span className="leise">({zahl(z?.anzahl ?? 0)})</span>
                    </span>
                  </li>
                );
              })}
            </ul>
          </section>
        </div>
      </Abschnitt>
      <Galerie lauf={lauf} />
    </>
  );
}

function Rahmen({ lauf, k }: { lauf: Laufdetail; k: RahmenKennzahlen }) {
  const { t, zahl } = useSprache();
  const { anteil, intervall, wert } = useFormat();
  const stufen = Object.values(k.iou).sort((a, b) => b.iou - a.iou);
  const haupt = stufen[0];
  type Stufe = (typeof stufen)[number];
  const spalten: Spalte<Stufe>[] = [
    {
      id: "iou",
      titel: t("bericht.iou"),
      wert: (s) => s.iou,
      anzeige: (s) => zahl(s.iou, 1),
      zahl: true,
    },
    {
      id: "richtig",
      titel: t("bericht.treffer"),
      wert: (s) => s.richtig,
      zahl: true,
    },
    {
      id: "falsch",
      titel: t("bericht.falschePositive"),
      wert: (s) => s.falsch,
      zahl: true,
    },
    {
      id: "verpasst",
      titel: t("bericht.verpasst"),
      wert: (s) => s.verpasst,
      zahl: true,
    },
    {
      id: "p",
      titel: t("bericht.praezision"),
      wert: (s) => s.praezision,
      anzeige: (s) => anteil(s.praezision),
      zahl: true,
    },
    {
      id: "r",
      titel: t("bericht.trefferquote"),
      wert: (s) => s.trefferquote,
      anzeige: (s) => anteil(s.trefferquote),
      zahl: true,
    },
    {
      id: "f1",
      titel: t("kennzahl.f1"),
      wert: (s) => s.f1,
      anzeige: (s) => anteil(s.f1),
      zahl: true,
    },
    {
      id: "ki",
      titel: t("bericht.intervall"),
      wert: (s) => s.f1_ki.unten,
      anzeige: (s) => intervall(s.f1_ki),
    },
  ];
  return (
    <>
      <Kacheln
        beschriftung={t("bericht.kennzahlen")}
        kacheln={[
          {
            titel: t("bericht.f1Bei", { iou: zahl(haupt?.iou ?? 0.5, 1) }),
            wert: anteil(haupt?.f1),
            zusatz: intervall(haupt?.f1_ki),
          },
          { titel: t("bericht.praezision"), wert: anteil(haupt?.praezision) },
          {
            titel: t("bericht.trefferquote"),
            wert: anteil(haupt?.trefferquote),
          },
          {
            titel: t("bericht.maeAnzahl"),
            wert: wert(k.mae_anzahl, 2),
            zusatz: t("bericht.maeZusatz", {
              ki: intervall(k.mae_anzahl_ki, false, 2),
              mittel: wert(k.mittlere_anzahl, 1),
            }),
          },
          {
            titel: t("bericht.schwelle"),
            wert: wert(k.schwelle, 2),
            zusatz: k.schwelle_quelle,
          },
          {
            titel: t("bericht.pruefteil"),
            wert: zahl(k.anzahl.pruefteil),
            zusatz: t("bericht.kalibrierteilKurz", {
              anzahl: zahl(k.anzahl.kalibrierteil),
            }),
          },
        ]}
      />
      <Abschnitt
        id="iou"
        titel={t("bericht.jeIou")}
        text={t("bericht.jeIouText")}
      >
        <Tabelle
          spalten={spalten}
          zeilen={stufen}
          schluessel={(s) => String(s.iou)}
          beschriftung={t("bericht.jeIou")}
        />
      </Abschnitt>
      <Galerie lauf={lauf} />
    </>
  );
}

function Struktur({ k }: { k: StrukturKennzahlen }) {
  const { t, zahl } = useSprache();
  const { wert } = useFormat();
  const median = k.sekunden_je_megapixel.median_ms;
  return (
    <>
      <Meldung art="hinweis">{t("bericht.strukturHinweis")}</Meldung>
      <Kacheln
        beschriftung={t("bericht.kennzahlen")}
        kacheln={[
          {
            titel: t("bericht.ariStart"),
            wert: wert(k.ari_startwerte_mittel, 3),
            zusatz: t("bericht.minimum", {
              wert: wert(k.ari_startwerte_min, 3),
            }),
          },
          {
            titel: t("bericht.ariSpiegel"),
            wert: wert(k.ari_gespiegelt_mittel, 3),
            zusatz: t("bericht.minimum", {
              wert: wert(k.ari_gespiegelt_min, 3),
            }),
          },
          {
            titel: t("bericht.sekundenJeMp"),
            wert:
              median === undefined
                ? t("qualitaet.nichtBestimmt")
                : zahl(median / 1000, 1),
            zusatz: t("bericht.median"),
          },
          { titel: t("bericht.bilder"), wert: zahl(k.bilder) },
        ]}
      />
      <Abschnitt id="je-bild" titel={t("bericht.jeBild")}>
        <Tabelle
          spalten={[
            {
              id: "eintrag",
              titel: t("bericht.eintrag"),
              wert: (z: StrukturKennzahlen["je_bild"][number]) => z.eintrag,
              anzeige: (z) => <code>{z.eintrag}</code>,
            },
            {
              id: "start",
              titel: t("bericht.ariStart"),
              wert: (z) => z.ari_startwerte,
              anzeige: (z) => wert(z.ari_startwerte, 3),
              zahl: true,
            },
            {
              id: "spiegel",
              titel: t("bericht.ariSpiegel"),
              wert: (z) => z.ari_gespiegelt,
              anzeige: (z) => wert(z.ari_gespiegelt, 3),
              zahl: true,
            },
          ]}
          zeilen={k.je_bild}
          schluessel={(z) => z.eintrag}
          beschriftung={t("bericht.jeBild")}
        />
      </Abschnitt>
    </>
  );
}

function Beschreibung({ k }: { k: BeschreibungKennzahlen }) {
  const { t, zahl } = useSprache();
  const { anteil } = useFormat();
  return (
    <>
      <Kacheln
        beschriftung={t("bericht.kennzahlen")}
        kacheln={[
          {
            titel: t("kennzahl.belegquote"),
            wert: anteil(k.belegquote),
            zusatz: t("bericht.saetze", {
              anzahl: zahl(k.saetze),
              pakete: zahl(k.pakete),
            }),
          },
          { titel: t("bericht.namenstreue"), wert: anteil(k.namenstreue) },
          { titel: t("bericht.zahlentreue"), wert: anteil(k.zahlentreue) },
          {
            titel: t("bericht.ohneVerboten"),
            wert: anteil(k.ohne_verbotene_aussage),
          },
          {
            titel: t("bericht.festerHinweis"),
            wert: anteil(k.fester_hinweis_richtig),
          },
          {
            titel: t("bericht.erwarteteBelege"),
            wert: anteil(k.erwartete_belege_genannt),
          },
        ]}
      />
      <div className="bericht-zwei">
        <Abschnitt id="faelle" titel={t("bericht.jeFall")}>
          <Tabelle
            spalten={[
              {
                id: "fall",
                titel: t("bericht.fall"),
                wert: (z: [string, number | null]) => z[0],
              },
              {
                id: "wert",
                titel: t("bericht.ohneVerboten"),
                wert: (z) => z[1],
                anzeige: (z) => anteil(z[1]),
                zahl: true,
              },
            ]}
            zeilen={Object.entries(k.ohne_verbotene_aussage_je_fall)}
            schluessel={(z) => z[0]}
            beschriftung={t("bericht.jeFall")}
          />
        </Abschnitt>
        <Abschnitt id="befunde" titel={t("bericht.befunde")}>
          <Tabelle
            spalten={[
              {
                id: "befund",
                titel: t("bericht.befund"),
                wert: (z: [string, number]) => z[0],
                anzeige: (z) => <code>{z[0]}</code>,
              },
              {
                id: "anzahl",
                titel: t("bericht.anzahl"),
                wert: (z) => z[1],
                zahl: true,
              },
            ]}
            zeilen={Object.entries(k.befunde)}
            schluessel={(z) => z[0]}
            beschriftung={t("bericht.befunde")}
          />
        </Abschnitt>
      </div>
    </>
  );
}

/* --- Seite ------------------------------------------------------------------------------------- */

/* Dauer von Start bis Abschluss in Minuten oder Stunden. */
function dauer(lauf: Laufdetail, t: (s: Schluessel, w?: Record<string, string | number>) => string, zahl: (w: number, s?: number) => string) {
  if (!lauf.started_at || !lauf.finished_at) return null;
  const minuten = (Date.parse(lauf.finished_at) - Date.parse(lauf.started_at)) / 60_000;
  if (minuten < 1) return t("bericht.dauerSekunden", { wert: zahl(Math.max(1, Math.round(minuten * 60))) });
  if (minuten < 120) return t("bericht.dauerMinuten", { wert: zahl(Math.round(minuten)) });
  return t("bericht.dauerStunden", { wert: zahl(minuten / 60, 1) });
}

function Herkunft({ lauf }: { lauf: Laufdetail }) {
  const { t, datumZeit, zahl, sprache } = useSprache();
  const laufzeit = dauer(lauf, t, zahl);
  const kosten = lauf.metrics.laufzeit?.kosten_je_100_eur;
  const grund =
    typeof lauf.config.reason === "string" ? lauf.config.reason : "";
  const startwert =
    typeof lauf.config.seed === "number" ? String(lauf.config.seed) : "";
  const modelle = lauf.metrics.modelle ?? [];
  const geraete = Object.keys(lauf.metrics.laufzeit?.je_geraet ?? {});
  return (
    <dl className="herkunftsleiste" aria-label={t("bericht.herkunft")}>
      <div>
        <dt>{t("laeufe.pruefsatz")}</dt>
        <dd>
          {lauf.dataset ? (
            <Link to={`/qualitaet/pruefsaetze/${lauf.dataset.id}`}>
              {lauf.dataset.slug}@{lauf.dataset.version}
            </Link>
          ) : (
            t("laeufe.pruefsatzEntfernt")
          )}
        </dd>
      </div>
      <div>
        <dt>{t("laeufe.konfiguration")}</dt>
        <dd>
          <code>{lauf.config_version}</code>
          {grund && <span className="herkunft-zusatz">{grund}</span>}
        </dd>
      </div>
      <div>
        <dt>{t("bericht.startwert")}</dt>
        <dd>
          <code>{startwert}</code>
        </dd>
      </div>
      <div>
        <dt>{t("bericht.modelle")}</dt>
        <dd>
          {modelle.length
            ? modelle.map((m) => <code key={m}>{m}</code>)
            : t("qualitaet.nochOffen")}
        </dd>
      </div>
      <div>
        <dt>{t("bericht.geraete")}</dt>
        <dd>
          {geraete.length
            ? geraete.map((g) => g.toUpperCase()).join(", ")
            : t("qualitaet.nochOffen")}
        </dd>
      </div>
      <div>
        <dt>{t("bericht.codeversion")}</dt>
        <dd>
          <code>{lauf.code_version ?? ""}</code>
        </dd>
      </div>
      {laufzeit && (
        <div>
          <dt>{t("bericht.dauer")}</dt>
          <dd>{laufzeit}</dd>
        </div>
      )}
      {kosten !== undefined && (
        <div>
          <dt>{t("bericht.kosten")}</dt>
          <dd>{kosten === null ? t("bericht.keineKosten") : euro(kosten, sprache)}</dd>
        </div>
      )}
      <div>
        <dt>{t("bericht.zeitraum")}</dt>
        <dd>
          {datumZeit(lauf.created_at)}
          {lauf.finished_at && (
            <span className="herkunft-zusatz">
              {t("bericht.abgeschlossen", {
                zeit: datumZeit(lauf.finished_at),
              })}
            </span>
          )}
        </dd>
      </div>
    </dl>
  );
}

export function intervallAus(block: unknown): Intervallwerte | undefined {
  return block && typeof block === "object" && "unten" in block
    ? (block as Intervallwerte)
    : undefined;
}

/* Übernahme des Kalibrierteils als aktive Fassung, nur für abgeschlossene Läufe der
   Artbestimmung. Die Verwaltung sieht die Schaltfläche, alle anderen nur den Zustand. */
function Kalibrierung({ lauf }: { lauf: Laufdetail }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const verwaltung = useSitzung().hatRolle("ADMIN");
  const [offen, setzeOffen] = useState(false);
  const [grund, setzeGrund] = useState("");
  const uebernehmen = useMutation({
    mutationFn: () =>
      api<{ version: number }>(`/api/v1/quality/runs/${lauf.id}/calibration`, {
        methode: "POST",
        body: { reason: grund.trim() },
      }),
    onSuccess: () => {
      setzeOffen(false);
      void client.invalidateQueries({ queryKey: ["qualitaet", "lauf", lauf.id] });
    },
  });
  if (lauf.calibration_version != null) {
    return (
      <Meldung art="hinweis" titel={t("bericht.kalibrierungAktivTitel", { fassung: lauf.calibration_version })}>
        {t("bericht.kalibrierungAktivText")}
      </Meldung>
    );
  }
  if (!verwaltung) return null;
  return (
    <section className="tafel kalibrierung-tafel" aria-labelledby="uebernahme-titel">
      <div>
        <h2 id="uebernahme-titel">{t("bericht.uebernahmeTitel")}</h2>
        <p className="leise">{t("bericht.uebernahmeText")}</p>
      </div>
      <Knopf symbol={<Gauge aria-hidden="true" />} onClick={() => setzeOffen(true)}>
        {t("bericht.kalibrierungUebernehmen")}
      </Knopf>
      <Dialog
        offen={offen}
        schliessen={() => setzeOffen(false)}
        titel={t("bericht.kalibrierungDialogTitel")}
        fuss={
          <>
            <Knopf art="leise" onClick={() => setzeOffen(false)}>
              {t("aktion.abbrechen")}
            </Knopf>
            <Knopf art="haupt" disabled={grund.trim().length < 3} laedt={uebernehmen.isPending} onClick={() => uebernehmen.mutate()}>
              {t("bericht.kalibrierungUebernehmen")}
            </Knopf>
          </>
        }
      >
        <div className="abschnitt">
          <p>{t("bericht.kalibrierungDialogText")}</p>
          {lauf.simulator && <Meldung art="hinweis">{t("bericht.kalibrierungSimulator")}</Meldung>}
          <Textbereich beschriftung={t("bericht.kalibrierungGrund")} hilfe={t("bericht.kalibrierungGrundHilfe")} rows={3} value={grund} onChange={(e) => setzeGrund(e.target.value)} />
          {uebernehmen.isError && <Meldung art="fehler">{fehlerText(uebernehmen.error, sprache, t("bericht.kalibrierungFehler"))}</Meldung>}
        </div>
      </Dialog>
    </section>
  );
}

export function Laufbericht() {
  const { laufId } = useParams();
  const { t, zahl, prozent } = useSprache();
  const abfrage = useLauf(laufId);
  const lauf = abfrage.data;
  const titel = lauf
    ? t("bericht.laufTitel", {
        ablauf: ablaufName(t, lauf.workflow),
        pruefsatz: lauf.dataset?.name ?? "",
      })
    : t("bericht.laden");
  useBrotkrumen([
    { text: t("qualitaet.bereich_laeufe"), ziel: "/qualitaet/laeufe" },
    { text: lauf ? ablaufName(t, lauf.workflow) : "" },
  ]);
  if (abfrage.isPending) return <Skelett zeilen={8} hoehe={40} />;
  if (abfrage.isError || !lauf)
    return (
      <FehlerZustand
        fehler={abfrage.error}
        erneut={() => void abfrage.refetch()}
      />
    );
  const k = lauf.metrics.kennzahlen;
  const offen = lauf.status === "QUEUED" || lauf.status === "RUNNING";
  return (
    <div className="laufbericht">
      <div className="seite-kopf">
        <div>
          <p className="seite-oberzeile">{t("bericht.oberzeile")}</p>
          <h1>{titel}</h1>
          <div className="bericht-abzeichen">
            <Pruefartabzeichen check={lauf.check} />
            <Statusabzeichen lauf={lauf} />
          </div>
          {/* Das Abzeichen nennt die Prüfart, der Satz darunter ihre Grenze. */}
          {lauf.simulator && <p className="bericht-pruefart-text">{t("bericht.simulatorText")}</p>}
        </div>
      </div>
      <Herkunft lauf={lauf} />
      {offen ? (
        <section className="tafel bericht-wartet" aria-live="polite">
          <h2>
            {lauf.status === "QUEUED"
              ? t("bericht.wartet")
              : t("bericht.laeuft")}
          </h2>
          <Fortschritt
            anteil={lauf.progress}
            beschriftung={t("qualitaet.fortschritt", {
              anteil: prozent(lauf.progress),
            })}
          />
          <p className="leise">
            {t("bericht.laeuftText", { anteil: prozent(lauf.progress) })}
          </p>
        </section>
      ) : lauf.status === "FAILED" ? (
        <Meldung art="fehler" titel={t("bericht.fehlgeschlagen")}>
          {t("bericht.fehlgeschlagenText", {
            fehlgeschlagen: zahl(lauf.metrics.fehlgeschlagen ?? 0),
          })}
        </Meldung>
      ) : !k ? (
        <LeerZustand titel={t("bericht.ohneKennzahlen")} />
      ) : lauf.workflow === "artbestimmung" ? (
        <>
          <Kalibrierung lauf={lauf} />
          <Artbestimmung lauf={lauf} k={k as unknown as ArtKennzahlen} />
        </>
      ) : lauf.workflow === "bildzuordnung" ? (
        <Bildzuordnung lauf={lauf} k={k as unknown as ZuordnungKennzahlen} />
      ) : lauf.workflow === "kronen" || lauf.workflow === "blueten" ? (
        <Rahmen lauf={lauf} k={k as unknown as RahmenKennzahlen} />
      ) : lauf.workflow === "struktur" ? (
        <Struktur k={k as unknown as StrukturKennzahlen} />
      ) : (
        <Beschreibung k={k as unknown as BeschreibungKennzahlen} />
      )}
      {!offen && lauf.status === "SUCCEEDED" && <Laufzeit lauf={lauf} />}
    </div>
  );
}
